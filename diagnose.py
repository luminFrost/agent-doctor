#!/usr/bin/env python3
"""진단(새 검사 기준): 대화 기록에서 실제로 일어난 일만 센다.
  - 막힘: hook이 Claude의 도구 호출을 막은 횟수, 답을 다시 쓰게 한 횟수 — 주인은 단정하지 않고 "등록된 hook 후보와 근거"
  - 사용: 플러그인·MCP 서버마다 실제로 부른 횟수(Claude가 부른 skill·agent·도구·MCP 자료 + 사람이 친 /명령)
  - 실림: 그 출처가 사람이 연 세션의 시작 목록에 올라온 수
  - 시작 토큰: 사람이 연 세션마다 첫 응답이 읽은 입력 토큰(실측)
  - 끈 효과(선택, 기본 끔): 동의(--yes) 뒤에만, hook을 모두 끈 한 번용 설정으로 `claude -p`를 실행해 실측
프로그램이 띄운 세션(entrypoint sdk-*, 또는 같은 첫 글로 3번 이상 시작)은 따로 센다(실제 사용·막힘은 센다).
"끄기"는 확실할 때만(켜 둔 것, 부르지 않아도 도는 기능 없음, 대화 기록·입력 기록 어디에도 흔적 없음, 이름 모호함 없음).
결정 기록: docs/plan/diagnose-decisions.md(이 PC). 표준 라이브러리만(파이썬 3.9). 파일은 읽기만 한다.
  python3 diagnose.py [--days 30] [--until ISO] [--measure [--yes]] --out result.json"""
import argparse, fnmatch, glob, hashlib, json, os, re, shutil, statistics, subprocess, sys, tempfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

HOOK_RE = re.compile(r'(\w+):([\w.-]+) hook error:\s*', re.S)       # "PreToolUse:Write hook error: …"(글 맨 앞)
DENY_RE = re.compile(r'Hook (\w+):([\w.-]+) denied this tool')     # JSON으로 막은 hook(이유 없음)
BLOCKING = ('PreToolUse', 'PermissionRequest')                     # 도구 호출을 실제로 막는 때
CMD_RE = re.compile(r'<command-name>/?([^<\s]+)</command-name>')
LIST_RE = re.compile(r'^- ([\w.-]+:[\w.:-]+|[\w.-]+)(?=[:\s]|$)')   # 목록 한 줄: "- 출처:이름: 설명" 또는 "- 이름: 설명"
GENERIC = {'hook', 'hooks', 'blocked', 'block', 'error', 'warn', 'warning', 'blocked by hook', 'denied', 'info', 'note'}
SKIP_DIRS = ('node_modules', '.git', 'tests', 'test', '__tests__', 'fixtures')
SCRIPT_EXT = ('.js', '.mjs', '.cjs', '.ts', '.py', '.sh', '.rb', '.ps1', '.cmd')
TS_RE = re.compile(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:?\d\d)?$')
AUTO_REPEAT = 3   # 같은 첫 글로 이만큼 이상 시작한 세션은 프로그램이 띄운 것으로 본다


def norm_server(name):
    """MCP 서버·플러그인 이름 → 도구 이름 속 꼴(Claude Code와 같은 규칙: ASCII 글자·숫자·_·- 말고는 _, claude.ai 연결은 _ 겹침·앞뒤 _ 정리)"""
    n = re.sub(r'[^a-zA-Z0-9_-]', '_', str(name))
    if str(name).startswith('claude.ai '):
        n = re.sub(r'_+', '_', n).strip('_')
    return n


def parse_ts(ts):
    """ISO 시각(소수 자릿수·Z·시간대 여러 꼴) → aware datetime. 못 읽으면 None(파이썬 판마다 다르게 읽지 않게 직접 자른다)"""
    m = TS_RE.match(str(ts or '').strip())
    if not m:
        return None
    frac = (m.group(2) or '.0')[1:7].ljust(6, '0')
    tz = m.group(3) or 'Z'
    tz = '+00:00' if tz == 'Z' else (tz if ':' in tz else tz[:3] + ':' + tz[3:])
    try:
        return datetime.fromisoformat('%s.%s%s' % (m.group(1), frac, tz))
    except ValueError:
        return None


def num(v):
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def usage_total(u):
    return sum(num(u.get(k)) for k in ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')) if isinstance(u, dict) else 0


def load_json(p, want=dict):
    try:
        d = json.load(open(p, encoding='utf8'))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, want) else None


class Names:
    """skill·agent·도구 이름 → 출처 키(plugin:<이름> / mcp:<서버 꼴>). 플러그인 MCP는 아는 플러그인 이름과 정확히 맞을 때만"""
    def __init__(self, plugins=(), servers=()):
        self.plugins = sorted({norm_server(p) for p in plugins}, key=lambda p: -len(p))
        self.servers = set(servers)

    def __call__(self, name):
        n = str(name or '')
        if n.startswith('mcp__plugin_'):
            head = n[len('mcp__plugin_'):].split('__', 1)[0]
            for p in self.plugins:
                if head == p or head.startswith(p + '_'):
                    return 'plugin:' + p
            return None
        if n.startswith('mcp__'):
            parts = n[len('mcp__'):].split('__', 1)
            return ('mcp:' + parts[0]) if len(parts) == 2 and parts[0] else None
        if n.startswith('plugin:') and n.count(':') >= 2:      # MCP 자료 서버 이름 "plugin:<플러그인>:<서버>"
            return 'plugin:' + norm_server(n.split(':')[1])
        if ':' in n:
            head = norm_server(n.split(':', 1)[0])
            if head in self.servers and head not in self.plugins:   # MCP prompt "/서버:이름"
                return 'mcp:' + head
            return 'plugin:' + head
        return None


def _text(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return '\n'.join(_text(x.get('text', '') if isinstance(x, dict) else x) for x in c)
    return '' if c is None else str(c)


def _first_sentence(s, n=40):
    return re.split(r'[.。!?\n]', s.strip(), maxsplit=1)[0].strip()[:n]


def parse_block(txt):
    """도구 결과 글이 hook의 막힘이면 (때, 도구, 제목, 명령) — 글 맨 앞에서만 알아본다(명령 출력 속 같은 글은 막힘이 아님)"""
    t = txt.lstrip()
    m = HOOK_RE.match(t)
    if m:
        rest, cmd = t[m.end():], None
        if rest.startswith('['):
            close = rest.find(']')
            inner, after = (rest[1:close], rest[close + 1:]) if close > 0 else ('', rest)
            if after.startswith(':'):          # "[명령]: 글" 꼴 — 괄호 안은 hook 명령
                cmd, title = inner, _first_sentence(after[1:])
            else:
                title = inner
        else:
            title = _first_sentence(rest)
        return m.group(1), m.group(2), title, cmd
    m = DENY_RE.match(t)
    if m:
        return m.group(1), m.group(2), '', None
    return None


def _line_key(e):
    """줄을 알아보는 열쇠: uuid, 없으면 (종류·시각·내용) 지문(옛 기록)"""
    if e.get('uuid'):
        return ('u', str(e['uuid']))
    if e.get('type') in ('user', 'assistant', 'attachment'):
        body = json.dumps([e.get('type'), e.get('timestamp'), e.get('message'), e.get('attachment')], sort_keys=True, ensure_ascii=False, default=str)
        return ('h', hashlib.sha1(body.encode('utf8')).hexdigest())
    return None


def _first_user_text(e):
    m = e.get('message')
    if e.get('type') == 'user' and not e.get('isMeta') and isinstance(m, dict) and isinstance(m.get('content'), str):
        return m['content'].strip()[:60] or None
    return None


def read_history(path):
    """입력 기록(~/.claude/history.jsonl): 사람이 친 글과 시각. 대화 기록보다 오래 남는다"""
    out = []
    try:
        fh = open(path, encoding='utf8', errors='replace')
    except OSError:
        return out
    with fh:
        for line in fh:
            try:
                e = json.loads(line)
                ms = num(e.get('timestamp'))
                out.append((datetime.fromtimestamp(ms / 1000, timezone.utc) if ms else None, str(e.get('display') or '')))
            except (ValueError, AttributeError, OSError, OverflowError):
                continue
    return out


def scan(pdir, days=30, until=None, plugins=(), servers=()):
    """대화 기록 폴더를 읽어 막힘·사용·실림·시작 토큰을 센다. until(ISO)이 없으면 지금 기준"""
    end = parse_ts(until) if until else datetime.now(timezone.utc)
    if end is None:
        raise ValueError('기준 시각을 읽지 못했습니다: %r (예: 2026-12-21T12:00:00Z)' % until)
    begin = end - timedelta(days=days)
    src = Names(plugins, servers)
    files = sorted(glob.glob(os.path.join(pdir, '*', '*.jsonl')) + glob.glob(os.path.join(pdir, '*', '*', 'subagents', '*.jsonl')))
    cov = dict(files=0, files_failed=0, lines_skipped=0, attachments=Counter(), listings=0)
    # 1차: 같은 줄이 여러 파일에 있으면(이어 연 세션의 복사본) 가장 먼저 시작한 파일의 것으로 — 파일 이름 순서와 무관하게
    first_ts_of, owner, holders, homes = {}, {}, defaultdict(list), {}
    stem = {os.path.splitext(os.path.basename(f))[0]: f for f in files if '/subagents/' not in f.replace(os.sep, '/')}
    for f in files:
        try:
            fh = open(f, encoding='utf8', errors='replace')
        except OSError:
            continue
        keys, ft = [], None
        with fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(e, dict):
                    continue
                t = parse_ts(e.get('timestamp')) if e.get('timestamp') else None
                if t and (ft is None or t < ft):
                    ft = t
                k = _line_key(e)
                if k:
                    keys.append((k, stem.get(str(e.get('sessionId') or ''))))
        first_ts_of[f] = ft
        rank = (ft or end, f)
        for k, home in keys:
            holders[k].append(rank)
            if home:
                homes[k] = home
    for k, ranks in holders.items():
        files_with = {r[1] for r in ranks}
        h = homes.get(k)
        # 줄이 원래 속한 세션 파일(sessionId)이 그 줄을 가지면 그 파일이 주인 — 이어 연 세션의 것은 복사본.
        # 없으면 먼저 시작한 파일(같으면 경로 순 — 알려진 한계)
        owner[k] = (None, h) if h in files_with else min(ranks)
    blocks, answer_blocks = [], []
    uses, last_used, invoked, injected = Counter(), {}, Counter(), Counter()
    maybe = defaultdict(set)     # 사용됐을 수도 있음(이름이 모호한 /명령 등): 출처 → 이유
    bare_typed = Counter()
    bare_owner, plain_names, orig_names, cwds = defaultdict(set), set(), {}, set()
    recs = []
    seen_ids = set()

    def use(s, ts, inside):
        if not s:
            return
        if inside:
            uses[s] += 1
        t = parse_ts(ts)
        if t and (s not in last_used or t > last_used[s]):
            last_used[s] = t

    for f in files:
        rel = f.replace(os.sep, '/')
        sub = '/subagents/' in rel or os.path.basename(f).startswith('agent-')
        proj = rel.split('/')[-4] if '/subagents/' in rel else rel.split('/')[-2]
        R = dict(source=None, sub=sub, entry=None, entry_any=None, first_text=None, here=set(), first=None, copied_start=None, inside=False,
                 started=first_ts_of.get(f))
        tool_by_id = {}
        try:
            fh = open(f, encoding='utf8', errors='replace')
        except OSError:
            cov['files_failed'] += 1
            continue
        cov['files'] += 1
        with fh:
            for line in fh:
                try:
                    e = json.loads(line)
                    if not isinstance(e, dict):
                        continue
                    R['entry_any'] = R['entry_any'] or e.get('entrypoint')
                    k = _line_key(e)
                    copy = bool(k) and owner.get(k, (None, f))[1] != f
                    if R['copied_start'] is None and e.get('type') in ('user', 'assistant') and not e.get('isMeta'):
                        R['copied_start'] = copy
                    if copy:
                        continue
                    R['entry'] = R['entry'] or e.get('entrypoint')
                    raw_ts = e.get('timestamp')
                    t = parse_ts(raw_ts) if raw_ts else None
                    if e.get('type') in ('user', 'assistant', 'attachment') and t is None:
                        continue                 # 시각 없는 줄은 기간을 알 수 없어 세지 않는다
                    inside = t is not None and begin <= t <= end
                    R['inside'] = R['inside'] or inside
                    if e.get('cwd') and inside:
                        cwds.add(str(e['cwd']))
                    side = bool(e.get('isSidechain')) or sub
                    if R['first_text'] is None and not side:
                        R['first_text'] = _first_user_text(e)
                        if R['first_text'] is not None:
                            o = e.get('origin') if isinstance(e.get('origin'), dict) else {}
                            R['source'] = 'typed' if o.get('kind') == 'human' else e.get('promptSource')
                    a = e.get('attachment')
                    if isinstance(a, dict):
                        at = a.get('type')
                        cov['attachments'][str(at)] += 1
                        names = []
                        if at == 'skill_listing' and not side:
                            cov['listings'] += 1
                            names = [m.group(1).rstrip(':') for ln in str(a.get('content') or '').splitlines() for m in [LIST_RE.match(ln)] if m]
                            names += [str(x) for x in (a.get('names') or [])]
                        elif at == 'agent_listing_delta' and not side:
                            names = [str(x) for x in (a.get('addedTypes') or [])]
                        elif at == 'deferred_tools_delta' and not side:
                            names = [str(x).split(':', 1)[0] for x in (a.get('addedNames') or a.get('addedLines') or [])]
                        elif at == 'mcp_instructions_delta' and not side:
                            for x in a.get('addedNames') or []:
                                orig_names[norm_server(x)] = str(x)   # 끄는 설정에는 원래 이름이 필요하다(claude.ai 연결 등)
                                names.append('mcp__%s__x' % norm_server(x))
                        elif at == 'invoked_skills' and inside:
                            for sk in a.get('skills') or []:
                                p = str(sk.get('path') or '') if isinstance(sk, dict) else ''
                                if p.startswith('plugin:') and p.count(':') >= 2:
                                    invoked['plugin:' + norm_server(p.split(':')[1])] += 1
                        elif at == 'hook_additional_context' and inside and not side:
                            for kd in a.get('hookKinds') or []:
                                m = re.search(r'([\w.-]+)@[\w.-]+', str(kd))
                                if m:
                                    injected['plugin:' + norm_server(m.group(1))] += 1
                        elif at == 'hook_blocking_error' and inside:
                            be = a.get('blockingError') if isinstance(a.get('blockingError'), dict) else {}
                            answer_blocks.append((raw_ts or '', proj, str(a.get('hookEvent') or a.get('hookName') or '?'),
                                                  str(be.get('command') or ''), _first_sentence(str(be.get('blockingError') or ''), 60)))
                        for nm in names:
                            s = src(nm)
                            if s:
                                R['here'].add(s)
                            if ':' in nm and not nm.startswith('mcp__'):
                                bare_owner[nm.split(':', 1)[1]].add(norm_server(nm.split(':', 1)[0]))
                            elif not nm.startswith('mcp__'):
                                plain_names.add(nm)
                    m = e.get('message')
                    if not isinstance(m, dict):
                        continue
                    if e.get('type') == 'assistant':
                        if R['first'] is None and not side and usage_total(m.get('usage')) > 0:
                            R['first'] = usage_total(m.get('usage'))   # 합성 응답(토큰 0)은 건너뛰고 다음 진짜 응답
                        for b in m.get('content') or []:
                            if not (isinstance(b, dict) and b.get('type') == 'tool_use'):
                                continue
                            nm = str(b.get('name', ''))
                            inp = b.get('input') if isinstance(b.get('input'), dict) else {}
                            if b.get('id'):
                                tool_by_id[b['id']] = (nm, inp)
                                if ('u', b['id']) in seen_ids:
                                    continue
                                seen_ids.add(('u', b['id']))
                            if nm == 'Skill':
                                use(src(inp.get('skill')), raw_ts, inside)
                            elif nm in ('Agent', 'Task'):
                                use(src(inp.get('subagent_type')), raw_ts, inside)
                            elif nm in ('ReadMcpResourceTool', 'ListMcpResourcesTool') and inp.get('server'):
                                sv = str(inp['server'])
                                use(src(sv) if sv.startswith('plugin:') else 'mcp:' + norm_server(sv), raw_ts, inside)
                            else:
                                use(src(nm), raw_ts, inside)
                    elif e.get('type') == 'user':
                        c = m.get('content')
                        if not side and not e.get('isMeta') and not e.get('isCompactSummary'):
                            typed = _text(c) if not isinstance(c, list) else '\n'.join(_text(x.get('text', '')) for x in c if isinstance(x, dict) and x.get('type') == 'text')
                            if typed.lstrip().startswith('<command-'):   # 사람이 친 명령은 메시지 맨 앞(붙여 넣은 기록 속 명령은 아님)
                                cm = CMD_RE.search(typed)
                                if cm:
                                    cmd = cm.group(1).lstrip('/')
                                    if cmd.startswith('mcp__'):
                                        use('mcp:' + cmd[len('mcp__'):].split('__', 1)[0], raw_ts, inside)
                                    elif ':' in cmd:
                                        use(src(cmd), raw_ts, inside)
                                    elif inside:
                                        bare_typed[cmd] += 1
                        if isinstance(c, list) and inside:
                            for b in c:
                                if not (isinstance(b, dict) and b.get('type') == 'tool_result' and b.get('is_error')):
                                    continue
                                tid = b.get('tool_use_id')
                                if tid:
                                    if ('b', tid) in seen_ids:
                                        continue
                                    seen_ids.add(('b', tid))
                                pb = parse_block(_text(b.get('content')))
                                if not pb or pb[0] not in BLOCKING:
                                    continue
                                nm, inp = tool_by_id.get(tid, (pb[1], {}))
                                tgt = os.path.basename(str(inp.get('file_path') or '')) or str(inp.get('command') or '')[:60]
                                blocks.append((raw_ts or '', proj, nm, tgt, pb[2], pb[3] or '', pb[0], str(inp.get('command') or '')))
                except (AttributeError, TypeError, ValueError, KeyError):
                    cov['lines_skipped'] += 1
        recs.append(R)
    # 접두 없이 친 /명령: 목록에서 주인이 하나뿐이고 내 skill·기본 명령과 겹치지 않을 때만 그 플러그인의 사용. 모호하면 "사용됐을 수도"
    for cmd, n in sorted(bare_typed.items()):
        own = bare_owner.get(cmd) or set()
        if len(own) == 1 and cmd not in plain_names:
            uses['plugin:' + next(iter(own))] += n
        else:
            for o in own:
                maybe['plugin:' + o].add('같은 이름의 /%s 명령을 %d번 침(어느 쪽인지 모름)' % (cmd, n))
    # 사람 세션 / 프로그램이 띄운 세션
    firsts = Counter(R['first_text'] for R in recs if not R['sub'] and R['inside'] and R['first_text'])
    sessions, auto, starts, loaded = 0, Counter(), [], Counter()
    for R in recs:
        if R['sub'] or not R['inside']:
            continue
        ent = str(R['entry'] or R['entry_any'] or '')
        prog = ent.startswith('sdk') or R['source'] == 'sdk'
        if not prog and R['source'] is None and R['first_text'] and not R['first_text'].startswith('<command-') and firsts[R['first_text']] >= AUTO_REPEAT:
            prog = True                    # 누가 쳤는지 기록이 없는 옛 꼴: 같은 첫 글로 여러 번 시작했으면 프로그램으로 본다
        if prog:
            auto[R['first_text'] or '(첫 글 없음)'] += 1
            continue
        sessions += 1
        for s in R['here']:
            loaded[s] += 1
        if R['first'] and R['copied_start'] is not True and R['started'] is not None and R['started'] >= begin:
            starts.append(R['first'])      # 기간 안에서 시작한(이어 연 것이 아닌) 세션의 진짜 시작만
    cov['attachments'] = dict(sorted(cov['attachments'].items()))
    known = [t for t in first_ts_of.values() if t]
    cov['earliest_log'] = min(known).isoformat() if known else None
    cov['window_covered'] = bool(known) and min(known) <= begin
    return dict(begin=begin.isoformat(), end=end.isoformat(), days=days, sessions=sessions, auto_sessions=dict(sorted(auto.items())),
                all_program=bool(auto) and sessions == 0,
                blocks=sorted(blocks), answer_blocks=sorted(answer_blocks), uses=dict(sorted(uses.items())),
                last_used={k: v.isoformat() for k, v in sorted(last_used.items())}, invoked=dict(sorted(invoked.items())),
                injected=dict(sorted(injected.items())), maybe={k: sorted(v) for k, v in sorted(maybe.items())},
                loaded=dict(sorted(loaded.items())), server_names=dict(sorted(orig_names.items())), cwds=sorted(cwds),
                starts=starts, start_median=int(statistics.median(starts)) if starts else None, coverage=cov)


# ---------------- 설치 정보 ----------------
def installed_plugins(plugins_json, settings_files):
    """플러그인 이름 → {ids, enabled, paths, scopes, features, hook_files}. 켜짐은 설정 파일들의 enabledPlugins(나중 것이 이긴다)"""
    enabled = {}
    for sf in settings_files:
        s = load_json(sf) or {}
        ep = s.get('enabledPlugins')
        for k, v in (ep.items() if isinstance(ep, dict) else []):
            enabled[str(k)] = bool(v)
    d = load_json(plugins_json) or {}
    out = {}
    pl = d.get('plugins') if isinstance(d.get('plugins'), dict) else {}
    for pid, recs in sorted(pl.items()):
        if not isinstance(recs, list):
            continue
        P = out.setdefault(norm_server(pid.split('@', 1)[0]), dict(ids=[], enabled=False, paths=[], scopes=set()))
        P['ids'].append(pid)
        P['enabled'] = P['enabled'] or enabled.get(pid, False)
        for r in recs:
            if isinstance(r, dict) and r.get('installPath'):
                P['paths'].append(str(r['installPath']))
                P['scopes'].add(str(r.get('scope') or 'user'))
    for k, v in sorted(enabled.items()):     # 설치 기록에 없어도 켜 둔 것
        if v:
            P = out.setdefault(norm_server(k.split('@', 1)[0]), dict(ids=[], enabled=True, paths=[], scopes={'user'}))
            P['enabled'] = True
            if k not in P['ids']:
                P['ids'].append(k)
    for P in out.values():
        P['scopes'] = sorted(P['scopes'])
        P['hook_files'], feats = [], set()
        for p in P['paths']:
            hf, fs = _plugin_parts(p)
            P['hook_files'] += hf
            feats |= fs
        P['features'] = sorted(feats)
    return out


def _plugin_parts(path):
    """플러그인 폴더 → (hook 정의 파일들, 부르지 않아도 도는 기능)"""
    hf, f = [], set()
    pj = load_json(os.path.join(path, '.claude-plugin', 'plugin.json')) or {}
    h = pj.get('hooks')
    cand = [os.path.join(path, 'hooks', 'hooks.json')]
    for x in (h if isinstance(h, list) else [h]):
        if isinstance(x, str):
            cand.append(os.path.normpath(os.path.join(path, x)))
        elif isinstance(x, dict) and x:
            f.add('hook')
    for c in cand:
        if os.path.isfile(c) and c not in hf:
            hf.append(c)
            f.add('hook')
    if os.path.isfile(os.path.join(path, '.lsp.json')) or pj.get('lspServers'):
        f.add('LSP')
    if os.path.isdir(os.path.join(path, 'output-styles')) or pj.get('outputStyles'):
        f.add('출력 스타일')
    if pj.get('statusLine'):
        f.add('상태 줄')
    return hf, f


def mcp_servers(claude_json, project_mcp_files=()):
    """사용자가 넣은 MCP 서버: 도구 이름 꼴 → (원래 이름, 범위 'user'|'project')"""
    d = load_json(claude_json) or {}
    out = {}
    for v in (d.get('projects') or {}).values() if isinstance(d.get('projects'), dict) else []:
        if isinstance(v, dict) and isinstance(v.get('mcpServers'), dict):
            for n in v['mcpServers']:
                out[norm_server(n)] = (str(n), 'project')
    for pf in project_mcp_files:
        m = (load_json(pf) or {}).get('mcpServers')
        for n in (m if isinstance(m, dict) else {}):
            out[norm_server(n)] = (str(n), 'project')
    if isinstance(d.get('mcpServers'), dict):
        for n in d['mcpServers']:
            out[norm_server(n)] = (str(n), 'user')
    return out


# ---------------- hook 후보 ----------------
def _expand(cmd, plugin_root=None, project=None):
    s = str(cmd or '').replace('\\', '/')
    if plugin_root:
        s = s.replace('${CLAUDE_PLUGIN_ROOT}', plugin_root).replace('$CLAUDE_PLUGIN_ROOT', plugin_root)
    if project:
        s = s.replace('${CLAUDE_PROJECT_DIR}', project).replace('$CLAUDE_PROJECT_DIR', project)
    return os.path.expanduser(os.path.expandvars(s))


def _hook_entries(defn):
    """hooks 정의(JSON) → [(때, matcher, hook dict)]"""
    h = defn.get('hooks') if isinstance(defn.get('hooks'), dict) else defn
    out = []
    for ev, groups in (h.items() if isinstance(h, dict) else []):
        for g in groups if isinstance(groups, list) else []:
            if not isinstance(g, dict):
                continue
            for x in g.get('hooks') if isinstance(g.get('hooks'), list) else []:
                if isinstance(x, dict):
                    out.append((str(ev), g.get('matcher'), x))
    return out


def registered_hooks(plugins, settings_files, project_dirs=()):
    """실제로 등록된 hook 목록: [{owner, file, event, matcher, if, text, scripts}] 와 읽지 못한 설정 파일"""
    hooks, unread = [], []

    def add(owner, file, defn, root=None, proj=None):
        for ev, mt, x in _hook_entries(defn):
            parts = [str(x.get('command') or '')] + [str(a) for a in (x.get('args') or []) if isinstance(x.get('args'), list)]
            text = _expand(' '.join(parts), root, proj)
            scripts = sorted({t for t in re.findall(r'[^\s\'"`;|&<>()]+', text) if '/' in t and os.path.isfile(t)})
            hooks.append(dict(owner=owner, file=file, event=ev, matcher=mt, cond=x.get('if'), status=str(x.get('statusMessage') or ''),
                              text=text, scripts=scripts, root=root))

    for name, P in sorted(plugins.items()):
        if not P['enabled']:
            continue
        for hf in P['hook_files']:
            d = load_json(hf)
            if d is None:
                unread.append(hf)
                continue
            root = os.path.dirname(os.path.dirname(hf)) if os.path.basename(os.path.dirname(hf)) == 'hooks' else os.path.dirname(hf)
            for p in P['paths']:
                if hf.startswith(p):
                    root = p
            add('plugin:' + name, hf, d, root)
    for sf in settings_files:
        if not os.path.exists(sf):
            continue
        d = load_json(sf)
        if d is None:
            unread.append(sf)
            continue
        proj = None
        for pd in project_dirs:
            if sf.startswith(os.path.join(pd, '.claude') + os.sep):
                proj = pd
        add('설정:' + sf, sf, d, None, proj)
    return hooks, unread


def _matches(h, event, tool, command):
    if h['event'] != event:
        return False
    mt = h['matcher']
    if mt not in (None, '', '*'):
        try:
            if not re.fullmatch(str(mt), str(tool)):
                return False
        except re.error:
            if str(mt) != str(tool):
                return False
    cond = h.get('cond')
    if isinstance(cond, str):
        m = re.match(r'(\w+)\((.*)\)$', cond.strip())
        parts = [p.strip() for p in re.split(r'&&|\|\||;|\||\n', command or '') if p.strip()]   # "cd x && git push"도 그 부분으로
        if m and (m.group(1) != tool or (command and not any(fnmatch.fnmatchcase(p, m.group(2)) for p in parts))):
            return False
    return True


def _plugin_scripts(paths, cache):
    key = ('dir',) + tuple(paths)
    if key not in cache:
        out = []
        for root in paths:
            for r, dirs, fs in os.walk(root):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                out += [os.path.join(r, x) for x in sorted(fs) if x.endswith(SCRIPT_EXT)]
        cache[key] = out
    return cache[key]


def _read(p, cache):
    if p not in cache:
        try:
            cache[p] = open(p, encoding='utf8', errors='ignore').read() if os.path.getsize(p) <= 2000000 else ''
        except OSError:
            cache[p] = ''
    return cache[p]


# ---------------- 끈 효과 실측 ----------------
def first_usage(stdout):
    """claude -p --output-format stream-json 출력에서 첫 응답이 읽은 입력 토큰"""
    for ln in (stdout or '').splitlines():
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get('type') == 'assistant':
            v = usage_total((e.get('message') or {}).get('usage'))
            if v > 0:
                return v
    return None


def safe_env():
    """실측용 환경: 감싸는 앱(Orca 등)이 넘긴 변수를 뺀다 — 측정 실행이 그 앱의 이벤트로 섞이지 않게"""
    return {k: v for k, v in os.environ.items() if not (k.startswith('ORCA_') or k.startswith('CLAUDECODE') or k == 'CLAUDE_CODE_ENTRYPOINT')}


def claude_runner(settings):
    exe = shutil.which('claude')
    if not exe:
        return ''
    cwd = tempfile.mkdtemp(prefix='ad-measure-')
    st = dict(settings or {}, disableAllHooks=True)   # 측정 실행에서 사람의 hook(알림·비용 기록·자동 요약 등)이 돌지 않게
    cmd = [exe, '-p', 'ok라고만 답해', '--output-format', 'stream-json', '--verbose', '--no-session-persistence', '--settings', json.dumps(st)]
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=300, env=safe_env())
        return p.stdout if p.returncode == 0 else ''
    except (OSError, subprocess.TimeoutExpired):
        return ''
    finally:
        shutil.rmtree(cwd, ignore_errors=True)


def off_settings(source, plugins, servers):
    """출처 하나를 끄는 한 번용 설정(파일은 바꾸지 않는다). 끌 길이 확실하지 않으면 None"""
    if source.startswith('plugin:'):
        P = plugins.get(source[len('plugin:'):])
        return {'enabledPlugins': {i: False for i in P['ids']}} if P and P['ids'] else None
    n = source[len('mcp:'):]
    if n in servers:
        return {'deniedMcpServers': [{'serverName': servers[n][0]}]}
    return None


def measure_plan(sources, repeat=2):
    return dict(runs=2 + repeat * len(sources), sources=list(sources))


def measure(sources, plugins, servers, runner=claude_runner, tolerance=0.02, repeat=2):
    """지금 설정을 앞뒤로 재고(흔들림), 출처마다 끈 설정으로 repeat번 잰다.
    흔들림보다 작거나 음수인 차이, 흔들리는 기준, 다 못 잰 것은 줄어든 양을 내지 않는다(알 수 없음)"""
    base1 = first_usage(runner({}))
    rows = []
    for s in sources:
        st = off_settings(s, plugins, servers)
        rows.append(dict(source=s, runs=[first_usage(runner(st)) for _ in range(repeat)] if st else []))
    base2 = first_usage(runner({}))
    ok = bool(base1 and base2 and abs(base1 - base2) <= tolerance * max(base1, base2))
    base = int((base1 + base2) / 2) if (base1 and base2) else (base1 or base2)
    for r in rows:
        v = r['runs']
        good = ok and v and all(v) and (max(v) - min(v)) <= tolerance * base
        saved = (base - int(statistics.median(v))) if good else None
        r['saved'] = saved if (saved is not None and saved > tolerance * base) else None
        r['why'] = None if r['saved'] is not None else ('측정 실행 실패(로그인·claude 명령 확인)' if not (base1 and base2) or (v and not all(v))
                                                       else '끄는 설정을 만들 수 없음' if not v else '흔들림보다 작은 차이')
    return dict(base=base, base_runs=[base1, base2], stable=ok, rows=rows)


# ---------------- 처방 ----------------
def text_found_in(text, plugins, hooks, cache):
    """막을 때 나온 글(또는 hook 이름)이 들어 있는 파일: 켜 둔 플러그인 파일과 설정 파일·그 hook 스크립트. 누구 것이라 단정하지 않고 위치만"""
    t = (text or '').strip()
    if len(t) < 6 or t.lower() in GENERIC:
        return []
    out = set()
    for name, P in plugins.items():
        if P['enabled']:
            for p in _plugin_scripts(P['paths'], cache):
                if t in _read(p, cache):
                    out.add(p)
    for h in hooks:
        if h['owner'].startswith('설정:'):
            if t in h['text'] or t == h['status']:
                out.add(h['file'])
            for sc in h['scripts']:
                if t in _read(sc, cache):
                    out.add(sc)
    return sorted(out)


CAUTION = '기록으로 알 수 없는 것: 다른 플러그인이 이것에 기대는지, 관리자·팀 설정이 켰는지, 다른 기기·웹에서 쓰는지'


def prescriptions(S, plugins, servers, hooks, unread, hist, ab=None, cache=None, app_usage=None, synced=()):
    """단정하지 않는다(사람 결정 2026-12-22). 항목마다 사실과 근거, 주의할 점만. 판단은 사용자가 한다"""
    cache = {} if cache is None else cache
    app_usage = app_usage or {}
    rx = []
    groups = defaultdict(list)
    for b in S['blocks']:
        groups[(b[6], b[4], b[5])].append(b)
    for (ev, title, cmd), bs in sorted(groups.items(), key=lambda x: (-len(x[1]), x[0])):
        cands = set()
        for b in bs:
            cands |= {h['owner'] for h in hooks if _matches(h, ev, b[2], b[7])}
        rx.append(dict(kind='block', title=title or '(이유 없이 막음)', event=ev, command=cmd or None, count=len(bs), conf='실측',
                       by_tool=sorted(Counter(b[2] for b in bs).items(), key=lambda x: (-x[1], x[0])),
                       by_project=sorted(Counter(b[1] for b in bs).items(), key=lambda x: (-x[1], x[0])),
                       recent=[list(b[:4]) for b in bs[-3:]],
                       found_in=text_found_in(cmd or title, plugins, hooks, cache),
                       registered=sorted(cands), unread_settings=unread,
                       note='막는 hook은 실수를 지키는 장치일 수 있습니다. "들어 있는 파일"은 그 글이 있는 곳일 뿐, 막은 곳이라고 단정하지 않습니다.'))
    ag = defaultdict(list)
    for b in S['answer_blocks']:
        ag[(b[2], b[3])].append(b)
    for (ev, name), bs in sorted(ag.items(), key=lambda x: (-len(x[1]), x[0])):
        rx.append(dict(kind='answer_block', title=(name if len(name) <= 60 else '(%s hook)' % ev), event=ev, count=len(bs), conf='실측',
                       sample=bs[-1][4], found_in=text_found_in(name, plugins, hooks, cache),
                       note='Claude가 답을 끝내려 할 때 hook이 다시 쓰게 했습니다. 일부러 둔 검사라면 그대로 두세요.'))
    saved = {r['source']: r for r in (ab or {}).get('rows', [])}
    for s, n in S['loaded'].items():
        if S['uses'].get(s, 0) or S['invoked'].get(s, 0):
            continue
        P = plugins.get(s[7:]) if s.startswith('plugin:') else None
        if s.startswith('plugin:') and not (P and P['enabled']):
            continue
        if s.startswith('mcp:') and s[4:] not in servers and not s[4:].startswith('claude_ai_'):
            continue                                  # Claude 앱이 스스로 넣는 도구
        facts, notes = [], []
        if S['last_used'].get(s):
            facts.append('대화 기록상 마지막 사용 %s' % S['last_used'][s][:10])
        h = hist_trace(s, hist)
        if h:
            facts.append('입력 기록에 흔적(마지막 %s)' % h)
        au = app_usage.get(s)
        if au:
            facts.append('앱이 센 사용 %s번, 마지막 %s(hook 실행이 섞여 셀 수 있음)' % (au[0], au[1] or '?'))
        if P:
            notes += ['%s 있음(부르지 않아도 돎, 끄면 함께 꺼짐)' % f for f in P['features']]
            if len(P['ids']) > 1:
                notes.append('같은 이름 플러그인이 %d개(%s)' % (len(P['ids']), ', '.join(P['ids'])))
            if any(sc != 'user' for sc in P['scopes']):
                notes.append('프로젝트 범위로 설치됨')
            if s[7:] in synced:
                notes.append('claude.ai에서 받은 같은 이름 플러그인도 있음(하나를 꺼도 같은 기능이 남을 수 있음)')
        if S['injected'].get(s):
            notes.append('세션 시작 글을 %d번 넣음' % S['injected'][s])
        notes += S['maybe'].get(s, [])
        if s.startswith('mcp:claude_ai_'):
            notes.append('claude.ai 계정 연결: 웹·데스크톱에서 쓴 것은 이 PC 기록에 없음. 끄면 계정 전체에 적용될 수 있음')
        elif s.startswith('mcp:') and servers.get(s[4:], ('', 'user'))[1] != 'user':
            notes.append('프로젝트에만 넣은 서버')
        m = saved.get(s) or {}
        rx.append(dict(kind='idle', source=s, title=s, sessions_loaded=n, sessions=S['sessions'], uses=0, conf_uses='실측',
                       facts=facts, notes=notes + [CAUTION], saved=m.get('saved'),
                       conf_saved='실측' if m.get('saved') is not None else '재지 않음' if not ab else '알 수 없음', measure_note=m.get('why')))
    return rx


def hist_trace(s, hist):
    """입력 기록에서 그 출처를 쓴(또는 말한) 흔적: '/이름:'·'/mcp__서버__' 명령이나 이름 언급의 마지막 날짜"""
    name = s.split(':', 1)[1]
    pats = ['/%s:' % name, '/mcp__%s__' % name] if s.startswith('plugin:') or s.startswith('mcp:') else []
    words = [name] if len(name) >= 3 and not name.startswith('claude_ai_') else [name.replace('claude_ai_', '').replace('_', ' ')]
    last = None
    for t, txt in hist:
        low = txt.lower()
        if re.match(r'\s*/(plugin|mcp|reload-plugins|config)\b', low):
            continue                       # 설치·관리 명령은 쓴 흔적이 아니다
        if any(p.lower() in low for p in pats) or any(re.search(r'(?<![\w-])%s(?![\w-])' % re.escape(w.lower()), low) for w in words if len(w) >= 3):
            if t and (last is None or t > last):
                last = t
    return last.date().isoformat() if last else None


def settings_files_for(config, cwds):
    """읽을 설정 파일: 사용자(설정·로컬), 기록에 나온 프로젝트들(설정·로컬), 관리자 설정"""
    fs = [os.path.join(config, 'settings.json'), os.path.join(config, 'settings.local.json')]
    for c in cwds:
        fs += [os.path.join(c, '.claude', 'settings.json'), os.path.join(c, '.claude', 'settings.local.json')]
    fs += ['/Library/Application Support/ClaudeCode/managed-settings.json', '/etc/claude-code/managed-settings.json']
    return fs


def app_usage(claude_json, plugins):
    """~/.claude.json에 앱이 남긴 사용 기록(pluginUsage·skillUsage): 출처 → (횟수, 마지막 날짜)"""
    d = load_json(claude_json) or {}
    out = {}
    pu = d.get('pluginUsage') if isinstance(d.get('pluginUsage'), dict) else {}
    for pid, v in pu.items():
        if isinstance(v, dict):
            ms = num(v.get('lastUsedAt'))
            out['plugin:' + norm_server(str(pid).split('@', 1)[0])] = (num(v.get('usageCount')), datetime.fromtimestamp(ms / 1000, timezone.utc).date().isoformat() if ms else None)
    su = d.get('skillUsage') if isinstance(d.get('skillUsage'), dict) else {}
    for sk, v in su.items():
        if isinstance(v, dict) and ':' in str(sk):
            key = 'plugin:' + norm_server(str(sk).split(':', 1)[0])
            ms = num(v.get('lastUsedAt'))
            day = datetime.fromtimestamp(ms / 1000, timezone.utc).date().isoformat() if ms else None
            c, d0 = out.get(key, (0, None))
            out[key] = (c + num(v.get('usageCount')), max(filter(None, [d0, day]), default=None))
    return out


def measure_candidates(rx, servers):
    """실측 대상: 부른 기록이 없는 것 중 빈 폴더에서 잴 수 있는 것(사용자 범위). 프로젝트 범위는 재지 않음"""
    out = []
    for r in rx:
        if r['kind'] != 'idle':
            continue
        s = r['source']
        if s.startswith('mcp:') and servers.get(s[4:], ('', 'user'))[1] != 'user':
            continue
        out.append(s)
    return out


def run(config, days=30, until=None, do_measure=False, runner=claude_runner, claude_json=None, history=None, settings=None):
    """config: Claude 설정 폴더(기본 ~/.claude, CLAUDE_CONFIG_DIR). 결과 dict"""
    pdir = os.path.join(config, 'projects')
    plugins0 = installed_plugins(os.path.join(config, 'plugins', 'installed_plugins.json'), settings or [os.path.join(config, 'settings.json')])
    cj = claude_json or (os.path.join(config, '.claude.json') if os.environ.get('CLAUDE_CONFIG_DIR') and os.path.isfile(os.path.join(config, '.claude.json'))
                         else os.path.join(os.path.dirname(os.path.normpath(config)), '.claude.json'))
    S = scan(pdir, days, until, plugins0.keys(), mcp_servers(cj).keys())
    sfiles = settings or settings_files_for(config, S['cwds'])
    plugins = installed_plugins(os.path.join(config, 'plugins', 'installed_plugins.json'), sfiles)
    servers = mcp_servers(cj, [os.path.join(c, '.mcp.json') for c in S['cwds']])
    for n, orig in S['server_names'].items():   # claude.ai 연결: 설정 파일에 없고 시작 목록에만 원래 이름이 있다
        if n.startswith('claude_ai_') and n not in servers:
            servers[n] = (orig, 'user')
    hooks, unread = registered_hooks(plugins, sfiles, S['cwds'])
    hist = read_history(history or os.path.join(config, 'history.jsonl'))
    cache = {}
    au = app_usage(cj, plugins)
    synced = set()
    for pj in glob.glob(os.path.join(config, 'plugins', 'synced', '*', '*', '.claude-plugin', 'plugin.json')):
        nm = (load_json(pj) or {}).get('name')
        if nm:
            synced.add(norm_server(nm))
    rx = prescriptions(S, plugins, servers, hooks, unread, hist, None, cache, au, synced)
    ab = None
    if do_measure:
        cands = measure_candidates(rx, servers)
        ab = measure(cands, plugins, servers, runner)
        rx = prescriptions(S, plugins, servers, hooks, unread, hist, ab, cache, au, synced)
    for t, n in sorted(S['auto_sessions'].items()):
        if n >= AUTO_REPEAT:
            rx.append(dict(kind='auto', title=t, found_in=text_found_in(t[:30], plugins, hooks, cache), count=n, conf='실측',
                           how='프로그램이 Claude를 따로 실행한 횟수입니다. 이 실행에도 사용량이 듭니다. 띄운 곳의 설정을 보세요.'))
    order = {'block': 0, 'answer_block': 1, 'idle': 2, 'auto': 3}
    rx.sort(key=lambda r: (order[r['kind']], -(r.get('count') or 0), -(r.get('saved') or 0), -(r.get('sessions_loaded') or 0), r.get('source') or r.get('title') or ''))
    return dict(scan=S, measure=ab, rx=rx, hooks_registered=len(hooks), unread_settings=unread)


def main(argv=None):
    config = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(os.path.expanduser('~'), '.claude')
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--config', default=config, help='Claude 설정 폴더(기본: CLAUDE_CONFIG_DIR 또는 ~/.claude)')
    ap.add_argument('--days', type=int, default=30)
    ap.add_argument('--until')
    ap.add_argument('--measure', action='store_true', help='끈 효과를 claude -p로 실측(기본 끔, 사용량이 듦)')
    ap.add_argument('--yes', action='store_true', help='--measure에서 실행 계획을 보고 동의함')
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    try:
        if a.measure and not a.yes:
            res = run(a.config, a.days, a.until)
            cands = measure_candidates(res['rx'], {})
            plan = measure_plan(cands)
            print('실측 계획: claude -p를 %d번 실행합니다(대상 %d개: %s). hook은 끄고, 기록은 남기지 않습니다. 사용량이 조금 듭니다. 동의하면 --yes를 붙여 다시 실행하세요.'
                  % (plan['runs'], len(cands), ', '.join(cands) or '없음'))
            return
        res = run(a.config, a.days, a.until, a.measure)
    except ValueError as ex:
        sys.exit(str(ex))
    json.dump(res, open(a.out, 'w', encoding='utf8'), ensure_ascii=False, indent=1, default=str)
    s = res['scan']
    print(json.dumps(dict(sessions=s['sessions'], auto=sum(s['auto_sessions'].values()), start_median=s['start_median'], blocks=len(s['blocks']), rx=len(res['rx'])), ensure_ascii=False))


if __name__ == '__main__':
    main()
