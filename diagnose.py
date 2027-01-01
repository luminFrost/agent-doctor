#!/usr/bin/env python3
"""진단(새 검사 기준): 대화 기록에서 실제로 일어난 일만 센다.
  - 막힘: hook이 Claude의 도구 호출을 막은 횟수, 답을 다시 쓰게 한 횟수 — 막은 곳을 단정하지 않고 "그 글이 든 파일·등록된 hook"
  - 사용: 플러그인·MCP 서버마다 실제로 부른 횟수(Claude가 부른 skill·agent·도구·MCP 자료 + 사람이 친 /명령)
  - 실림: 그 출처가 사람이 연 세션의 시작 목록에 올라온 수
  - 시작 토큰: 사람이 연 세션마다 첫 응답이 읽은 입력 토큰(실측)
  - 끈 효과(선택, 기본 끔): 동의(--yes) 뒤에만, hook을 모두 끈 한 번용 설정으로 `claude -p`를 실행해 실측
프로그램이 띄운 세션(entrypoint sdk-*, 또는 같은 첫 글로 3번 이상 시작)은 따로 센다(실제 사용·막힘은 센다).
판정(끄기·주인)은 내지 않는다: 사실·근거·주의할 점만, 판단은 사용자가 한다(사람 결정 2026-12-22).
결정 기록: docs/plan/diagnose-decisions.md(이 PC). 표준 라이브러리만(파이썬 3.9). 파일은 읽기만 한다.
  python3 diagnose.py [--days 30] [--until ISO] [--measure [--yes]] --out result.json"""
import argparse, fnmatch, glob, hashlib, json, os, re, shutil, signal, statistics, subprocess, sys, tempfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import structure

HOOK_RE = re.compile(r'(\w+):([\w.-]+) hook error:\s*', re.S)       # "PreToolUse:Write hook error: …"(글 맨 앞)
DENY_RE = re.compile(r'Hook (\w+):([\w.-]+) denied this tool')     # JSON으로 막은 hook(이유 없음)
BLOCKING = ('PreToolUse', 'PermissionRequest')                     # 도구 호출을 실제로 막는 때
CMD_RE = re.compile(r'<command-name>/?([^<\s]+)</command-name>')
LIST_RE = re.compile(r'^- ([\w.-]+:[\w.:-]+|[\w.-]+)(?=[:\s]|$)')   # 목록 한 줄: "- 출처:이름: 설명" 또는 "- 이름: 설명"
GENERIC = {'hook', 'hooks', 'blocked', 'block', 'error', 'warn', 'warning', 'blocked by hook', 'denied', 'info', 'note'}
SKIP_DIRS = ('node_modules', '.git', 'tests', 'test', '__tests__', 'fixtures')
SCRIPT_EXT = ('.js', '.mjs', '.cjs', '.ts', '.py', '.sh', '.rb', '.ps1', '.cmd')
TS_RE = re.compile(r'(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d:\d\d)(\.\d+)?\s?(Z|[+-]\d\d:?\d\d)?$')
SUMMARY_EVENTS = ('Stop',)   # 이 때의 훅 실행은 요약 줄(stop_hook_summary)에 모두 적히고 일부는 hook_success로 한 번 더 적힌다 → 요약 줄로만 센다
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
    frac = (m.group(3) or '.0')[1:7].ljust(6, '0')
    tz = m.group(4) or 'Z'
    tz = '+00:00' if tz == 'Z' else (tz if ':' in tz else tz[:3] + ':' + tz[3:])
    try:
        return datetime.fromisoformat('%sT%s.%s%s' % (m.group(1), m.group(2), frac, tz))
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
        d = json.load(open(p, encoding='utf-8-sig'))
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
    t = re.split(r'[.!?](?:\s|$)|[。\n]', s.strip(), maxsplit=1)[0].strip()
    t = re.sub(r'\s*\((?:denial|attempt) #\d+[^)]*\)\s*$', '', t)
    return re.sub(r'(?<![\w])(?:~|\.{0,2})?/[^\s,;:)]+', '<경로>', t)[:n]   # 글 속 경로는 묶어 센다(파일마다 다른 항목이 되지 않게)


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
        return m.group(1), m.group(2), _first_sentence(t[m.end():].lstrip(': ')), None   # "…denied this tool: 이유"면 이유를 제목으로
    return None


def _list_items(content):
    """skill 목록 글 → 항목들. "- 이름: 설명"으로 시작하는 줄이 새 항목이고, 이어지는 줄은 앞 항목에 붙는다(설명이 여러 줄인 skill)"""
    items = []
    for ln in content.splitlines():
        if ln.startswith('This list is shortened'):      # 목록 끝에 붙는 안내: 항목이 아니다
            break
        if ln.startswith(('The skills below are served by MCP servers', 'End of the skills that MCP servers serve')):      # MCP가 준 skill의 앞뒤에 붙는 안내
            continue
        if LIST_RE.match(ln):
            items.append(ln)
        elif items:
            items[-1] += '\n' + ln
    return [x.rstrip('\n') for x in items]


def _cut_items(content):
    """설명이 '…'로 잘린 항목들. 줄였다는 안내가 있을 때만 본다(원래 '…'로 끝나는 설명도 있다)"""
    return {x for x in _list_items(content) if x.rstrip('"').endswith('…')} if '\nThis list is shortened' in content else set()


def _line_key(e):
    """줄을 알아보는 열쇠: uuid, 없으면 (종류·시각·내용) 지문(옛 기록)"""
    if e.get('uuid'):
        return ('u', str(e['uuid']))
    if e.get('type') in ('user', 'assistant', 'attachment', 'system'):
        body = json.dumps([e.get('type'), e.get('timestamp'), e.get('message'), e.get('attachment'), e.get('subtype'), e.get('hookInfos')], sort_keys=True, ensure_ascii=False, default=str)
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
    files = sorted(glob.glob(os.path.join(glob.escape(pdir), '*', '*.jsonl')) + glob.glob(os.path.join(glob.escape(pdir), '*', '*', 'subagents', '*.jsonl')))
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
    hook_runs, hook_async = defaultdict(lambda: dict(runs=0, ms=0, out_chars=0, blocked=0, days=Counter())), Counter()   # days: 이 PC 날짜별 실행 시간(ms)   # (때, 명령) → 실행 기록
    uses, last_used, invoked, injected = Counter(), {}, Counter(), Counter()
    maybe = defaultdict(set)     # 사용됐을 수도 있음(이름이 모호한 /명령 등): 출처 → 이유
    bare_seen = []
    bare_owner, plain_names, orig_names, cwds = defaultdict(set), set(), {}, set()
    recs, person_files = [], []
    seen_ids = set()

    use_keys = defaultdict(set)      # 출처 → 그 사용을 센 기록의 열쇠(도구 호출 id, 없으면 줄 uuid) — 직접 세어 보기에 쓴다
    use_items = defaultdict(Counter)   # 출처 → 무엇을 불렀나(skill 이름·도구 이름·/명령) → 횟수 — 쓰는 플러그인의 "검토"에 쓴다

    def use(s, ts, inside, key=None, item=None):
        if not s:
            return
        if inside:
            uses[s] += 1
            use_items[s][str(item) if item else '?'] += 1
            if key:
                use_keys[s].add(str(key))
        t = parse_ts(ts)
        if t and (s not in last_used or t > last_used[s]):
            last_used[s] = t

    for f in files:
        rel = f.replace(os.sep, '/')
        sub = '/subagents/' in rel or os.path.basename(f).startswith('agent-')
        proj = rel.split('/')[-4] if '/subagents/' in rel else rel.split('/')[-2]
        R = dict(file=f, cwd=None, talk=False, source=None, sub=sub, entry=None, entry_any=None, first_text=None, here=set(), first=None, copied_start=None, inside=False,
                 started=first_ts_of.get(f), docs={}, sk=set(), cut=set(), skn=set(), ag=set(), tl=set())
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
                    if e.get('cwd'):
                        R['cwd'] = R['cwd'] or str(e['cwd'])
                        if inside:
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
                        if at in ('skill_listing', 'agent_listing_delta', 'deferred_tools_delta', 'mcp_instructions_delta') and not side:
                            cov['listings'] += 1
                        if at == 'instructions' and not side:
                            for x in a.get('files') or []:      # 실제로 실린 지시 문서(CLAUDE.md·규칙·기억 색인): 경로·종류·내용
                                if isinstance(x, dict) and x.get('path'):
                                    old = R['docs'].get(str(x['path']), ('', 0))
                                    R['docs'][str(x['path'])] = (str(x.get('type') or ''), max(old[1], len(str(x.get('content') or ''))))
                        if at == 'skill_listing' and not side:
                            lines = _list_items(str(a.get('content') or ''))     # 설명이 여러 줄인 항목도 한 항목으로
                            names = [LIST_RE.match(ln).group(1).rstrip(':') for ln in lines]
                            names += [str(x) for x in (a.get('names') or [])]
                            if a.get('isInitial') is False:   # 덧붙임(새로 생긴 skill만): 지금 목록에 더하고 같은 이름은 새것으로
                                nm_new = {LIST_RE.match(ln).group(1).rstrip(':') for ln in lines}
                                R['sk'] = {ln for ln in R['sk'] if LIST_RE.match(ln).group(1).rstrip(':') not in nm_new} | set(lines)
                            else:
                                R['sk'] = set(lines)   # 전체 목록: 한 세션은 마지막 전체 목록(+그 뒤 덧붙임)으로 셈, 여러 번 실려도 합치지 않음(사람 결정 2026-12-24)
                            R['cut'] = (R['cut'] | _cut_items(str(a.get('content') or ''))) & R['sk']
                            R['skn'].update(names)
                        elif at == 'agent_listing_delta' and not side:
                            names = [str(x) for x in (a.get('addedTypes') or [])]
                            R['ag'].update(names)
                            R['ag'].difference_update(str(x) for x in (a.get('removedTypes') or []))
                        elif at == 'deferred_tools_delta' and not side:
                            names = [str(x).split(':', 1)[0] for x in (a.get('addedNames') or a.get('addedLines') or [])]
                            R['tl'].update(names)
                            R['tl'].difference_update(str(x).split(':', 1)[0] for x in (a.get('removedNames') or []) if not isinstance(a.get('removedNames'), (int, float)))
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
                        elif at == 'hook_success' and inside:
                            ev = str(a.get('hookEvent') or str(a.get('hookName') or '').split(':')[0])
                            if ev not in SUMMARY_EVENTS:
                                x = hook_runs[(ev, str(a.get('command') or ''), str(e.get('cwd') or R['cwd'] or ''))]
                                x['runs'] += 1
                                x['ms'] += num(a.get('durationMs'))
                                x['days'][t.astimezone().strftime('%Y-%m-%d')] += num(a.get('durationMs'))
                                x['out_chars'] += len(str(a.get('content') or '').strip())
                        elif at == 'async_hook_response' and inside:
                            hook_async[str(a.get('hookEvent') or str(a.get('hookName') or '').split(':')[0])] += 1   # 명령이 적히지 않아 어느 훅인지 모름
                        elif at == 'hook_blocking_error' and inside:
                            be = a.get('blockingError') if isinstance(a.get('blockingError'), dict) else {}
                            hook_runs[(str(a.get('hookEvent') or str(a.get('hookName') or '').split(':')[0]), str(be.get('command') or ''), str(e.get('cwd') or R['cwd'] or ''))]['blocked'] += 1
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
                    if e.get('subtype') == 'stop_hook_summary' and inside:     # 복사본은 위에서 uuid로 이미 걸렀다
                        for i in e.get('hookInfos') or []:
                            if isinstance(i, dict):
                                x = hook_runs[(str(e.get('hookEvent') or 'Stop'), str(i.get('command') or ''), str(e.get('cwd') or R['cwd'] or ''))]
                                x['runs'] += 1
                                x['ms'] += num(i.get('durationMs'))
                                x['days'][t.astimezone().strftime('%Y-%m-%d')] += num(i.get('durationMs'))
                    m = e.get('message')
                    if not isinstance(m, dict):
                        continue
                    if e.get('type') == 'assistant' and not side:
                        R['talk'] = True
                    elif e.get('type') == 'user' and not side and not e.get('isMeta'):
                        tx = _text(m.get('content')) if not isinstance(m.get('content'), list) else ''
                        if tx.strip() and not re.match(r'\s*<command-name>/?(mcp|plugin|config|login|logout|status|help|doctor|reload-plugins|clear)</command-name>', tx) \
                                and not re.match(r'\s*<local-command-(stdout|stderr|caveat)>', tx):   # 관리 명령이 남긴 출력 줄도 대화가 아님
                            R['talk'] = True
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
                                use(src(inp.get('skill')), raw_ts, inside, b.get('id') or e.get('uuid'), inp.get('skill'))
                            elif nm in ('Agent', 'Task'):
                                use(src(inp.get('subagent_type')), raw_ts, inside, b.get('id') or e.get('uuid'), inp.get('subagent_type'))
                            elif nm in ('ReadMcpResourceTool', 'ListMcpResourcesTool') and inp.get('server'):
                                sv = str(inp['server'])
                                use(src(sv) if sv.startswith('plugin:') else 'mcp:' + norm_server(sv), raw_ts, inside, b.get('id') or e.get('uuid'), nm)
                            else:
                                use(src(nm), raw_ts, inside, b.get('id') or e.get('uuid'), nm)
                    elif e.get('type') == 'user':
                        c = m.get('content')
                        if not side and not e.get('isMeta') and not e.get('isCompactSummary'):
                            typed = _text(c) if not isinstance(c, list) else '\n'.join(_text(x.get('text', '')) for x in c if isinstance(x, dict) and x.get('type') == 'text')
                            if typed.lstrip().startswith('<command-'):   # 사람이 친 명령은 메시지 맨 앞(붙여 넣은 기록 속 명령은 아님)
                                cm = CMD_RE.search(typed)
                                if cm:
                                    cmd = cm.group(1).lstrip('/')
                                    if cmd.startswith('mcp__'):
                                        use('mcp:' + cmd[len('mcp__'):].split('__', 1)[0], raw_ts, inside, e.get('uuid'), '/' + cmd)
                                    elif ':' in cmd:
                                        use(src(cmd), raw_ts, inside, e.get('uuid'), '/' + cmd)
                                    else:
                                        bare_seen.append((cmd, raw_ts, inside, e.get('uuid')))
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
                                blocks.append((raw_ts or '', proj, nm, tgt, pb[2], pb[3] or '', pb[0], str(inp.get('command') or ''), str(e.get('cwd') or R['cwd'] or '')))
                except (AttributeError, TypeError, ValueError, KeyError):
                    cov['lines_skipped'] += 1
        recs.append(R)
    # 접두 없이 친 /명령: 목록에서 주인이 하나뿐이고 내 skill·기본 명령과 겹치지 않을 때만 그 플러그인의 사용. 모호하면 "사용됐을 수도"
    nin = Counter(c for c, _, ins, _k in bare_seen if ins)
    for cmd, ts, ins, ukey in bare_seen:
        own = bare_owner.get(cmd) or set()
        if len(own) == 1 and cmd not in plain_names:
            use('plugin:' + next(iter(own)), ts, ins, ukey, '/' + cmd)
        elif ins:
            for o in own:
                maybe['plugin:' + o].add('같은 이름의 /%s 명령을 %d번 침(어느 쪽인지 모름)' % (cmd, nin[cmd]))
    # 사람 세션 / 프로그램이 띄운 세션
    firsts = Counter(R['first_text'] for R in recs if not R['sub'] and R['inside'] and R['first_text'])
    sessions, auto, starts, loaded, empty = 0, Counter(), [], Counter(), 0
    start_docs, cwd_sessions, per, per_src = {}, Counter(), defaultdict(list), defaultdict(lambda: defaultdict(list))
    listing_at = []       # 그 세션을 연 시각(목록을 연 순서로 세운다)
    listing_series = []   # 사람 세션마다 실린 skill·명령 목록(날짜·글자·항목·이름만 실린 수·출처별 글자)
    for R in recs:
        if R['sub'] or not R['inside']:
            continue
        if not R['talk']:
            empty += 1                     # 입력·응답이 없는 세션(열기만 함, /mcp 같은 관리 명령만)
            continue
        ent = str(R['entry'] or R['entry_any'] or '')
        prog = ent.startswith('sdk') or R['source'] == 'sdk'
        if not prog and R['source'] is None and R['first_text'] and not R['first_text'].startswith('<command-') and firsts[R['first_text']] >= AUTO_REPEAT:
            prog = True                    # 누가 쳤는지 기록이 없는 옛 꼴: 같은 첫 글로 여러 번 시작했으면 프로그램으로 본다
        if prog:
            auto[R['first_text'] or '(첫 글 없음)'] += 1
            continue
        sessions += 1
        person_files.append(os.path.splitext(os.path.basename(R['file']))[0])   # 직접 세어 보기의 열쇠(사람 세션 파일 이름)
        for s in R['here']:
            loaded[s] += 1
        if R['cwd']:
            cwd_sessions[R['cwd']] += 1
        for p, (ty, ch) in R['docs'].items():   # 한 세션에서 다시 실려도(압축 뒤 등) 한 번
            x = start_docs.setdefault(p, dict(type=ty, chars=0, sessions=0))
            x['chars'], x['sessions'] = max(x['chars'], ch), x['sessions'] + 1
        if R['docs']:
            per['docs'].append(len(R['docs']))
            per['doc_chars'].append(sum(ch for _, ch in R['docs'].values()))
        if R['sk'] or R['ag'] or R['tl']:
            per['skills'].append(len(R['sk']))
            per['skill_chars'].append(sum(len(x) + 1 for x in R['sk']))
            per['agents'].append(len(R['ag']))
            per['tools'].append(len(R['tl']))
            got = defaultdict(Counter)       # 플러그인별로 Claude 목록에 뜬 수(이름 접두가 플러그인 이름)
            for kind, ns in (('skills', R['skn']), ('agents', R['ag'])):
                for nm in ns:
                    got['plugin:' + norm_server(nm.split(':', 1)[0]) if ':' in nm else '(접두 없음)'][kind] += 1
            for ln in R['sk']:                # 목록 글자 수도 출처별로(줄 + 줄바꿈)
                mm = LIST_RE.match(ln)
                nm = mm.group(1).rstrip(':') if mm else ''
                got['plugin:' + norm_server(nm.split(':', 1)[0]) if ':' in nm else '(접두 없음)']['chars'] += len(ln) + 1
            for nm in R['tl']:                # MCP 서버별 도구 이름 수(mcp__서버__도구)
                if nm.startswith('mcp__'):
                    got['mcp:' + norm_server(nm[len('mcp__'):].split('__', 1)[0])]['tools'] += 1
            for k, c in got.items():
                for kind in ('skills', 'agents', 'chars', 'tools'):
                    per_src[k][kind].append(c[kind])
            if R['sk']:
                st = R['started']
                listing_at.append(st.timestamp() if st else 0)
                listing_series.append(dict(day=st.astimezone().strftime('%Y-%m-%d') if st else None, chars=sum(len(x) + 1 for x in R['sk']), items=len(R['sk']),
                                           name_only=sum(1 for x in R['sk'] if ': ' not in x),   # 설명 없이 이름만 실린 항목(글자 예산에 걸려 설명이 빠짐)
                                           cut=len(R['cut']),      # 설명이 잘린 항목(새 형식)
                                           by_source={k: c['chars'] for k, c in sorted(got.items()) if c['chars']}))
        if R['first'] and R['copied_start'] is not True and R['started'] is not None and R['started'] >= begin:
            starts.append(R['first'])      # 기간 안에서 시작한(이어 연 것이 아닌) 세션의 진짜 시작만
    cov['attachments'] = dict(sorted(cov['attachments'].items()))
    known = [t for t in first_ts_of.values() if t]
    cov['earliest_log'] = min(known).isoformat() if known else None
    cov['window_covered'] = bool(known) and min(known) <= begin
    return dict(begin=begin.isoformat(), end=end.isoformat(), days=days, sessions=sessions, empty_sessions=empty, person_sessions=sorted(person_files),
                session_cwds=sorted({R['cwd'] for R in recs if R['cwd'] and R['inside']}), auto_sessions=dict(sorted(auto.items())),
                all_program=bool(auto) and sessions == 0,
                blocks=sorted(blocks), answer_blocks=sorted(answer_blocks), use_keys={k: sorted(v) for k, v in sorted(use_keys.items())}, use_items={k: dict(sorted(v.items(), key=lambda kv: (-kv[1], kv[0]))) for k, v in sorted(use_items.items())},
                hook_runs=[dict(event=ev, command=c, cwd=cw, **dict(x, days=dict(sorted(x['days'].items())))) for (ev, c, cw), x in sorted(hook_runs.items())], hook_async=dict(sorted(hook_async.items())), uses=dict(sorted(uses.items())),
                last_used={k: v.isoformat() for k, v in sorted(last_used.items())}, invoked=dict(sorted(invoked.items())),
                injected=dict(sorted(injected.items())), maybe={k: sorted(v) for k, v in sorted(maybe.items())},
                loaded=dict(sorted(loaded.items())), server_names=dict(sorted(orig_names.items())), cwds=sorted(cwds),
                starts=starts, start_median=int(statistics.median(starts)) if starts else None, coverage=cov,
                start_docs=dict(sorted(start_docs.items())), cwd_sessions=dict(sorted(cwd_sessions.items())),
                listing_series=[x for _, x in sorted(zip(listing_at, listing_series), key=lambda p: p[0])],
                start_size=dict(doc_sessions=len(per['docs']), list_sessions=len(per['skills']), cap=_listing_cap(listing_series),
                                per_source={k: dict(skills=_med(v['skills']), agents=_med(v['agents']), chars=_med(v['chars']), tools=_med(v['tools']), sessions=len(v['skills']),
                                                  chars_all=_med(v['chars'] + [0] * max(0, len(per['skills']) - len(v['chars'])))) for k, v in sorted(per_src.items())},
                                doc_chars_max=max(per['doc_chars']) if per['doc_chars'] else None, **{k + '_median': _med(per[k]) for k in ('docs', 'doc_chars', 'skills', 'skill_chars', 'agents', 'tools')}))


def _listing_cap(series):
    """목록 글자 예산(상한) 판정: 이름만 실리거나 설명이 잘린 항목이 있는 세션이 절반 이상이면 상한에 걸린 것 — 이때 하나를 꺼도 목록 글자는 그만큼 줄지 않는다(빈자리를 다른 설명이 채움)"""
    if not series:
        return dict(hit=False, sessions=0, hit_sessions=0, name_only_median=None, chars_min=None, chars_max=None, chars_median=None)
    short = [x['name_only'] + x['cut'] for x in series]
    hs = [n for n in short if n]
    return dict(hit=len(hs) * 2 >= len(series), sessions=len(series), hit_sessions=len(hs), name_only_median=_med(short),
                chars_min=min(x['chars'] for x in series), chars_max=max(x['chars'] for x in series), chars_median=_med([x['chars'] for x in series]))


def _med(xs):
    return int(round(statistics.median(xs))) if xs else None


# ---------------- 설치 정보 ----------------
USER_FILES = set()   # set_user_files가 채운다: 사용자·관리 설정 파일(프로젝트 것이 아님)


def set_user_files(config):
    USER_FILES.clear()
    USER_FILES.update([os.path.join(config, 'settings.json'), os.path.join(config, 'settings.local.json')] + MANAGED)


def project_of(sf):
    """설정 파일이 프로젝트 것이면 그 프로젝트 폴더(…/<프로젝트>/.claude/settings*.json), 아니면 None"""
    if sf in USER_FILES:
        return None
    d = os.path.dirname(sf)
    return os.path.dirname(d) if os.path.basename(d) == '.claude' else None


def live(P):
    """지금 켜 둔 플러그인으로 볼까: 계정에서 끄고 몇몇 프로젝트에만 켜진 것은 아니다(그 프로젝트 이름은 only에)"""
    return bool(P.get('enabled')) and not P.get('only')


def installed_plugins(plugins_json, settings_files):
    """플러그인 이름 → {ids, enabled, enabled_by, user_on, proj_on, paths, scopes, features, hook_files}.
    켜짐은 범위별: 사용자·관리 설정(나중 것이 이김) 위에 프로젝트 설정이 그 프로젝트에서만 덮는다"""
    enabled, enabled_by, proj_vals = {}, defaultdict(list), defaultdict(dict)
    for sf in settings_files:
        s = load_json(sf) or {}
        ep = s.get('enabledPlugins')
        pd = project_of(sf)
        for k, v in (ep.items() if isinstance(ep, dict) else []):
            if pd:
                proj_vals[str(k)][pd] = bool(v)
            else:
                enabled[str(k)] = bool(v)
            if v:
                enabled_by[str(k)].append(sf)
    d = load_json(plugins_json) or {}
    out = {}
    pl = d.get('plugins') if isinstance(d.get('plugins'), dict) else {}
    for pid, recs in sorted(pl.items()):
        if not isinstance(recs, list):
            continue
        P = out.setdefault(norm_server(pid.split('@', 1)[0]), dict(ids=[], enabled=False, user_on=False, proj_on={}, enabled_by=[], paths=[], scopes=set()))
        P['ids'].append(pid)
        P['user_on'] = P['user_on'] or enabled.get(pid, False)
        for pd, v in proj_vals.get(pid, {}).items():
            P['proj_on'][pd] = P['proj_on'].get(pd, False) or v
        P['enabled'] = P['user_on'] or any(P['proj_on'].values())
        P['enabled_by'] += enabled_by.get(pid, [])
        for r in recs:
            if isinstance(r, dict) and r.get('installPath'):
                P['paths'].append(str(r['installPath']))
                P['scopes'].add(str(r.get('scope') or 'user'))
    for k, v in sorted(enabled.items()):     # 설치 기록에 없어도 켜 둔 것
        if v:
            P = out.setdefault(norm_server(k.split('@', 1)[0]), dict(ids=[], enabled=True, user_on=True, proj_on={}, enabled_by=[], paths=[], scopes={'user'}))
            P['enabled'] = P['user_on'] = True
            if k not in P['ids']:
                P['ids'].append(k)
                P['enabled_by'] += enabled_by.get(k, [])
    for P in out.values():
        P['only'] = sorted(d for d, v in P['proj_on'].items() if v) if not P['user_on'] and any(enabled.get(i) is False for i in P['ids']) else []      # 계정에서 껐는데 다시 켠 프로젝트
        P['scopes'] = sorted(P['scopes'])
        P['hook_files'], P['inline_hooks'], feats = [], [], set()
        for p in P['paths']:
            hf, fs, inl = _plugin_parts(p)
            P['hook_files'] += hf
            P['inline_hooks'] += [(p, x) for x in inl]
            feats |= fs
        P['features'] = sorted(feats)
    return out


def _plugin_parts(path):
    """플러그인 폴더 → (hook 정의 파일들, 부르지 않아도 도는 기능)"""
    hf, f, inline = [], set(), []
    pj = load_json(os.path.join(path, '.claude-plugin', 'plugin.json')) or {}
    h = pj.get('hooks')
    cand = [os.path.join(path, 'hooks', 'hooks.json')]
    for x in (h if isinstance(h, list) else [h]):
        if isinstance(x, str):
            cand.append(os.path.normpath(os.path.join(path, x)))
        elif isinstance(x, dict) and x:
            f.add('hook')
            inline.append(x)                # plugin.json에 바로 적은 hook 정의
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
    if os.path.isdir(os.path.join(path, 'monitors')) or pj.get('monitors'):
        f.add('감시(monitor)')
    if pj.get('dependencies'):
        f.add('다른 플러그인에 기댐')
    return hf, f, inline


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


# ---------------- 구조: 무엇이 어디에 몇 개 ----------------
KINDS = ('지시 문서', '조건부 지시 문서', 'skill', 'agent', '명령', '출력 스타일')
LOAD_NOTE = {
    '지시 문서': '세션마다 내용 전체가 실림(CLAUDE.md·CLAUDE.local.md·rules)',
    '조건부 지시 문서': '앞머리 paths에 맞는 파일을 다룰 때만 실림',
    'skill': '세션마다 이름·설명이 목록으로 실리고, 부를 때 본문',
    'agent': '세션마다 이름·설명이 목록으로 실리고, 부를 때 본문',
    '명령': '세션마다 이름·설명이 목록으로 실리고(skill 목록에 함께), 칠 때 본문',
    '출력 스타일': '고른 것만 실림',
    'hook': '정해진 때(도구 전후·답 끝 등)마다 실행됨. 글이 실리는 것은 hook이 돌려준 것뿐',
    'MCP 서버': '도구 이름이 목록으로 실리고, 쓸 때 설명',
}


def _files(base, pattern):
    """base 아래 pattern에 맞는 파일. 숨은 폴더(.trash 등)·node_modules·.git 안은 뺀다"""
    out = []
    for p in glob.glob(os.path.join(glob.escape(base), pattern), recursive=True):   # 경로의 [ ]·* 는 글자 그대로
        parts = os.path.relpath(p, base).split(os.sep)[:-1]
        if os.path.isfile(p) and not any(x.startswith('.') or x in ('node_modules',) for x in parts):
            out.append(p)
    return sorted(out)


def _conditional(p):
    """앞머리(--- … ---)에 paths가 있는 규칙: 그 파일을 다룰 때만 실린다"""
    try:
        head = open(p, encoding='utf8', errors='replace').read(4000)
    except OSError:
        return False
    m = re.match(r'---\s*\n(.*?)\n---', head, re.S)
    return bool(m) and bool(re.search(r'^paths\s*:', m.group(1), re.M))


def _claude_dir_kinds(cd):
    """.claude 폴더 하나의 문서: 종류 → 경로 목록"""
    k = defaultdict(list)
    for p in _files(os.path.join(cd, 'rules'), '**/*.md'):
        k['조건부 지시 문서' if _conditional(p) else '지시 문서'].append(p)
    k['skill'] = _files(os.path.join(cd, 'skills'), '**/SKILL.md')
    k['agent'] = _files(os.path.join(cd, 'agents'), '**/*.md')
    k['명령'] = _files(os.path.join(cd, 'commands'), '**/*.md')
    k['출력 스타일'] = _files(os.path.join(cd, 'output-styles'), '**/*.md')
    return {x: v for x, v in k.items() if v}


PLUGIN_FILES = {}
PLUGIN_MCP = {}       # 플러그인 폴더 → MCP 서버 이름들


def _plugin_files(path):
    if path not in PLUGIN_FILES:
        _plugin_kinds(path)
    return PLUGIN_FILES.get(path, [])


def _plugin_kinds(path):
    """플러그인 폴더 하나: 종류 → 개수, MCP 서버 수, hook 수"""
    PLUGIN_FILES[path] = []
    pj = load_json(os.path.join(path, '.claude-plugin', 'plugin.json')) or {}
    out = {}
    for kind, key, sub, pat in (('skill', 'skills', 'skills', '**/SKILL.md'), ('agent', 'agents', 'agents', '**/*.md'),
                                ('명령', 'commands', 'commands', '**/*.md'), ('출력 스타일', 'outputStyles', 'output-styles', '**/*.md')):
        dirs = [os.path.join(path, sub)]
        extra = pj.get(key)
        for x in (extra if isinstance(extra, list) else [extra]):
            if isinstance(x, str):
                dirs.append(os.path.normpath(os.path.join(path, x)))
        found = set()
        for d in dirs:
            found.update(_files(d, pat) if os.path.isdir(d) else ([d] if d.endswith('.md') and os.path.isfile(d) else []))
        if found:
            out[kind] = len(found)
            PLUGIN_FILES.setdefault(path, []).extend((kind, os.path.relpath(x, path)) for x in sorted(found))
    mcp = set()
    m = load_json(os.path.join(path, '.mcp.json')) or {}
    mcp.update((m.get('mcpServers') if isinstance(m.get('mcpServers'), dict) else {}).keys())
    pm = pj.get('mcpServers')
    if isinstance(pm, dict):
        mcp.update(pm.keys())
    elif isinstance(pm, str):
        mm = (load_json(os.path.normpath(os.path.join(path, pm))) or {}).get('mcpServers')   # 남이 만든 파일: 꼴이 다르면 건너뜀
        mcp.update(mm.keys() if isinstance(mm, dict) else [])
    PLUGIN_MCP[path] = sorted(mcp)
    hf, _, inline = _plugin_parts(path)
    nh = sum(len(_hook_entries(load_json(f) or {})) for f in hf) + sum(len(_hook_entries({'hooks': x})) for x in inline)
    return out, len(mcp), nh


def instr_chain(cwd, config):
    """그 폴더와 상위 폴더(맨 위 / 제외)의 CLAUDE.md·CLAUDE.local.md·.claude/CLAUDE.md. 설정 폴더 안의 것은 계정 것이라 뺀다"""
    out, d = [], os.path.abspath(cwd)
    while os.path.dirname(d) != d:
        for nm in ('CLAUDE.md', 'CLAUDE.local.md', os.path.join('.claude', 'CLAUDE.md')):
            p = os.path.join(d, nm)
            if os.path.isfile(p) and not _in_dir(p, os.path.abspath(config)):
                out.append(p)
        d = os.path.dirname(d)
    return out


def _claude_dirs_up(cwd, config):
    """그 폴더와 상위 폴더의 .claude 폴더(설정 폴더 제외)"""
    out, d = [], os.path.abspath(cwd)
    while os.path.dirname(d) != d:
        cd = os.path.join(d, '.claude')
        if os.path.isdir(cd) and os.path.abspath(cd) != os.path.abspath(config):
            out.append(cd)
        d = os.path.dirname(d)
    return out


WRITE_TOOLS = ('Write', 'Edit', 'MultiEdit', 'NotebookEdit')


def _prompt_text(e):
    """사람이 친 요청 글(도구 결과·메타 제외). 명령 꼴(<command-name>)은 태그를 벗겨 짧게"""
    if e.get('type') != 'user' or e.get('isMeta') or e.get('isCompactSummary'):
        return None
    c = (e.get('message') or {}).get('content')
    if isinstance(c, list):
        c = ' '.join(str(x.get('text') or '') for x in c if isinstance(x, dict) and x.get('type') == 'text')
    t = str(c or '').strip()
    if not t or t.startswith(('<local-command', '<system-reminder', '<task-notification')):
        return None
    t = re.sub(r'<command-(?:message|name)>.*?</command-(?:message|name)>', lambda m: re.sub(r'<[^>]+>', ' ', m.group(0)) if 'command-name' in m.group(0) else ' ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', ' ', t)
    return re.sub(r'\s+', ' ', t).strip()[:80] or None


def _ts_day(ts):
    """기록 시각 → 'YYYY-MM-DD'(읽을 수 있는 시각일 때만, 아니면 None)"""
    t = parse_ts(ts)
    return t.date().isoformat() if t else None


def file_trace(pdir):
    """모든 대화 기록(기간과 무관)에서 Claude가 파일 도구로 쓴 기록: 경로 → {created, edited, sub, first, last, prompt, texts}.
    오류(훅이 막음 등)로 끝난 쓰기는 세지 않는다. 같은 도구 호출(복사본)은 한 번"""
    files = sorted(glob.glob(os.path.join(glob.escape(pdir), '*', '*.jsonl')) + glob.glob(os.path.join(glob.escape(pdir), '*', '*', 'subagents', '*.jsonl')))
    calls, done, out, results, bash = {}, set(), {}, [], {}
    for f in files:
        sub = '/subagents/' in f.replace(os.sep, '/')
        prompt = None
        try:
            fh = open(f, encoding='utf8', errors='replace')
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"tool_use"' not in line and '"tool_result"' not in line and '"user"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(e, dict) or not isinstance(e.get('message'), dict):
                    continue
                side = sub or bool(e.get('isSidechain'))
                if not side:
                    pt = _prompt_text(e)
                    if pt:
                        prompt = pt
                c = e['message'].get('content')
                for b in c if isinstance(c, list) else []:
                    if not isinstance(b, dict) or not isinstance(b.get('id', ''), str) or not isinstance(b.get('tool_use_id', ''), str):
                        continue                                  # 이상한 꼴(남이 만든 기록 등): 건너뜀
                    if b.get('type') == 'tool_use' and b.get('name') in WRITE_TOOLS and b.get('id') in calls:
                        if calls[b['id']][5] is None and not side and prompt:     # 복사본을 먼저 읽어 요청을 몰랐으면 원래 것에서 채움
                            calls[b['id']] = calls[b['id']][:5] + (prompt,)
                    elif b.get('type') == 'tool_use' and b.get('name') == 'Bash' and b.get('id') and b['id'] not in bash:
                        cmd = str((b.get('input') or {}).get('command') or '') if isinstance(b.get('input'), dict) else ''
                        if WRITE_CMD.search(cmd):
                            bash[b['id']] = [cmd, _ts_day(e.get('timestamp')), None if side else prompt, None]
                    elif b.get('type') == 'tool_result' and b.get('tool_use_id') in bash and bash[b['tool_use_id']][3] is None:
                        bash[b['tool_use_id']][3] = not b.get('is_error')
                    elif b.get('type') == 'tool_use' and b.get('name') in WRITE_TOOLS and b.get('id'):
                        inp = b.get('input') if isinstance(b.get('input'), dict) else {}
                        fp = inp.get('file_path') or inp.get('notebook_path')
                        if fp:
                            txt = str(inp.get('content') or inp.get('new_string') or '') + ''.join(str(x.get('new_string') or '') for x in (inp.get('edits') if isinstance(inp.get('edits'), list) else []) if isinstance(x, dict))
                            calls[b['id']] = (os.path.normpath(str(fp)), _ts_day(e.get('timestamp')) or '', b['name'], txt, side, None if side else prompt)
                    elif b.get('type') == 'tool_result' and b.get('tool_use_id') in calls and b['tool_use_id'] not in done:
                        done.add(b['tool_use_id'])
                        results.append((b['tool_use_id'], bool(b.get('is_error')), _text(b.get('content'))))
    for tid, err, rt in results:     # 모든 파일을 읽은 뒤 셈(요청 글이 채워진 다음)
        if err:
            continue
        fp, ts, nm, txt, sd, pr = calls[tid]
        x = out.setdefault(fp, dict(created=0, edited=0, sub=0, first=None, last=None, prompt=None, texts=[]))
        x['created' if (nm == 'Write' and 'created' in rt.lower()) else 'edited'] += 1
        x['sub'] += sd
        day = ts[:10] or None
        if day and (x['first'] is None or day < x['first']):
            x['first'], x['prompt'] = day, pr
        if day and (x['last'] is None or day > x['last']):
            x['last'] = day
        x['texts'].append((day, txt, pr))
    return out, [(c, d, pr) for c, d, pr, ok in bash.values() if ok]


WRITE_CMD = re.compile(r'(?<![0-9&>])>>?(?!&)(?!\s*/dev/null)|\btee\b|\bcp\b|\bmv\b|\bsed\s+-i|\bperl\s+-[a-z]*i|\binstall\b|\bln\b|\btouch\b|open\([^)]*[\'"][wa]|write_text|\.write\(|json\.dump\(')


def _path_forms(p):
    home = os.path.expanduser('~')
    out = [p]
    if _in_dir(p, home):
        rest = p[len(home):]
        out += ['~' + rest, '$HOME' + rest, '${HOME}' + rest]
    return out


def shell_trace(p, bash):
    """셸 명령에 그 파일 경로가 쓰기 꼴(>·tee·cp·sed -i·open(..'w') 등)과 함께 나온 흔적(성공한 명령만): {count, first, prompt} 또는 None"""
    forms = _path_forms(p)
    hits = [(d, pr) for c, d, pr in bash if _writes_to(c, forms)]
    if not hits:
        return None
    first = min(hits, key=lambda h: h[0] or '9')
    return dict(count=len(hits), first=first[0], prompt=first[1])


def _writes_to(c, forms, depth=0):
    """그 경로가 쓰기의 대상인가: > · >> · tee · sed/perl -i · cp/mv/install/ln의 마지막 인자 · touch · 파이썬·노드 open(…,'w')·write_text·writeFileSync"""
    q = r'["\']?'
    end = r'["\']?(?=$|[\s;|&)])'
    for f in forms:
        if f not in c:                   # 빠른 거르기: 경로가 명령에 없으면 볼 것 없음
            continue
        e = re.escape(f)
        pats = [r'(?<![0-9&>])>>?\s*' + q + e + end,
                r'\btee\s+(?:-a\s+)?' + q + e + end,
                r'\b(?:sed|perl)\s+-[a-zA-Z]*i\b[^;&|\n]*' + q + e + end,
                r'\b(?:cp|mv|install|ln)\b[^;&|\n]*\s' + q + e + r'["\']?\s*(?=$|[;&|\n)])',
                r'\btouch\b[^;&|\n]*' + q + e + end,
                r'(?:open|writeFileSync|appendFileSync)\(\s*' + q + e + r'["\']?\s*,\s*["\'](?:w|a)',
                r'Path\(\s*' + q + e + r'["\']?\s*\)\.write_(?:text|bytes)']
        if any(re.search(x, c) for x in pats):
            return True
        for m in re.finditer(r'(\w+)\s*=\s*' + q + e + r'["\']', c):     # p='경로' … open(p,'w') / json.dump(…, open(p,'w'))
            v = re.escape(m.group(1))
            if re.search(r'(?:open|writeFileSync|appendFileSync)\(\s*' + v + r'\s*,\s*["\'](?:w|a)|\b' + v + r'\.write_(?:text|bytes)\(', c):
                return True
        if depth == 0:                   # 셸 변수: S=~/.claude/settings.json; … mv $S.tmp $S
            for m in re.finditer(r'(?<![\w$])(\w+)=' + q + e + r'["\']?(?=$|[\s;&|])', c):
                if _writes_to(c, ['$' + m.group(1), '${%s}' % m.group(1)], 1):
                    return True
    return False


# ---------------- 내 문서 내용: 같거나 비슷한 줄, 조건부 규칙, Claude 내용 분석 ----------------
UNIT_MIN = 10                     # 기호를 뺀 글자가 이보다 짧은 줄은 내용 줄로 세지 않는다
COND_RE = re.compile(r'(할 때|하면|이면|일 때|경우|때는|때만|\bwhen\b|\bif\b|\bbefore\b|\bafter\b)', re.I)
BULLET_RE = re.compile(r'^\s*(?:[-*+]|\d+[.)])\s+')


def _norm_unit(s):
    return re.sub(r'[\W_]+', '', s.lower())


COMMENT_RE = re.compile(r'<!--.*?-->', re.S)     # Claude Code는 지시 문서의 HTML 주석을 싣지 않는다(기록에서 확인)


def _doc_units(text, least=UNIT_MIN):
    """(줄 번호, 글) — 앞머리·코드 블록·HTML 주석·제목·짧은 줄 제외"""
    text = COMMENT_RE.sub(lambda m: '\n' * m.group(0).count('\n'), text)   # 줄 번호는 그대로
    lines = text.splitlines()
    i, out, fence = 0, [], False
    if lines and lines[0].strip() == '---':
        for j in range(1, len(lines)):
            if lines[j].strip() == '---':
                i = j + 1
                break
    for n in range(i, len(lines)):
        ln = lines[n]
        if ln.strip().startswith('```'):
            fence = not fence
            continue
        if fence or ln.lstrip().startswith('#'):
            continue
        t = BULLET_RE.sub('', ln).strip()
        if len(_norm_unit(t)) >= least:
            out.append((n + 1, t))
    return out


def _load_mode(p, kind):
    if kind == '지시 문서':
        return 'always'
    if kind == '조건부 지시 문서':
        return 'conditional'
    if kind == '기억':
        return 'always' if os.path.basename(p) == 'MEMORY.md' else 'on_demand'
    return 'on_demand'


def _repo_place(p, cache):
    """(저장소, 작업 폴더 안 상대 경로) — 저장소가 아니면 None. 같은 값이면 같은 저장소의 다른 작업 폴더에 있는 같은 파일"""
    d = os.path.dirname(p)
    if d not in cache:
        try:
            r = subprocess.run(['git', '-C', d, 'rev-parse', '--path-format=absolute', '--git-common-dir', '--show-toplevel'], capture_output=True, text=True, timeout=10)
            out = r.stdout.split('\n') if r.returncode == 0 else []
            cache[d] = (os.path.realpath(out[0].strip()), os.path.realpath(out[1].strip())) if len(out) >= 2 and out[0].strip() and out[1].strip() else None
        except (OSError, subprocess.TimeoutExpired):
            cache[d] = None
    c = cache[d]
    return (c[0], os.path.relpath(os.path.realpath(p), c[1])) if c else None


def doc_facts(files):
    """내가 둔 문서(claude.ai에서 받은 skill 제외)의 크기·실리는 방식·조건부 규칙, 같은 줄(기호·띄어쓰기·번호만 다름) 묶음"""
    docs, units = [], []
    for p, x in sorted(files.items()):
        if '/skills/synced/' in p.replace(os.sep, '/') or not os.path.isfile(p):
            continue
        try:
            text = open(p, encoding='utf8', errors='replace').read()
        except OSError:
            continue
        us = _doc_units(text)
        load = _load_mode(p, x.get('kind'))
        cond = [t for _, t in us if COND_RE.search(t)] if load == 'always' else []
        docs.append(dict(path=p, kind=x.get('kind'), load=load, chars=len(text), comment_chars=sum(len(m) for m in COMMENT_RE.findall(text)), units=len(us), cond_units=len(cond), cond_chars=sum(len(t) for t in cond)))
        units += [(p, n, t, _norm_unit(t)) for n, t in (_doc_units(text, structure.RULE_SAME_MIN) if x.get('kind') in ('지시 문서', '조건부 지시 문서') else us)]   # 짧은 규칙도 통째로 같으면 겹친 것
    # 같은 줄(기호·띄어쓰기·번호만 다름)만 묶는다 — 뜻이 비슷한 것은 Claude 내용 분석 몫(기준 B4, 사람 결정 2026-12-22)
    buckets = defaultdict(list)
    for u in units:
        buckets[u[3]].append(u)
    rcache, dups = {}, []
    for key, mem in buckets.items():
        if len(mem) < 2:
            continue
        files_in = {u[0] for u in mem}
        places = {_repo_place(u[0], rcache) for u in mem}
        # 사본: 파일이 둘 이상이고, 모두 같은 저장소의 "같은 상대 경로" 파일(작업 폴더만 다름)
        copies = len(files_in) > 1 and len(places) == 1 and None not in places
        dups.append(dict(kind='same', score=1.0, copies=copies, one_file=len(files_in) == 1, apart=structure.apart(files_in),
                         items=[dict(path=u[0], line=u[1], text=u[2]) for u in sorted(mem, key=lambda u: (u[0], u[1]))]))
    dups.sort(key=lambda d: (d['copies'], -len(d['items']), d['items'][0]['path'], d['items'][0]['line']))
    return dict(docs=docs, dups=dups)


REVIEW_TYPES = ('merge', 'to_skill', 'to_account', 'shorten', 'conflict', 'move')
REVIEW_MAX = 120000                # Claude에게 보내는 문서 글자 상한(넘는 문서는 빼고 그 사실을 적는다)


def review_prompt(R, exclude=()):
    """exclude: 사람이 동의 시트에서 뺀 문서 경로 — 보내는 글에서 빼고, 지문(digest)도 그에 따라 바뀐다"""
    ex = {os.path.normpath(x) for x in exclude or ()}
    parts, left, skipped = [], REVIEW_MAX, []
    for d in sorted(R['docs'], key=lambda d: (d['load'] != 'always', d['chars'], d['path'])):   # 매번 실리는 것 먼저, 그다음 작은 것부터(빠지는 문서 수 최소)
        if os.path.normpath(d['path']) in ex:
            continue
        try:
            t = open(d['path'], encoding='utf8', errors='replace').read()
        except OSError:
            continue
        if len(t) > left:
            skipped.append(d['path'])
            continue
        left -= len(t)
        parts.append('=== 파일: %s (종류: %s, 실리는 방식: %s, 실리는 글 %d자, 파일 %d자 — 차이는 실리지 않는 HTML 주석) ===\n%s' % (d['path'], d['kind'], d['load'], d['chars'] - d.get('comment_chars', 0), len(t), t))
    head = ('아래는 한 사람의 Claude Code 문서(지시 문서·규칙·기억·skill)입니다. 내용을 읽고, 더 적게 읽히고 덜 겹치게 고칠 제안을 하세요.\n'
            '- 종류: merge(여러 파일의 같은 뜻을 한곳으로), to_account(여러 프로젝트에 같은 규칙 → 계정 지시 문서 ~/.claude/CLAUDE.md로), '
            'to_skill(매번 실리는 문서 속 특정 작업에만 필요한 절차 → skill로 옮겨 필요할 때만 읽게), shorten(길지만 줄일 수 있음), conflict(서로 어긋나는 규칙), move(다른 곳이 맞음)\n'
            '- 근거는 파일에 있는 문장을 그대로 인용하세요(quotes의 text는 원문 일부를 그대로). 인용 없는 제안은 버려집니다.\n'
            '- 같은 저장소의 다른 작업 폴더(worktree)에 있는 같은 파일은 사본이니 합치라고 하지 마세요.\n'
            '- 계정 지시 문서(~/.claude/CLAUDE.md)는 모든 프로젝트의 모든 세션에 실립니다. 그리로 옮기면 매번 실리는 글이 늘 수 있으니 effect에 늘고 주는 양을 함께 적으세요.\n'
            '- 실리는 규칙: CLAUDE.md·CLAUDE.local.md·.claude/rules는 세션을 연 폴더와 그 위 폴더의 것이 매번 실림(paths 앞머리가 있으면 그 경로를 다룰 때만). '
            '기억(~/.claude/projects/<폴더>/memory)은 세션을 연 폴더의 git 최상위 폴더를 기준으로 정해지고 그 MEMORY.md 색인만 매번 실림 — 기억을 옮기는 제안은 이 규칙으로 실제로 실리는지 확인하세요. '
            'skill·agent·명령은 이름·설명만 매번 실리고 본문은 부를 때 읽힘. HTML 주석은 실리지 않음.\n'
            '- lose에는 바꾸면 잃을 수 있는 것, undo에는 되돌리는 방법을 쉬운 말로 적으세요.\n'
            '- 글자 수는 "실리는 글" 기준으로 적으세요. 단정하지 말고("보장" 같은 말 금지), 이미 같은 일을 하는 훅·설정이 있을 수 있음을 염두에 두세요.\n'
            '- 한국어로, JSON 하나만 답하세요: {"suggestions":[{"type":"…","title":"한 줄","why":"근거 설명","change":"무엇을 어떻게","effect":"기대 효과(줄어드는 글자·파일 수 등)","lose":"잃을 수 있는 것","undo":"되돌리는 법","quotes":[{"file":"전체 경로","text":"원문 그대로"}]}]}\n\n')
    return head + '\n\n'.join(parts), skipped


def claude_places():
    """PATH 밖의 흔한 claude 설치 자리(Finder로 연 앱은 PATH가 /usr/bin:/bin 정도라 따로 본다). AD_CLAUDE_PLACES(콜론 목록)를 주면 그것만(시험용)"""
    if os.environ.get('AD_CLAUDE_PLACES') is not None:
        return [x for x in os.environ['AD_CLAUDE_PLACES'].split(':') if x]
    h = os.path.expanduser('~')
    fixed = [os.path.join(h, *p, 'claude') for p in (('.local', 'bin'), ('.claude', 'local'), ('.npm-global', 'bin'), ('.volta', 'bin'), ('.bun', 'bin'),
                                                       ('Library', 'pnpm'), ('.local', 'share', 'pnpm'))] + ['/opt/homebrew/bin/claude', '/usr/local/bin/claude']
    ver = lambda p: [int(x) if x.isdigit() else 0 for x in re.split(r'[.v]', p.split(os.sep)[-3])]
    nvm = sorted(glob.glob(os.path.join(glob.escape(h), '.nvm', 'versions', 'node', '*', 'bin', 'claude')), key=ver, reverse=True)   # 새 node 버전 먼저
    return fixed + nvm


def find_claude():
    """claude 명령 위치. AD_CLAUDE를 주면 그것만 본다(없으면 None)"""
    e = os.environ.get('AD_CLAUDE')
    if e:
        return e if os.path.isfile(e) and os.access(e, os.X_OK) else None
    w = shutil.which('claude')
    if w:
        return w
    for c in claude_places():
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


NO_CLAUDE = 'claude 명령을 찾지 못했습니다(찾아본 곳: PATH, ~/.local/bin, ~/.claude/local, ~/.npm-global/bin, nvm·volta·bun·pnpm 자리, /opt/homebrew/bin, /usr/local/bin). 터미널에서 which claude로 위치를 확인해 앱의 설정 → 고급 설정 → claude 위치 → "고르기…"에서 고르세요'


def no_claude_msg():
    """claude를 못 찾은 까닭: 고른 파일(AD_CLAUDE)이 없으면 그것만, 아니면 찾아본 곳"""
    e = os.environ.get('AD_CLAUDE')
    if e and os.path.isfile(e):
        return '고른 claude 파일을 실행할 수 없습니다(실행 권한 없음): %s — 앱의 설정 → 고급 설정 → claude 위치 → "고르기…"에서 claude 명령 파일을 다시 고르세요' % e
    return ('고른 claude 파일이 없습니다: %s — 앱의 설정 → 고급 설정 → claude 위치 → "고르기…"에서 다시 고르거나 "자동으로 찾기"를 누르세요' % e) if e else NO_CLAUDE
LAST_CLAUDE_ERR = {'msg': None}   # 실측 실행의 마지막 실패 까닭(결과에 남긴다)


class PlanChanged(Exception):
    """계획을 본 뒤 보낼 내용이 바뀜(동의한 것과 다르면 보내지 않는다)"""


def digest(text):
    return hashlib.sha256(text.encode('utf8')).hexdigest()[:16]


def review_runner(prompt):
    """claude -p 한 번. 실패하면 까닭을 담은 RuntimeError"""
    exe = find_claude()
    if not exe:
        raise RuntimeError(no_claude_msg())
    cwd = tempfile.mkdtemp(prefix='ad-review-')
    # MCP는 잇지 않는다: 글만 보내고 받는 데 쓸 일이 없고, 이으면 MCP가 켜는 앱의 창이 열린다
    cmd = [exe, '-p', '--output-format', 'json', '--no-session-persistence', '--strict-mcp-config', '--settings', json.dumps({'disableAllHooks': True})]
    try:
        p = subprocess.run(cmd, input=prompt, cwd=cwd, capture_output=True, text=True, timeout=900, env=safe_env())
        if p.returncode != 0:
            tail = [l for l in ((p.stderr or '') + '\n' + (p.stdout or '')).strip().splitlines() if l.strip()]
            raise RuntimeError('claude -p가 실패했습니다(종료 코드 %d)%s' % (p.returncode, (': ' + tail[-1][:200]) if tail else ''))
        try:
            return str(json.loads(p.stdout).get('result') or '')
        except (ValueError, AttributeError):
            return p.stdout
    except subprocess.TimeoutExpired:
        raise RuntimeError('claude -p가 15분 안에 끝나지 않았습니다')
    except OSError as ex:
        raise RuntimeError('claude를 실행하지 못했습니다: %s' % ex)
    finally:
        shutil.rmtree(cwd, ignore_errors=True)


def content_review(R, runner=review_runner, expect=None, exclude=()):
    """Claude 내용 분석. 근거 인용이 그 파일에 실제로 있는 제안만 남긴다(없는 인용은 버림).
    expect: 계획 때 보인 보낼 글의 지문 — 다르면 보내지 않고 PlanChanged"""
    prompt, skipped = review_prompt(R, exclude)
    if expect is not None and digest(prompt) != expect:
        raise PlanChanged('계획을 본 뒤 보낼 내용이 바뀌어 보내지 않았습니다(지금 약 %s자). 계획을 다시 보세요' % format(len(prompt), ','))
    try:
        out = runner(prompt) or ''
    except RuntimeError as ex:
        return dict(suggestions=[], error=str(ex), skipped=skipped)
    a, b = out.find('{'), out.rfind('}')
    try:
        data = json.loads(out[a:b + 1]) if a >= 0 and b > a else None
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get('suggestions'), list):
        return dict(suggestions=[], error='Claude 답을 읽지 못함', skipped=skipped)
    paths = {d['path'] for d in R['docs']}
    texts, keep, dropped, dq = {}, [], 0, 0
    for sg in data['suggestions']:
        if not isinstance(sg, dict):
            dropped += 1
            continue
        good = []
        for q in sg.get('quotes') if isinstance(sg.get('quotes'), list) else []:
            f, t = (q.get('file'), q.get('text')) if isinstance(q, dict) else (None, None)
            if isinstance(f, str) and f in paths and isinstance(t, str) and len(_norm_unit(t)) >= 8:
                if f not in texts:
                    texts[f] = _norm_unit(open(f, encoding='utf8', errors='replace').read())
                if _norm_unit(t) in texts[f]:
                    good.append(dict(file=f, text=t))
                    continue
            dq += 1
        if not good:
            dropped += 1
            continue
        keep.append(dict(type=sg.get('type') if sg.get('type') in REVIEW_TYPES else 'other', title=str(sg.get('title') or ''), why=str(sg.get('why') or ''),
                         change=str(sg.get('change') or ''), effect=str(sg.get('effect') or ''), lose=str(sg.get('lose') or ''), undo=str(sg.get('undo') or ''), quotes=good))
    return dict(suggestions=keep, dropped=dropped, dropped_quotes=dq, skipped=skipped)


def git_info(path, cache):
    """그 파일의 커밋 기록: 저장소가 아니면 None, 커밋 안 됐으면 tracked False, 있으면 처음·마지막 날짜·횟수·Claude 공동 작성 표시 수"""
    if path in cache:
        return cache[path]
    r = None
    try:
        p = subprocess.run(['git', '-C', os.path.dirname(path), 'log', '--follow', '--date=short', '--format=%ad%x1f%B%x1e', '--', os.path.basename(path)],
                           capture_output=True, text=True, timeout=5, env=dict(os.environ, GIT_OPTIONAL_LOCKS='0'))
        if p.returncode == 0:
            ents = [x.strip() for x in p.stdout.split('\x1e') if x.strip()]
            if not ents:
                r = dict(tracked=False)
            else:
                days = [x.split('\x1f', 1)[0] for x in ents]
                r = dict(tracked=True, first=min(days), last=max(days), commits=len(ents),
                         claude=sum(1 for x in ents if re.search(r'co-authored-by:[^\n]*claude', x, re.I)))
    except (OSError, subprocess.SubprocessError):
        r = None
    cache[path] = r
    return r


def _file_info(p, trace, gcache, use_git, bash=()):
    try:
        st = os.stat(p)
        size, mday = st.st_size, datetime.fromtimestamp(st.st_mtime, timezone.utc).date().isoformat()
    except OSError:
        size, mday = None, None
    t = trace.get(os.path.normpath(p))
    ai = {k: v for k, v in t.items() if k != 'texts'} if t else None
    return dict(size=size, modified=mday, ai=ai, shell=shell_trace(p, bash), git=git_info(p, gcache) if use_git else None)


def _hook_shell(h, raw, bash):
    """훅을 셸 명령으로 넣은 흔적: 한 명령에 그 설정 파일 경로와 훅 명령 글이 함께 있음(성공한 것만)"""
    if h.get('plugin') or not raw:
        return None
    forms = _path_forms(h['file'])
    hits = [(d, pr) for c, d, pr in bash if raw in c.replace('\\"', '"') and _writes_to(c, forms)]
    if not hits:
        return None
    first = min(hits, key=lambda x: x[0] or '9')
    return dict(count=len(hits), first=first[0], prompt=first[1])


def hook_run_of(hooks, runs):
    """등록된 훅마다 기록의 실행 수: (때, 명령) 또는 (때, 상태 글)로 맞춘다. 프로젝트 설정의 훅은 그 폴더에서 돈 실행만.
    같은 명령이 여러 곳에 등록되면 기록으로는 어느 것인지 몰라 겹친 수를 적는다. 어느 훅에도 맞지 않은 실행(지금 설정에 없는 옛 명령 등)은 때별로 따로 돌려준다"""
    by = defaultdict(list)
    for r in runs or []:
        by[(r['event'], r['command'])].append(r)
    same = Counter((h['event'], h.get('raw') or h['text']) for h in hooks)
    out, used = [], set()
    for h in hooks:
        raw = h.get('raw') or h['text']
        keys = [(h['event'], raw)] + ([(h['event'], h['status'])] if h.get('status') and h['status'] != raw else [])
        proj = (h.get('project') or '').rstrip('/')
        x = dict(runs=0, ms=0, out_chars=0, blocked=0)
        days = Counter()
        for k in keys:
            for r in by.get(k, []):
                cw = str(r.get('cwd') or '')
                if proj and not (cw == proj or cw.startswith(proj + '/')):
                    continue
                used.add(id(r))
                for f in x:
                    x[f] += r.get(f, 0)
                days.update(r.get('days') or {})
        x['days'] = dict(sorted(days.items()))
        x['shared'] = same[(h['event'], raw)]
        out.append(x)
    unmatched = Counter()
    for r in runs or []:
        if id(r) not in used and r.get('runs'):
            unmatched['callback' if r['command'] == 'callback' else r['event']] += r['runs']   # callback = Claude 앱 내부 훅(명령이 없음)
    return out, dict(sorted(unmatched.items()))


def inventory(config, cwd_sessions, plugins, servers, hooks, trace=None, other_cwds=(), bash=(), runs=()):
    """디스크에 있는 것: 계정·사람 세션을 연 폴더·플러그인별 문서 종류와 개수. 실렸는지는 기록(scan의 start_docs·start_size)으로 따로 본다"""
    acc = _claude_dir_kinds(config)
    if os.path.isfile(os.path.join(config, 'CLAUDE.md')):
        acc['지시 문서'] = [os.path.join(config, 'CLAUDE.md')] + acc.get('지시 문서', [])
    mem_idx = _files(os.path.join(config, 'projects'), '*/memory/MEMORY.md')
    mem_all = _files(os.path.join(config, 'projects'), '*/memory/*.md')
    user_sf = {os.path.join(config, 'settings.json'), os.path.join(config, 'settings.local.json')}
    account = dict(root=config, kinds=acc, hooks=sum(1 for h in hooks if h.get('file') in user_sf),
                   memory_index=len(mem_idx), memory_files=len(mem_all) - len(mem_idx))
    projects, seen = [], defaultdict(set)
    rows = sorted(cwd_sessions.items(), key=lambda x: (-x[1], x[0])) + [(c, 0) for c in sorted(set(other_cwds) - set(cwd_sessions))]
    for cwd, n in rows:
        chain = instr_chain(cwd, config)
        kinds = defaultdict(list)
        cds = _claude_dirs_up(cwd, config)
        for cd in cds:
            for k, v in _claude_dir_kinds(cd).items():
                kinds[k] += v
        ps = {os.path.join(cd, nm) for cd in cds for nm in ('settings.json', 'settings.local.json')}
        nh = sum(1 for h in hooks if h.get('file') in ps)
        mf = os.path.join(cwd, '.mcp.json')
        ms = (load_json(mf) or {}).get('mcpServers') if os.path.isfile(mf) else None
        nm = len(ms) if isinstance(ms, dict) else 0                                      # 남이 만든 이상한 꼴은 0
        projects.append(dict(cwd=cwd, sessions=n, chain=chain, kinds=dict(kinds), hooks=nh, mcp=nm, program_only=cwd not in cwd_sessions))
        if cwd not in cwd_sessions:
            continue                     # 프로그램 세션만 연 폴더: 따로 보이되 사람 세션 합계에는 넣지 않음
        seen['지시 문서'].update(chain + kinds.get('지시 문서', []))
        for k, v in kinds.items():
            if k != '지시 문서':
                seen[k].update(v)
        seen['hook'].update(id(h) for h in hooks if h.get('file') in ps)
    plist = []
    for name, P in sorted(plugins.items()):
        best, mcp, nh, mnames = {}, 0, 0, set()
        for path in sorted(set(P['paths'])):
            k, m, h = _plugin_kinds(path)
            mnames.update(PLUGIN_MCP.get(path, []))
            for x, c in k.items():
                best[x] = max(best.get(x, 0), c)       # 같은 플러그인이 두 곳에 받아져 있으면 큰 쪽(더하지 않음)
            mcp, nh = max(mcp, m), max(nh, h)
        desc = next((str((load_json(os.path.join(pth, '.claude-plugin', 'plugin.json')) or {}).get('description') or '') for pth in sorted(set(P['paths']))
                     if (load_json(os.path.join(pth, '.claude-plugin', 'plugin.json')) or {}).get('description')), '')   # 플러그인이 스스로 적은 설명
        plist.append(dict(name=name, on=live(P), only=P.get('only') or [], ids=P['ids'], paths=sorted(set(P['paths'])), kinds=best, mcp=mcp, hooks=nh, mcp_names=sorted(mnames), description=desc[:200]))
    totals = Counter()
    for k, v in acc.items():
        totals[k] += len(v)
    for k, v in seen.items():
        if k != 'hook':
            totals[k] += len(v)
    for p in plist:
        if p['on']:
            for k, c in p['kinds'].items():
                totals[k] += c
    totals['hook'] = account['hooks'] + len(seen['hook']) + sum(p['hooks'] for p in plist if p['on'])
    mcp = Counter('claude_ai' if k.startswith('claude_ai_') else sc for k, (_, sc) in servers.items())   # claude.ai 연결은 사용자 설정과 따로
    mcp = dict(user=mcp.get('user', 0), project=mcp.get('project', 0), plugin=sum(p['mcp'] for p in plist if p['on']), claude_ai=mcp.get('claude_ai', 0))
    trace = trace or {}
    gcache, files = {}, {}
    mine = list(account['kinds'].items()) + [(k, v) for pr in projects for k, v in pr['kinds'].items()] + [('지시 문서', pr['chain']) for pr in projects]
    for k, v in mine:
        for p in v:
            if p not in files:
                files[p] = dict(_file_info(p, trace, gcache, True, bash), kind=k)
    for p in _files(os.path.join(config, 'projects'), '*/memory/*.md'):
        files[p] = dict(_file_info(p, trace, gcache, True, bash), kind='기억')
    hook_list = []
    hrs, hook_unmatched = hook_run_of(hooks, runs)
    for h, hr in zip(hooks, hrs):
        cmd = h['text']
        raw = h.get('raw') or cmd
        ai = None
        if not h.get('plugin'):
            for day, txt, pr in (trace.get(os.path.normpath(h['file'])) or {}).get('texts', []):
                if raw and raw in txt.replace('\\"', '"') and (ai is None or (day or '') < (ai['first'] or '')):
                    ai = dict(first=day, prompt=pr)
        hook_list.append(dict(owner=h['owner'], file=h['file'], event=h['event'], matcher=h.get('matcher'), cond=h.get('cond'), status=h.get('status'),
                              command=raw, plugin=h.get('plugin'), ai=ai, runs=hr,
                              shell=_hook_shell(h, raw, bash),
                              scripts=[dict(path=sp, ai=_file_info(sp, trace, gcache, False)['ai'], shell=shell_trace(sp, bash)) for sp in h.get('scripts') or [] if not sp.startswith(('/bin/', '/sbin/', '/usr/', '/System/'))]))
    for pl in plist:
        names = defaultdict(set)
        for path in pl['paths']:
            for kind, rel in _plugin_files(path):
                names[kind].add(rel)
        pl['files'] = {k: sorted(v) for k, v in names.items()}
    mcp_list = [dict(name=orig, key=k, scope=sc, plugin=None, on=True) for k, (orig, sc) in sorted(servers.items())]
    mcp_list += [dict(name=n, key='plugin:' + norm_server(pl['name']), scope='plugin', plugin=pl['name'], on=pl['on']) for pl in plist for n in pl['mcp_names']]
    for pj in sorted(glob.glob(os.path.join(glob.escape(config), 'plugins', 'synced', '*', '*', '.claude-plugin', 'plugin.json'))):   # claude.ai에서 받은 플러그인
        root = os.path.dirname(os.path.dirname(pj))
        nm = str((load_json(pj) or {}).get('name') or os.path.basename(root))
        _plugin_kinds(root)
        mcp_list += [dict(name=n, key='plugin:' + norm_server(nm), scope='plugin', plugin=nm, on=True, synced=True) for n in PLUGIN_MCP.get(root, [])]
    return dict(account=account, projects=projects, plugins=plist, totals=dict(totals), mcp=mcp, mcp_list=mcp_list, hook_unmatched=hook_unmatched, load_note=LOAD_NOTE, files=files, hook_list=hook_list)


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

    def add(owner, file, defn, root=None, proj=None, plugin=None):
        for ev, mt, x in _hook_entries(defn):
            parts = [str(x.get('command') or '')] + [str(a) for a in (x.get('args') or []) if isinstance(x.get('args'), list)]
            text = _expand(' '.join(parts), root, proj)
            toks = re.findall(r'"([^"]+)"|\'([^\']+)\'|([^\s\'"`;|&<>()]+)', text)
            paths = [a or b or c for a, b, c in toks]
            paths += [w for t in paths if ' ' in t for w in t.split()]    # sh -c "python3 /경로/x.py" 처럼 따옴표 안의 경로
            if proj:
                paths += [os.path.join(proj, p) for p in paths if p and not os.path.isabs(p)]
            scripts = sorted({t for t in paths if '/' in t and os.path.isfile(t)})
            hooks.append(dict(owner=owner, file=file, event=ev, matcher=mt, cond=x.get('if'), status=str(x.get('statusMessage') or ''), raw=' '.join(parts),
                              text=text, scripts=scripts, root=root, project=proj, plugin=plugin))

    for name, P in sorted(plugins.items()):
        if not P['enabled']:
            continue
        for root, inl in P.get('inline_hooks', []):
            add('plugin:' + name, os.path.join(root, '.claude-plugin', 'plugin.json'), {'hooks': inl}, root, plugin=name)
        for hf in P['hook_files']:
            d = load_json(hf)
            if d is None:
                unread.append(hf)
                continue
            root = os.path.dirname(os.path.dirname(hf)) if os.path.basename(os.path.dirname(hf)) == 'hooks' else os.path.dirname(hf)
            for p in P['paths']:
                if hf.startswith(p):
                    root = p
            add('plugin:' + name, hf, d, root, plugin=name)
    for sf in settings_files:
        if not os.path.exists(sf):
            continue
        d = load_json(sf)
        if d is None:
            unread.append(sf)
            continue
        add('설정:' + sf, sf, d, None, project_of(sf))
    return hooks, unread


def applies(h, cwd, plugins):
    """그 hook이 그 폴더의 세션에 걸리는가: 프로젝트 설정 hook은 그 프로젝트 안에서만, 플러그인 hook은 그 폴더에서 켜져 있을 때만"""
    c = (cwd or '').rstrip('/') + '/'
    if h.get('project') and not c.startswith(h['project'].rstrip('/') + '/'):
        return False
    if h.get('plugin'):
        P = plugins.get(h['plugin']) or {}
        on = P.get('user_on', P.get('enabled', False))
        for pd, v in sorted((P.get('proj_on') or {}).items(), key=lambda x: len(x[0])):
            if c.startswith(pd.rstrip('/') + '/'):
                on = v
        return on
    return True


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
        pat = m.group(2) if m else ''
        pat = pat[:-2] + '*' if pat.endswith(':*') else pat          # 권한 규칙 꼴 "git push:*" = 그 접두로 시작
        if m and (m.group(1) != tool or (command and not any(fnmatch.fnmatchcase(p, pat) for p in parts))):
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


# ---------------- 절감 효과 실측 ----------------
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
    exe = find_claude()
    if not exe:
        LAST_CLAUDE_ERR['msg'] = no_claude_msg()
        return ''
    cwd = tempfile.mkdtemp(prefix='ad-measure-')
    st = dict(settings or {}, disableAllHooks=True)   # 측정 실행에서 사람의 hook(알림·비용 기록·자동 요약 등)이 돌지 않게
    cmd = [exe, '-p', 'ok라고만 답해', '--output-format', 'stream-json', '--verbose', '--no-session-persistence', '--settings', json.dumps(st)]
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=300, env=safe_env(), stdin=subprocess.DEVNULL)   # 입력을 닫는다(물려받은 입력을 기다리며 멈추지 않게)
        if p.returncode != 0:
            tail = [l for l in ((p.stderr or '') + '\n' + (p.stdout or '')).strip().splitlines() if l.strip()]
            LAST_CLAUDE_ERR['msg'] = 'claude -p 실패(종료 코드 %d)%s' % (p.returncode, (': ' + tail[-1][:200]) if tail else '')
            return ''
        return p.stdout
    except subprocess.TimeoutExpired:
        LAST_CLAUDE_ERR['msg'] = 'claude -p가 5분 안에 끝나지 않음'
        return ''
    except OSError as ex:
        LAST_CLAUDE_ERR['msg'] = 'claude를 실행하지 못함: %s' % ex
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
        pct = '%d%%' % round(tolerance * 100)
        r['why'] = None if r['saved'] is not None else ('측정 실행 실패(로그인·claude 명령 확인)' if not (base1 and base2) or (v and not all(v))
                                                       else '끄는 설정을 만들 수 없음' if not v
                                                       else '기준 실행 두 번이 %s 넘게 다름' % pct if not ok
                                                       else '끈 실행 두 번이 %s 넘게 다름' % pct if (max(v) - min(v)) > tolerance * base
                                                       else '흔들림보다 작은 차이')
    return dict(base=base, base_runs=[base1, base2], stable=ok, rows=rows)


# ---------------- 처방 ----------------
def text_found_in(text, plugins, hooks, cache):
    """막을 때 나온 글(또는 hook 이름)이 들어 있는 파일: 켜 둔 플러그인 파일과 설정 파일·그 hook 스크립트. 누구 것이라 단정하지 않고 위치만"""
    t = (text or '').strip()
    if len(t) < 6 or t.lower() in GENERIC:
        return []
    def look(t):
        out = set()
        for name, P in plugins.items():
            if live(P):
                for p in _plugin_scripts(P['paths'], cache):
                    if t in _read(p, cache):
                        out.add(p)
        for h in hooks:
            if h.get('plugin') in plugins and not live(plugins[h['plugin']]):
                continue
            if t in h['text'] or t == h['status']:
                out.add(h['file'])
            for sc in h['scripts']:
                if t in _read(sc, cache):
                    out.add(sc)
        return sorted(out)
    return look(t)


def off_plugins_with(text, title, plugins, cache):
    """지금은 꺼 둔 플러그인 가운데 그 막힘 글이 든 것의 이름. 끄기 전 기록의 막힘을 "지금 상태"에서 빼는 데 쓴다(실사용 후기 2회차)"""
    out = []
    for name, P in sorted(plugins.items()):
        one = {name: dict(P, enabled=True, only=[])}
        if not live(P) and (text_found_in(text, one, [], cache) or text_found_prefix(title, one, [], cache)[1]):
            out.append(name)
    return out


def text_found_prefix(text, plugins, hooks, cache):
    """글 전체가 없을 때(코드가 조각을 이어 붙여 만든 글): 앞 두세 낱말(12자 이상)이 든 파일"""
    words = (text or '').split()
    for k in (3, 2):
        p = ' '.join(words[:k])
        if len(p) >= 12 and p != text:
            r = text_found_in(p, plugins, hooks, cache)
            if r:
                return p, r
    return None, []


CAUTION = '기록으로 알 수 없는 것: 다른 플러그인이 이것에 기대는지, 관리자·팀 설정이 켰는지, 다른 기기·웹에서 쓰는지'
HOOK_LIMITS = '등록 목록에 없을 수 있는 곳: skill·agent 앞머리의 hook, 원격·MDM 관리 설정, --settings로 넘긴 hook, SDK 코드 안의 hook'
KNOWN_LIMITS = [
    'skill·agent 앞머리(frontmatter)에 적은 hook, 원격·MDM 관리 설정, SDK 코드 안의 hook은 읽지 않습니다.',
    '플러그인 사이의 의존(다른 플러그인이 기대는지)은 알 수 없습니다.',
    '웹·데스크톱 앱·다른 기기에서 쓴 것은 이 PC의 기록에 없습니다.',
    'Windows는 확인하지 않았습니다.',
    '이 PC에서 본 적 없는 기록 꼴은 세지 못할 수 있습니다(읽은 파일·건너뛴 줄 수를 함께 봅니다).',
    '셸 명령으로 쓴 흔적은 쓰기 대상 경로가 명령에 보일 때만 잡습니다(cd 뒤 상대 경로, 다른 프로그램에 경로를 넘겨 쓴 것은 놓침).',
    '누가 쳤는지 적히지 않은 옛 꼴 기록은 같은 첫 글로 3번 이상 시작한 세션을 프로그램 세션으로 봅니다("계속" 같은 흔한 첫 글이면 잘못 볼 수 있음).',
    '같은 파일 안에 같은 줄이 두 번 적힌 기록, 백슬래시·따옴표가 든 훅 스크립트 경로, 플러그인 폴더 밖을 가리키는 plugin.json 경로는 다르게 셀 수 있습니다.',
    '훅 이름은 명령 속 스크립트 이름에서 뽑고, 몇몇 도구(Orca·aif·ecc)의 이름 붙이기는 이 도구를 만든 PC에 맞춘 것입니다(판정에는 쓰지 않음).',
    '직접 세어 보기의 사람 세션 수·부른 기록 명령은 엔진이 고른 세션·호출이 기록에 있는지 확인할 뿐, 사람/프로그램 분류는 확인하지 않습니다.',
]
EVENT_NOTE = {'Stop': 'Claude가 답을 끝내려 할 때 hook이 다시 하게 했습니다.', 'SubagentStop': '하위 에이전트가 끝내려 할 때 hook이 다시 하게 했습니다.',
              'UserPromptSubmit': '사람이 보낸 글을 hook이 막았습니다.'}


def _in_dir(p, root):
    return bool(root) and (p == root or p.startswith(root.rstrip('/') + '/'))


def prescriptions(S, plugins, servers, hooks, unread, hist, ab=None, cache=None, app_usage=None, synced=()):
    """단정하지 않는다(사람 결정 2026-12-22). 항목마다 사실과 근거, 주의할 점만. 판단은 사용자가 한다"""
    cache = {} if cache is None else cache
    app_usage = app_usage or {}
    cov = S['coverage']
    span = None if cov.get('window_covered') else '대화 기록은 %s부터만 있어 요청한 %d일을 다 덮지 못함' % (local_day(cov.get('earliest_log')), S['days'])
    rx = []
    groups = defaultdict(list)
    for b in S['blocks']:
        groups[(b[6], b[4], b[5])].append(b)
    for (ev, title, cmd), bs in sorted(groups.items(), key=lambda x: (-len(x[1]), x[0])):
        cands = set()
        for b in bs:
            cands |= {h['owner'] for h in hooks if applies(h, b[8], plugins) and _matches(h, ev, b[2], b[7])}
        found = text_found_in(cmd or title, plugins, hooks, cache)
        pre, pfound = (None, []) if found else text_found_prefix(title, plugins, hooks, cache)
        rx.append(dict(kind='block', title=title or '(이유 없이 막음)', key=[ev, title, cmd], event=ev, command=cmd or None, count=len(bs), conf='실측',
                       by_tool=sorted(Counter(b[2] for b in bs).items(), key=lambda x: (-x[1], x[0])),
                       by_project=sorted(Counter(b[1] for b in bs).items(), key=lambda x: (-x[1], x[0])),
                       recent=[list(b[:4]) for b in bs[-3:]],
                       found_in=found, found_prefix=pre, found_prefix_in=pfound,
                       off_in=[] if (found or pfound) else off_plugins_with(cmd or title, title, plugins, cache),   # 켜 둔 곳에 없을 때만
                       found_note=None if (found or pfound) else '이 글이 든 파일을 찾지 못함(코드가 조각을 이어 만든 글이거나, 읽지 못한 곳에 있을 수 있음)',
                       registered=sorted(cands), registered_note=None if cands else '이 때·도구에 걸리게 등록된 hook을 찾지 못함',
                       unread_settings=unread, limits=HOOK_LIMITS,
                       note='막는 hook은 실수를 지키는 장치일 수 있습니다. "들어 있는 파일"은 그 글이 있는 곳일 뿐, 막은 곳이라고 단정하지 않습니다.'))
    ag = defaultdict(list)
    for b in S['answer_blocks']:
        ag[(b[2], b[3])].append(b)
    for (ev, name), bs in sorted(ag.items(), key=lambda x: (-len(x[1]), x[0])):
        regs = sorted({h['owner'] for h in hooks if h['event'] == ev})
        found = text_found_in(name, plugins, hooks, cache)
        rx.append(dict(kind='answer_block', title=(name if len(name) <= 60 else '(%s hook)' % ev), command=name or None, event=ev, count=len(bs), conf='실측',
                       sample=bs[-1][4], found_in=found, registered=regs, limits=HOOK_LIMITS,
                       found_note=None if found else '이 이름이 든 파일을 찾지 못함',
                       note=EVENT_NOTE.get(ev, '%s 때 hook이 Claude를 다시 하게 했습니다.' % ev)))
    saved = {r['source']: r for r in (ab or {}).get('rows', [])}
    blk_files = [(f, r['count']) for r in rx if r['kind'] == 'block' for f in r['found_in']]
    names = {s[7:] for s in S['loaded'] if s.startswith('plugin:')} & {s[4:] for s in S['loaded'] if s.startswith('mcp:')}
    outside = []
    for s, n in S['loaded'].items():
        if S['uses'].get(s, 0) or S['invoked'].get(s, 0):
            continue
        P = plugins.get(s[7:]) if s.startswith('plugin:') else None
        if s.startswith('plugin:') and not (P and live(P)) and not (not P and s[7:] in synced):
            continue                                  # 꺼 둔 플러그인은 빼되, 설치 기록 밖의 claude.ai 플러그인은 본다
        if s.startswith('mcp:') and s[4:] not in servers and not s[4:].startswith('claude_ai_'):
            outside.append(dict(source=s, sessions_loaded=n))   # 설정 파일에 없는 도구(Claude 앱·다른 플러그인이 넣음) — 끄는 곳을 몰라 셈에서 빼고 따로 보인다
            continue
        facts, notes = [], []
        if S['last_used'].get(s):
            facts.append('대화 기록상 마지막 사용 %s' % S['last_used'][s][:10])
        cmd_t, men_t = hist_trace(s, hist)
        if cmd_t:
            facts.append('입력 기록에 이 이름의 /명령을 친 흔적(마지막 %s)' % cmd_t)
        if men_t:
            facts.append('입력 기록에 이름이 나옴(마지막 %s, 쓴 것인지는 모름)' % men_t)
        for label, c, day in app_usage.get(s, []):
            facts.append('앱이 남긴 %s: %s번, 마지막 %s(기간과 무관한 누적 값, 지금도 바뀜)' % (label, c, day or '?'))
        if P:
            hits = sum(c for f, c in blk_files if any(_in_dir(f, p) for p in P['paths']))
            if hits:
                facts.append('이 플러그인 파일에 이 기간 막힘 글이 있음(막힘 %d번)' % hits)
            notes += ['%s 있음(부르지 않아도 돎, 끄면 함께 꺼짐)' % f for f in P['features']]
            if len(P['ids']) > 1:
                notes.append('같은 이름 플러그인이 %d개(%s)' % (len(P['ids']), ', '.join(P['ids'])))
            if any(sc != 'user' for sc in P['scopes']) or not P.get('user_on', True):
                notes.append('프로젝트 범위로 켜짐')
            if P.get('enabled_by'):
                notes.append('켠 설정: %s' % ', '.join(sorted(set(P['enabled_by']))))
            if s[7:] in synced:
                notes.append('claude.ai에서 받은 같은 이름 플러그인도 있음(하나를 꺼도 같은 기능이 남을 수 있음)')
        if s.startswith('plugin:') and not P and s[7:] in synced:
            notes.append('claude.ai에서 받은 플러그인(설치 기록 밖) — 끄는 곳은 claude.ai 설정')
        if s.split(':', 1)[1] in names:
            notes.append('같은 이름의 플러그인과 MCP 서버가 함께 있음(명령이 어느 쪽 것인지 섞일 수 있음)')
        if S['injected'].get(s):
            notes.append('세션 시작 글을 %d번 넣음' % S['injected'][s])
        notes += S['maybe'].get(s, [])
        if s.startswith('mcp:claude_ai_'):
            notes.append('claude.ai 계정 연결: 웹·데스크톱에서 쓴 것은 이 PC 기록에 없음. 끄면 계정 전체에 적용될 수 있음')
        elif s.startswith('mcp:') and servers.get(s[4:], ('', 'user'))[1] != 'user':
            notes.append('프로젝트에만 넣은 서버')
        if span:
            notes.append(span)
        m = saved.get(s) or {}
        rx.append(dict(kind='idle', source=s, title=s, sessions_loaded=n, sessions=S['sessions'], uses=0, conf_uses='실측',
                       facts=facts, notes=notes + [CAUTION], saved=m.get('saved'),
                       conf_saved='실측' if m.get('saved') is not None else '재지 않음' if not ab else '알 수 없음', measure_note=m.get('why')))
    if outside:
        rx.append(dict(kind='outside_tools', items=sorted(outside, key=lambda x: x['source'])))
    return rx


def hist_trace(s, hist):
    """입력 기록의 흔적: (이 이름의 /명령을 친 마지막 날짜, 이름이 나온 마지막 날짜). 설치·관리 명령은 빼고"""
    name = s.split(':', 1)[1]
    pats = ['/%s:' % name.lower(), '/mcp__%s__' % name.lower()]
    word = name.replace('claude_ai_', '').replace('_', ' ').lower()
    last_cmd = last_men = None
    for t, txt in hist:
        low = txt.lower()
        if re.match(r'\s*/(plugin|mcp|reload-plugins|config)\b', low):
            continue                       # 설치·관리 명령은 쓴 흔적이 아니다
        if t is None:
            continue
        if any(p in low for p in pats) or re.match(r'\s*/%s(\s|$)' % re.escape(name.lower()), low):
            last_cmd = max(filter(None, [last_cmd, t]))
        elif len(word) >= 3 and re.search(r'(?<![\w-])%s(?![\w-])' % re.escape(word), low):
            last_men = max(filter(None, [last_men, t]))
    return (last_cmd.date().isoformat() if last_cmd else None, last_men.date().isoformat() if last_men else None)


def settings_files_for(config, cwds):
    """읽을 설정 파일: 사용자(설정·로컬), 기록에 나온 프로젝트들(설정·로컬), 관리자 설정"""
    fs = [os.path.join(config, 'settings.json'), os.path.join(config, 'settings.local.json')]
    for c in cwds:
        fs += [os.path.join(c, '.claude', 'settings.json'), os.path.join(c, '.claude', 'settings.local.json')]
    fs += MANAGED
    out, seen = [], set()
    for f in fs:                       # 홈에서 연 세션: 홈의 .claude/settings.json이 곧 사용자 설정 — 두 번 읽지 않는다
        k = os.path.realpath(f)
        if k not in seen:
            seen.add(k)
            out.append(f)
    return out


MANAGED = ['/Library/Application Support/ClaudeCode/managed-settings.json', '/etc/claude-code/managed-settings.json']


def _day(ms):
    try:
        return datetime.fromtimestamp(num(ms) / 1000, timezone.utc).date().isoformat() if num(ms) else None
    except (OverflowError, OSError, ValueError):
        return None


def app_usage(claude_json, plugins):
    """~/.claude.json에 앱이 남긴 사용 기록: 출처 → [(무슨 기록, 횟수, 마지막 날짜)]. 서로 다른 기록을 섞어 더하지 않는다"""
    d = load_json(claude_json) or {}
    out = defaultdict(list)
    pu = d.get('pluginUsage') if isinstance(d.get('pluginUsage'), dict) else {}
    for pid, v in sorted(pu.items()):
        if isinstance(v, dict):
            out['plugin:' + norm_server(str(pid).split('@', 1)[0])].append(('플러그인 기록(%s)' % pid, num(v.get('usageCount')), _day(v.get('lastUsedAt'))))
    su = d.get('skillUsage') if isinstance(d.get('skillUsage'), dict) else {}
    for sk, v in sorted(su.items()):
        if isinstance(v, dict) and ':' in str(sk):
            out['plugin:' + norm_server(str(sk).split(':', 1)[0])].append(('skill 기록(%s)' % sk, num(v.get('usageCount')), _day(v.get('lastUsedAt'))))
    return dict(out)


def measure_candidates(rx, servers, plugins=None):
    """실측 대상: 부른 기록이 없는 것 중 빈 폴더에서 잴 수 있는 것 — 사용자 범위로 켠 플러그인·사용자 MCP. 프로젝트·관리자 범위는 재지 않음"""
    out = []
    for r in rx:
        if r['kind'] != 'idle':
            continue
        s = r['source']
        if s.startswith('mcp:') and servers.get(s[4:], ('', 'user'))[1] != 'user':
            continue
        if s.startswith('plugin:') and plugins is not None:
            P = plugins.get(s[7:]) or {}
            if not P.get('user_on') or any(f in MANAGED for f in P.get('enabled_by', [])):
                continue
        out.append(s)
    return out


def measure_alt(sources, plugins, servers, runner=claude_runner, rounds=3):
    """번갈아 실측(사람 결정 2026-12-22): 지금 설정과 끈 설정을 번갈아 rounds번씩 재고, 짝마다 줄어든 양의 범위·중앙값을 낸다.
    기준이 흔들려도 범위로 보인다. 실행이 하나라도 실패하면 줄어든 양을 내지 않는다"""
    LAST_CLAUDE_ERR['msg'] = None
    base, rows = [], [dict(source=s, runs=[], st=off_settings(s, plugins, servers)) for s in sources]
    for _ in range(rounds):
        base.append(first_usage(runner({})))
        for r in rows:
            if r['st']:
                r['runs'].append(first_usage(runner(r['st'])))
    for r in rows:
        st = r.pop('st')
        diffs = [b - o for b, o in zip(base, r['runs']) if b and o]
        r['range'] = [min(diffs), max(diffs)] if diffs else None
        if not st:
            r['saved'], r['why'] = None, '끄는 설정을 만들 수 없음'
        elif not all(base) or not all(r['runs']) or len(r['runs']) != rounds:
            r['saved'], r['why'] = None, '측정 실행 실패' + ((': ' + LAST_CLAUDE_ERR['msg']) if LAST_CLAUDE_ERR['msg'] else '(로그인·claude 명령 확인)')
        elif max(diffs) <= 0:
            r['saved'], r['why'] = None, '끈 설정에서 줄지 않음'
        else:
            r['saved'], r['why'] = int(statistics.median(diffs)), None
    out = dict(mode='alt', rounds=rounds, base_runs=base, base=int(statistics.median([b for b in base if b])) if any(base) else None, rows=rows)
    if not all(base) or any(len(r['runs']) != rounds or not all(r['runs']) for r in rows if r.get('range') is not None or r['why']):
        out['error'] = LAST_CLAUDE_ERR['msg'] or '측정 실행 실패(로그인·claude 명령 확인)'
    return out


USED_MIN = 2000   # 쓰는 플러그인은 목록이 이 글자 수보다 작으면 "검토할 것"으로 올리지도, 재지도 않는다


def measure_top(S, plugins):
    """실측 대상(기준 Q3): 사용자 범위로 켠 플러그인 중 세션마다 Claude 목록에 실리는 글자가 가장 큰 것 하나. 관리자·프로젝트 범위는 재지 않음.
    잘 쓰는 작은 플러그인은 끄라고 하지 않으므로 재지도 않는다(큰 것을 끈 뒤 엉뚱한 것을 재지 않게)"""
    best = None
    for k, v in ((S.get('start_size') or {}).get('per_source') or {}).items():
        if not k.startswith('plugin:'):
            continue
        P = plugins.get(k[len('plugin:'):]) or {}
        if not P.get('ids') or not P.get('user_on') or any(f in MANAGED for f in P.get('enabled_by', [])):
            continue
        used = (S.get('uses') or {}).get(k, 0) or (S.get('invoked') or {}).get(k, 0)
        if used and (v.get('chars') or 0) < USED_MIN:
            continue
        if (v.get('chars') or 0) > 0 and (best is None or v['chars'] > best[1]):
            best = (k, v['chars'])
    return [best[0]] if best else []


def find_claude_json(config):
    """설정 폴더에 맞는 .claude.json: 그 폴더 안에 있으면 그것(CLAUDE_CONFIG_DIR·--config), 없으면 그 상위(기본 ~/.claude → ~/.claude.json)"""
    inner = os.path.join(config, '.claude.json')
    return inner if os.path.isfile(inner) else os.path.join(os.path.dirname(os.path.normpath(config)), '.claude.json')


def run(config, days=30, until=None, do_measure=False, runner=claude_runner, claude_json=None, history=None, settings=None, do_review=False, reviewer=review_runner, measure_targets=None, expect=None, exclude=()):
    """config: Claude 설정 폴더(기본 ~/.claude, CLAUDE_CONFIG_DIR). 결과 dict"""
    pdir = os.path.join(config, 'projects')
    if not glob.glob(os.path.join(glob.escape(pdir), '*', '*.jsonl')):
        raise ValueError('읽을 대화 기록이 없습니다: %s (Claude 설정 폴더가 맞는지 확인하세요 — --config 또는 CLAUDE_CONFIG_DIR)' % pdir)
    if days <= 0 or days > 3650:
        raise ValueError('기간(--days)은 1~3650일이어야 합니다: %r' % days)
    set_user_files(config)
    cj = claude_json or find_claude_json(config)
    plugins0 = installed_plugins(os.path.join(config, 'plugins', 'installed_plugins.json'), settings or [os.path.join(config, 'settings.json')])
    S = scan(pdir, days, until, plugins0.keys(), mcp_servers(cj).keys())
    sfiles = settings or settings_files_for(config, S['cwds'])
    plugins = installed_plugins(os.path.join(config, 'plugins', 'installed_plugins.json'), sfiles)
    servers = mcp_servers(cj, [os.path.join(c, '.mcp.json') for c in S['cwds']])
    config_fp = digest(json.dumps(dict(p=sorted(n for n, x in plugins.items() if x.get('enabled')), m=sorted(servers)), sort_keys=True))   # 켠 플러그인·MCP 지문(실측이 지금 설정과 같은 때 것인지)
    for n, orig in S['server_names'].items():   # claude.ai 연결: 설정 파일에 없고 시작 목록에만 원래 이름이 있다
        if n.startswith('claude_ai_') and n not in servers:
            servers[n] = (orig, 'user')
    ever = (load_json(cj) or {}).get('claudeAiMcpEverConnected') if cj else None   # claude.ai 연결 목록(앱이 남김)
    for orig in ever if isinstance(ever, list) else []:
        if isinstance(orig, str) and norm_server(orig) not in servers:
            servers[norm_server(orig)] = (orig, 'user')
    hooks, unread = registered_hooks(plugins, sfiles, S['cwds'])
    hp = history or os.path.join(config, 'history.jsonl')
    hist = read_history(hp)
    cache = {}
    au = app_usage(cj, plugins)
    synced = set()
    for pj in glob.glob(os.path.join(glob.escape(config), 'plugins', 'synced', '*', '*', '.claude-plugin', 'plugin.json')):
        nm = (load_json(pj) or {}).get('name')
        if nm:
            synced.add(norm_server(nm))
    rx = prescriptions(S, plugins, servers, hooks, unread, hist, None, cache, au, synced)
    ab = None
    if do_measure:
        tg = measure_targets(S, plugins) if measure_targets else None
        if expect is not None and digest(json.dumps(tg or [])) != expect:
            raise PlanChanged('계획을 본 뒤 실측 대상이 바뀌어 실행하지 않았습니다(지금 대상: %s). 계획을 다시 보세요' % (', '.join(tg or []) or '없음'))
        ab = measure_alt(tg, plugins, servers, runner) if measure_targets else measure(measure_candidates(rx, servers, plugins), plugins, servers, runner)
        rx = prescriptions(S, plugins, servers, hooks, unread, hist, ab, cache, au, synced)
    for t, n in sorted(S['auto_sessions'].items()):
        if n >= AUTO_REPEAT:
            rx.append(dict(kind='auto', title=t, found_in=text_found_in(t[:30], plugins, hooks, cache), count=n, conf='실측',
                           note='프로그램이 Claude를 따로 실행한 횟수입니다. 이 실행에도 사용량이 듭니다. "들어 있는 파일"은 그 첫 글이 있는 곳일 뿐입니다.'))
    order = {'block': 0, 'answer_block': 1, 'idle': 2, 'auto': 3, 'outside_tools': 4}
    rx.sort(key=lambda r: (order[r['kind']], -(r.get('count') or 0), -(r.get('saved') or 0), -(r.get('sessions_loaded') or 0), r.get('source') or r.get('title') or ''))
    cov = S['coverage']
    head = []
    if not cov.get('listings'):
        head.append('이 기록에는 세션 시작 목록이 남아 있지 않아, 무엇이 실렸는지(부른 기록 없는 플러그인·연결)를 알 수 없습니다.')
    if not cov.get('window_covered'):
        head.append('대화 기록은 %s부터만 있습니다. 요청한 %d일보다 짧습니다.' % (local_day(cov.get('earliest_log')), days))
    if S['all_program']:
        head.append('모든 세션이 프로그램(SDK 등)이 띄운 것이라 사람 세션 기준 숫자를 낼 수 없습니다. SDK 코드 안의 hook·설정은 이 기록으로 알 수 없습니다.')
    if not hist:
        head.append('입력 기록(%s)이 없어 오래전 사용 흔적은 보지 못했습니다.' % hp)
    if cov.get('files_failed') or cov.get('lines_skipped'):
        head.append('읽지 못한 기록 파일 %d개, 건너뛴 줄 %d개가 있습니다.' % (cov.get('files_failed', 0), cov.get('lines_skipped', 0)))
    if unread:
        head.append('읽지 못한 설정 파일: %s' % ', '.join(unread))
    ftrace, bash = file_trace(pdir)
    structure = inventory(config, S['cwd_sessions'], plugins, servers, hooks, ftrace, S['cwds'], bash, S['hook_runs'])
    if any(f in unread for f in USER_FILES):          # 사용자 설정을 읽지 못함: 기록에 실린 플러그인을 "꺼짐"이라 단정하지 않는다
        seen_src = set(S['loaded']) | set((S['start_size'].get('per_source') or {}).keys())
        for pl in structure['plugins']:
            if not pl['on'] and 'plugin:' + norm_server(pl['name']) in seen_src:
                pl['on'], pl['on_note'] = None, '설정 파일을 읽지 못해 켜짐을 알 수 없음(기록에는 실림)'
    prj = sorted(((q['cwd'].rstrip('/'), q['program_only']) for q in structure['projects']), key=lambda x: -len(x[0]))

    def _prog_only(p):           # 가장 깊이 맞는 프로젝트 폴더가 프로그램만 연 곳이면 뺌(A6). 계정·기억 문서는 그대로
        if p.startswith(os.path.normpath(config) + os.sep):
            return False
        return next((po for c, po in prj if p.startswith(c + os.sep)), False)
    content = doc_facts({p: x for p, x in structure['files'].items() if not _prog_only(p)})
    for d in content['docs']:            # 기억 색인은 이 기간 사람 세션에 실제로 실렸을 때만 "매번 실림"
        if d['kind'] == '기억' and d['load'] == 'always' and d['path'] not in S['start_docs']:
            d['load'] = 'not_loaded'
    review = content_review(content, reviewer, expect, exclude) if do_review else None
    now = datetime.now().strftime('%Y-%m-%d %H:%M')
    if review is not None:
        review['at'] = now
    if isinstance(ab, dict):
        ab['at'] = now
        ab['config_fp'], ab['same_config'] = config_fp, True
    return dict(scan=S, structure=structure, content=content, review=review, measure=ab, config_fp=config_fp, rx=rx, hooks_registered=len(hooks), unread_settings=unread, notices=head, known_limits=KNOWN_LIMITS,
                read=dict(config=config, claude_json=cj, history=hp, settings=[f for f in sfiles if os.path.exists(f)]))


# 판정 기준표(사람 결정 2026-12-23): 진단서 첫 화면 숫자에 붙이는 한 낱말. 기준값은 여기 한 곳에만 두고 진단서 부록에 그대로 공개한다
JUDGE = [
    dict(key='start_tokens', label='첫 답 전에 읽는 양(기록 중앙값, 토큰)', steps=[('<=', 20000, '가벼움'), ('<=', 50000, '보통')], last='무거움',
         rule='2만 이하 가벼움 · 5만 이하 보통 · 그보다 많으면 무거움'),
    dict(key='blocks_per_day', label='훅이 도구를 막은 횟수(하루 평균)', steps=[('==', 0, '없음'), ('<', 1, '가끔'), ('<=', 10, '잦음')], last='매우 잦음',
         rule='0번 없음 · 1번 미만 가끔 · 10번 이하 잦음 · 그보다 많으면 매우 잦음'),
    dict(key='rewrites_per_day', label='훅이 답을 다시 쓰게 한 횟수(하루 평균)', steps=[('==', 0, '없음'), ('<', 1, '가끔')], last='잦음',
         rule='0번 없음 · 1번 미만 가끔 · 그 이상 잦음(일부러 켠 검사라면 그대로 둬도 됨)'),
    dict(key='idle_count', label='실리지만 기간 동안 부른 적 없는 것(개수)', steps=[('==', 0, '없음'), ('<=', 5, '조금')], last='많음',
         rule='0개 없음 · 5개 이하 조금 · 6개 이상 많음'),
    dict(key='hook_min_per_day', label='훅 실행 시간(하루 평균, 분 — 함께 도는 훅을 더한 값)', steps=[('<', 1, '작음'), ('<=', 10, '보통')], last='큼',
         rule='1분 미만 작음 · 10분 이하 보통 · 그보다 길면 큼'),
]
_JOPS = {'<=': lambda v, b: v <= b, '<': lambda v, b: v < b, '==': lambda v, b: v == b}


def judge(key, value):
    """기준표대로 한 낱말. 값이 없으면 None(판정하지 않음)"""
    if value is None:
        return None
    j = next(x for x in JUDGE if x['key'] == key)
    for op, b, word in j['steps']:
        if _JOPS[op](value, b):
            return word
    return j['last']


def judge_table():
    return [dict(key=j['key'], label=j['label'], rule=j['rule']) for j in JUDGE]


def watch_parent():
    """앱과의 연결(표준 입력)이 끊기면 — 앱 종료·업데이트·충돌·강제 종료 어느 길이든 — 자기 프로세스 묶음(돌던 claude 포함)을 끈다"""
    import threading

    def run():
        try:
            while os.read(0, 4096):   # 버퍼 없는 읽기: 잠금을 쥐지 않아 파이썬이 끝날 때 멈추거나 강제 종료(SIGABRT)되지 않는다
                pass
        except OSError:
            pass
        try:
            if os.getpgrp() == os.getpid():   # 앱이 따로 띄운 묶음의 우두머리일 때만 묶음째(다른 프로그램을 끄지 않게)
                os.killpg(os.getpgrp(), signal.SIGTERM)
            else:
                os.kill(os.getpid(), signal.SIGTERM)
        except OSError:
            os._exit(143)
    threading.Thread(target=run, daemon=True).start()


def local_day(iso):
    """세계 표준시 시각 → 이 PC 날짜(YYYY-MM-DD)"""
    try:
        return datetime.fromisoformat(str(iso).replace('Z', '+00:00')).astimezone().strftime('%Y-%m-%d')
    except ValueError:
        return str(iso or '?')[:10]


def failed_part(kind, v):
    """실측·내용 분석 결과가 실패인가(없음 포함)"""
    if not isinstance(v, dict):
        return True
    if v.get('error'):
        return True
    if kind == 'measure':
        return v.get('base') is None
    return False


def recheck_quotes(rv):
    """이어 쓴 내용 분석: 근거 인용이 지금 파일에도 있는지 다시 본다(받은 뒤 문서가 바뀌었을 수 있음)"""
    texts, total, now = {}, 0, 0
    for sg in rv.get('suggestions') or []:
        for q in sg.get('quotes') or []:
            f = q.get('file')
            if f not in texts:
                try:
                    texts[f] = _norm_unit(open(f, encoding='utf8', errors='replace').read())
                except (OSError, TypeError):
                    texts[f] = None
            q['now'] = bool(texts[f] is not None and _norm_unit(str(q.get('text') or '')) in texts[f])
            total += 1
            now += q['now']
    rv['recheck'] = dict(total=total, now=now)


def main(argv=None):
    config = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(os.path.expanduser('~'), '.claude')
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--config', default=config, help='Claude 설정 폴더(기본: CLAUDE_CONFIG_DIR 또는 ~/.claude)')
    ap.add_argument('--days', type=int, default=30)
    ap.add_argument('--until')
    ap.add_argument('--measure', action='store_true', help='끈 효과를 claude -p로 실측(기본 끔, 사용량이 듦)')
    ap.add_argument('--review', action='store_true', help='내 문서 내용을 Claude(claude -p)로 분석(기본 끔, 사용량이 듦, 문서 내용을 Claude에게 보냄)')
    ap.add_argument('--yes', action='store_true', help='--measure·--review에서 실행 계획을 보고 동의함')
    ap.add_argument('--plan-json', action='store_true', help='--measure·--review의 실행 계획을 한 줄 JSON으로(앱이 씀)')
    ap.add_argument('--watch-stdin', action='store_true', help='앱이 씀: 표준 입력이 닫히면(앱이 사라짐) 스스로 끝내고 돌던 claude도 끈다')
    ap.add_argument('--expect', help='계획(--plan-json)의 digest — 실행 때 보낼 내용이 다르면 보내지 않고 종료 코드 3')
    ap.add_argument('--exclude', action='append', default=[], help='--review에서 보내지 않을 문서 경로(여러 번 줄 수 있음, 동의 시트에서 뺀 것)')
    ap.add_argument('--keep', help='이번에 다시 하지 않은 실측·내용 분석은 이 지난 결과 파일의 것을 날짜와 함께 이어 씀')
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # 멈추면 finally(임시 폴더 지우기)가 돌고, 돌던 claude도 함께 끝낸다
    if a.plan_json:
        if a.measure == a.review:
            sys.exit('오류: --plan-json은 --measure나 --review 하나와 함께 씁니다')
        a.yes = False
    if a.watch_stdin:
        watch_parent()
    if (a.measure or a.review) and a.yes and not find_claude():
        sys.exit('오류: ' + no_claude_msg())
    say = (lambda kind, text, **k: print(json.dumps(dict(kind=kind, text=text, claude=find_claude(), claude_error=None if find_claude() else no_claude_msg(), **k), ensure_ascii=False))) if a.plan_json else (lambda kind, text, **k: print(text))
    try:
        if a.measure and not a.yes:
            res = run(a.config, a.days, a.until)
            P = installed_plugins(os.path.join(a.config, 'plugins', 'installed_plugins.json'), res['read']['settings'])
            servers = mcp_servers(res['read']['claude_json'], [os.path.join(c, '.mcp.json') for c in res['scan']['cwds']])
            for n, orig in res['scan']['server_names'].items():
                if n.startswith('claude_ai_') and n not in servers:
                    servers[n] = (orig, 'user')
            cands = measure_top(res['scan'], P)        # 기준 Q3: 목록 글자가 가장 큰 켠 플러그인 하나만
            plan = dict(runs=3 * (1 + len(cands)))      # 번갈아 3번씩
            say('measure', '실측 계획: Claude를 %d번 실행합니다(대상 %d개: %s). 사용자·프로젝트 훅은 끄고(관리자 설정의 훅은 꺼지지 않을 수 있음), '
                '기록은 남기지 않습니다. 실행마다 설정된 MCP 서버가 켜집니다. 사용량이 조금 듭니다. 동의하면 --yes를 붙여 다시 실행하세요.'
                % (plan['runs'], len(cands), ', '.join((c.split(':', 1)[1] + (' 플러그인' if c.startswith('plugin:') else ' MCP 서버')) for c in cands) or '없음'), runs=plan['runs'], targets=cands, digest=digest(json.dumps(cands)),
                target_names=[c.split(':', 1)[1] + (' 플러그인' if c.startswith('plugin:') else ' MCP 서버') for c in cands],
                est_tokens=int(plan['runs'] * (res['scan'].get('start_median') or 20000)),   # 어림(최대): 한 번에 기록 중앙값만큼 읽는다고 보고 × 실행 수 — 빈 폴더에서 돌려 실제는 더 적음
                out='짧은 질문 한 줄만 보냅니다. 내 문서·대화 기록은 보내지 않습니다.',
                keep=['설정 파일은 그대로(한 번 쓰는 임시 설정으로 돌림)', '사용자·프로젝트 훅은 끄고 돌림(관리자 설정의 훅은 꺼지지 않을 수 있음)', '대화 기록을 남기지 않음'],
                result='진단서 "사용량" 줄과 홈 결론에 실측으로 들어갑니다.')
            return
        if a.review and not a.yes:
            res = run(a.config, a.days, a.until)
            pr, sk = review_prompt(res['content'], a.exclude)
            skp = set(sk) | {os.path.normpath(x) for x in a.exclude}
            sent = [d for d in res['content']['docs'] if d['path'] not in skp and os.path.normpath(d['path']) not in skp and os.path.isfile(d['path'])]
            dch = sum(d['chars'] - d.get('comment_chars', 0) for d in sent)
            base = int(res['scan'].get('start_median') or 20000)   # claude가 켜질 때 읽는 양: 기록 중앙값(실측 계획과 같은 어림)
            say('review', '내용 분석 계획: 내 문서 %d개(문서 약 %s자, 지시문을 더한 보내는 글 약 %s자)를 Claude에게 한 번 보내 개선 제안을 받습니다. 사용량이 듭니다. 근거 인용이 파일에 없는 제안은 버립니다.%s 동의하면 --yes를 붙여 다시 실행하세요.'
                % (len(sent), format(dch, ','), format(len(pr), ','), (' 너무 커서 빼는 문서 %d개.' % len(sk)) if sk else ''), docs=len(sent), chars=len(pr), doc_chars=dch,
                doc_list=[dict(path=d['path'], chars=d['chars'] - d.get('comment_chars', 0), kind=d.get('kind'), load=d.get('load')) for d in sent], excluded=sorted(a.exclude), too_big=sk, digest=digest(pr),
                base_tokens=base, est_tokens=len(pr) + 8000 + base)   # 사용량 어림: 보내는 글자를 토큰으로 보고 + 답 몫 + claude가 켜질 때 읽는 양
            return
        res = run(a.config, a.days, a.until, a.measure, do_review=a.review, measure_targets=measure_top, expect=a.expect, exclude=a.exclude)
    except PlanChanged as ex:
        sys.stderr.write('오류: %s\n' % ex)
        sys.exit(3)
    except ValueError as ex:
        sys.exit(str(ex))
    if a.keep:
        try:
            prev = json.load(open(a.keep, encoding='utf8'))
        except (OSError, ValueError):
            prev = None
        if isinstance(prev, dict):
            for k, did in (('measure', a.measure), ('review', a.review)):
                pk = prev.get(k) if isinstance(prev.get(k), dict) else None
                if not did:
                    if res.get(k) is None and pk:
                        res[k] = dict(pk, kept=True)
                elif pk and failed_part(k, res.get(k)) and not failed_part(k, pk):   # 다시 해서 실패하면 앞서 받은 것을 지킨다
                    res[k] = dict(pk, kept=True, last_try=dict(at=(res.get(k) or {}).get('at'), error=(res.get(k) or {}).get('error') or '실패'))
    if isinstance(res.get('review'), dict) and res['review'].get('kept'):
        recheck_quotes(res['review'])
    m = res.get('measure')
    if isinstance(m, dict) and m.get('kept'):   # 이어 쓴 실측: 잰 때의 설정이 지금과 같은지(지문이 없던 옛 결과는 모름)
        m['same_config'] = (m.get('config_fp') == res.get('config_fp')) if m.get('config_fp') else None
    json.dump(res, open(a.out, 'w', encoding='utf8'), ensure_ascii=False, indent=1, default=str)
    s = res['scan']
    print(json.dumps(dict(sessions=s['sessions'], auto=sum(s['auto_sessions'].values()), start_median=s['start_median'], blocks=len(s['blocks']), rx=len(res['rx'])), ensure_ascii=False))
    for h in res['notices']:
        print('알림:', h)


if __name__ == '__main__':
    main()
