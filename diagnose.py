#!/usr/bin/env python3
"""진단(새 검사 기준): 대화 기록에서 실제로 일어난 일만 센다.
  - 막힘: hook이 Claude의 도구 호출을 막은 횟수, 답을 다시 쓰게 한 횟수(어느 hook·누구의 것·어느 프로젝트·언제)
  - 사용: 플러그인·MCP 서버마다 실제로 부른 횟수(Claude가 부른 skill·agent·도구·MCP 자료 + 사람이 친 /명령)
  - 실림: 그 출처가 사람이 연 세션의 시작 목록에 올라온 수
  - 시작 토큰: 사람이 연 세션마다 첫 응답이 읽은 입력 토큰(실측)
  - 끈 효과(선택): 설정 파일을 바꾸지 않고 `claude -p --settings`로 한 번씩 꺼서 시작 토큰을 실측
자동으로 실행된 세션(entrypoint sdk-*, 예: 플러그인이 띄운 요약용 claude -p)은 따로 센다.
처방은 "끄기"를 아낀다: 막힘은 늘 "확인"(지키는 hook일 수 있다), hook·LSP·출력 스타일이 있는 플러그인도 "확인".
표준 라이브러리만 쓴다(파이썬 3.9). 파일은 읽기만 한다.
  python3 diagnose.py [--projects-dir D] [--days 30] [--until ISO] [--measure] --out result.json"""
import argparse, glob, json, os, re, statistics, subprocess, sys, tempfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

HOOK_RE = re.compile(r'(\w+):([\w.-]+) hook error:\s*', re.S)       # "PreToolUse:Write hook error: …"(글 맨 앞)
DENY_RE = re.compile(r'Hook (\w+):([\w.-]+) denied this tool')     # JSON으로 막은 hook(이유 없음)
BLOCKING = ('PreToolUse', 'PermissionRequest')                     # 도구 호출을 실제로 막는 때
CMD_RE = re.compile(r'<command-name>/?([\w:.-]+)</command-name>')
LIST_RE = re.compile(r'^- ([\w.-]+:[\w.:-]+)')                      # skill·agent 목록 한 줄: "- 출처:이름: 설명"
GENERIC = {'hook', 'hooks', 'blocked', 'block', 'error', 'warn', 'warning', 'blocked by hook', 'denied', 'info', 'note'}
SKIP_DIRS = ('node_modules', '.git', 'tests', 'test', '__tests__', 'fixtures')
SCRIPT_EXT = ('.js', '.mjs', '.cjs', '.ts', '.py', '.sh', '.rb', '.json')
TS_RE = re.compile(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:?\d\d)?$')


def norm_server(name):
    """MCP 서버 이름 → 도구 이름 속 꼴(Claude Code와 같은 규칙: ASCII 글자·숫자·_·- 말고는 _, claude.ai 연결은 _ 겹침·앞뒤 _ 정리)"""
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


class Names:
    """skill·agent·도구 이름 → 출처 키(plugin:<이름> / mcp:<서버 꼴>). 플러그인 이름은 아는 이름과 가장 길게 맞는 것"""
    def __init__(self, plugins=()):
        self.plugins = sorted({norm_server(p) for p in plugins}, key=lambda p: -len(p))

    def __call__(self, name):
        n = str(name or '')
        if n.startswith('mcp__plugin_'):
            head = n[len('mcp__plugin_'):].split('__', 1)[0]
            for p in self.plugins:
                if head == p or head.startswith(p + '_'):
                    return 'plugin:' + p
            return 'plugin:' + head.split('_', 1)[0]
        if n.startswith('mcp__'):
            parts = n[len('mcp__'):].split('__', 1)
            return ('mcp:' + parts[0]) if len(parts) == 2 and parts[0] else None
        if ':' in n:
            return 'plugin:' + n.split(':', 1)[0]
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


def scan(pdir, days=30, until=None, plugins=()):
    """대화 기록 폴더를 읽어 막힘·사용·실림·시작 토큰을 센다. until(ISO)이 없으면 지금 기준"""
    end = parse_ts(until) if until else datetime.now(timezone.utc)
    if end is None:
        raise ValueError('기준 시각을 읽지 못했습니다: %r (예: 2026-12-21T12:00:00Z)' % until)
    begin = end - timedelta(days=days)
    src = Names(plugins)
    files = sorted(glob.glob(os.path.join(pdir, '*', '*.jsonl')) + glob.glob(os.path.join(pdir, '*', '*', 'subagents', '*.jsonl')))
    blocks, answer_blocks = [], []
    uses, last_used, invoked, injected, loaded = Counter(), {}, Counter(), Counter(), Counter()
    bare_typed = Counter()       # 접두 없이 친 /명령(나중에 skill 목록으로 주인을 찾는다)
    bare_owner = defaultdict(set)
    starts, sessions, auto_sessions, errors_other = [], 0, Counter(), 0
    seen = set()
    orig_names = {}

    def use(s, ts, inside):
        if not s:
            return
        if inside:
            uses[s] += 1
        if ts and ts > last_used.get(s, ''):
            last_used[s] = ts

    for f in files:
        rel = f.replace(os.sep, '/')
        sub = '/subagents/' in rel or os.path.basename(f).startswith('agent-')
        proj = rel.split('/')[-4] if '/subagents/' in rel else rel.split('/')[-2]
        tool_by_id, here = {}, set()
        first, first_ts, copied_start, entry, first_text = None, None, None, None, None
        inside_any = False
        for line in open(f, encoding='utf8', errors='replace'):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            entry = entry or e.get('entrypoint')
            uid = e.get('uuid')
            if uid:
                if ('l', uid) in seen:          # 이어 연 세션이 복사해 둔 앞 기록: 한 번만 센다
                    if copied_start is None:
                        copied_start = True
                    continue
                seen.add(('l', uid))
                if copied_start is None and e.get('type') in ('user', 'assistant'):
                    copied_start = False
            raw_ts = e.get('timestamp')
            t = parse_ts(raw_ts) if raw_ts else None
            if e.get('type') in ('user', 'assistant', 'attachment') and t is None:
                continue                         # 시각 없는 줄은 기간을 알 수 없어 세지 않는다
            if t is not None and first_ts is None:
                first_ts = t
            inside = t is not None and begin <= t <= end
            inside_any = inside_any or inside
            side = bool(e.get('isSidechain')) or sub
            auto = str(entry or '').startswith('sdk')   # 프로그램이 띄운 세션(claude -p 등): 사용·막힘은 세고, 시작 토큰·실림은 사람 세션만
            if auto and first_text is None and e.get('type') == 'user' and isinstance((e.get('message') or {}).get('content'), str):
                first_text = e['message']['content'].strip()[:60]
            a = e.get('attachment')
            if isinstance(a, dict) and inside:
                at = a.get('type')
                names = []
                if at == 'skill_listing' and not side:
                    names = [m.group(1).rstrip(':') for ln in str(a.get('content') or '').splitlines() for m in [LIST_RE.match(ln)] if m]
                    names += list(a.get('names') or [])
                elif at == 'agent_listing_delta' and not side:
                    names = list(a.get('addedTypes') or [])
                elif at == 'deferred_tools_delta' and not side:
                    names = [str(x).split(':', 1)[0] for x in (a.get('addedNames') or a.get('addedLines') or [])]
                elif at == 'mcp_instructions_delta' and not side:
                    names = ['mcp__%s__x' % norm_server(x) for x in (a.get('addedNames') or [])]
                    for x in a.get('addedNames') or []:
                        orig_names[norm_server(x)] = str(x)   # 끄는 설정에는 원래 이름이 필요하다(claude.ai 연결 등)
                elif at == 'invoked_skills':
                    for sk in a.get('skills') or []:
                        p = str((sk or {}).get('path') or '')
                        if p.startswith('plugin:'):
                            invoked['plugin:' + p.split(':')[1]] += 1
                elif at == 'hook_additional_context':
                    for k in a.get('hookKinds') or []:
                        m = re.search(r'([\w.-]+)@[\w.-]+', str(k))
                        if m:
                            injected['plugin:' + norm_server(m.group(1))] += 1
                elif at == 'hook_blocking_error':
                    be = a.get('blockingError') if isinstance(a.get('blockingError'), dict) else {}
                    answer_blocks.append((raw_ts or '', proj, a.get('hookEvent') or a.get('hookName') or '?',
                                          str(be.get('command') or ''), _first_sentence(str(be.get('blockingError') or ''), 60)))
                for nm in names:
                    s = src(nm)
                    if s:
                        here.add(s)
                    if ':' in nm and not nm.startswith('mcp__'):
                        bare_owner[nm.split(':', 1)[1]].add(nm.split(':', 1)[0])
            m = e.get('message')
            if not isinstance(m, dict):
                continue
            if e.get('type') == 'assistant':
                if first is None and not side and isinstance(m.get('usage'), dict):
                    u = m['usage']
                    tot = sum(int(u.get(k) or 0) for k in ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'))
                    if tot > 0:                  # 합성 응답(토큰 0)은 건너뛰고 다음 진짜 응답을 본다
                        first = tot
                for b in m.get('content') or []:
                    if not (isinstance(b, dict) and b.get('type') == 'tool_use'):
                        continue
                    nm = b.get('name', '')
                    inp = b.get('input') if isinstance(b.get('input'), dict) else {}
                    if b.get('id'):
                        tool_by_id[b['id']] = (nm, inp)
                        if ('u', b['id']) in seen:
                            continue
                        seen.add(('u', b['id']))
                    if nm == 'Skill':
                        use(src(inp.get('skill')), raw_ts, inside)
                    elif nm in ('Agent', 'Task'):
                        use(src(inp.get('subagent_type')), raw_ts, inside)
                    elif nm in ('ReadMcpResourceTool', 'ListMcpResourcesTool') and inp.get('server'):
                        use('mcp:' + norm_server(inp['server']), raw_ts, inside)
                    else:
                        use(src(nm), raw_ts, inside)
            elif e.get('type') == 'user':
                c = m.get('content')
                if not side and not e.get('isMeta') and not e.get('isCompactSummary'):
                    typed = _text(c) if not isinstance(c, list) else '\n'.join(_text(x.get('text', '')) for x in c if isinstance(x, dict) and x.get('type') == 'text')
                    if typed.lstrip().startswith('<command-'):   # 사람이 친 명령은 메시지 맨 앞에 온다(붙여 넣은 기록 속 명령은 아님)
                        cm = CMD_RE.search(typed)
                        if cm:
                            if ':' in cm.group(1):
                                use(src(cm.group(1)), raw_ts, inside)
                            elif inside:
                                bare_typed[cm.group(1)] += 1
                if isinstance(c, list) and inside:
                    for b in c:
                        if not (isinstance(b, dict) and b.get('type') == 'tool_result' and b.get('is_error')):
                            continue
                        tid = b.get('tool_use_id')
                        if tid:
                            if ('b', tid) in seen:
                                continue
                            seen.add(('b', tid))
                        pb = parse_block(_text(b.get('content')))
                        if not pb or pb[0] not in BLOCKING:
                            errors_other += 1
                            continue
                        nm, inp = tool_by_id.get(tid, (pb[1], {}))
                        tgt = os.path.basename(str(inp.get('file_path') or '')) or str(inp.get('command') or '')[:60]
                        blocks.append((raw_ts or '', proj, nm, tgt, pb[2], pb[3] or ''))
        if sub:
            continue
        if str(entry or '').startswith('sdk'):
            if inside_any:
                auto_sessions[first_text or '(첫 글 없음)'] += 1
            continue
        if not inside_any:
            continue
        sessions += 1
        for s in here:
            loaded[s] += 1
        if first and copied_start is not True and first_ts is not None and first_ts >= begin:
            starts.append(first)             # 기간 안에서 시작한(이어 연 것이 아닌) 세션의 진짜 시작만
    for cmd, n in bare_typed.items():
        owners_ = bare_owner.get(cmd) or set()
        if len(owners_) == 1:
            uses['plugin:' + next(iter(owners_))] += n
    return dict(begin=begin.isoformat(), end=end.isoformat(), days=days, sessions=sessions, auto_sessions=dict(auto_sessions),
                blocks=sorted(blocks), answer_blocks=sorted(answer_blocks), uses=dict(sorted(uses.items())),
                last_used=dict(sorted(last_used.items())), invoked=dict(sorted(invoked.items())), injected=dict(sorted(injected.items())),
                loaded=dict(sorted(loaded.items())), server_names=dict(sorted(orig_names.items())), starts=starts,
                start_median=int(statistics.median(starts)) if starts else None, errors_other=errors_other)


# ---------------- 설치 정보 ----------------
def installed_plugins(plugins_json, settings_files):
    """플러그인 이름 → {ids, enabled, paths, scopes, features}. 켜짐은 설정 파일들의 enabledPlugins(나중 것이 이긴다)"""
    enabled = {}
    for sf in settings_files:
        try:
            s = json.load(open(sf, encoding='utf8'))
        except (OSError, ValueError):
            continue
        for k, v in (s.get('enabledPlugins') or {}).items():
            enabled[k] = bool(v)
    try:
        d = json.load(open(plugins_json, encoding='utf8'))
    except (OSError, ValueError):
        d = {}
    out = {}
    for pid, recs in ((d.get('plugins') if isinstance(d.get('plugins'), dict) else {}) or {}).items():
        if not isinstance(recs, list):
            continue
        P = out.setdefault(norm_server(pid.split('@', 1)[0]), dict(ids=[], enabled=False, paths=[], scopes=set()))
        P['ids'].append(pid)
        P['enabled'] = P['enabled'] or enabled.get(pid, False)
        for r in recs:
            if isinstance(r, dict) and r.get('installPath'):
                P['paths'].append(r['installPath'])
                P['scopes'].add(r.get('scope') or 'user')
    for k, v in enabled.items():            # 설치 기록에 없어도 켜 둔 것
        if v:
            P = out.setdefault(norm_server(k.split('@', 1)[0]), dict(ids=[], enabled=True, paths=[], scopes={'user'}))
            P['enabled'] = True
            if k not in P['ids']:
                P['ids'].append(k)
    for P in out.values():
        P['scopes'] = sorted(P['scopes'])
        P['features'] = sorted({f for p in P['paths'] for f in _features(p)})
    return out


def _features(path):
    """그 플러그인이 부르지 않아도 도는 것(hook·LSP·출력 스타일·상태 줄)"""
    f = []
    if os.path.isfile(os.path.join(path, 'hooks', 'hooks.json')):
        f.append('hook')
    if os.path.isfile(os.path.join(path, '.lsp.json')):
        f.append('LSP')
    if os.path.isdir(os.path.join(path, 'output-styles')):
        f.append('출력 스타일')
    try:
        pj = json.load(open(os.path.join(path, '.claude-plugin', 'plugin.json'), encoding='utf8'))
        for k, lab in (('hooks', 'hook'), ('lspServers', 'LSP'), ('outputStyles', '출력 스타일'), ('statusLine', '상태 줄')):
            if pj.get(k):
                f.append(lab)
    except (OSError, ValueError, AttributeError):
        pass
    return f


def mcp_servers(claude_json):
    """사용자가 넣은 MCP 서버: 도구 이름 꼴 → (원래 이름, 범위 'user'|'project')"""
    try:
        d = json.load(open(claude_json, encoding='utf8'))
    except (OSError, ValueError):
        return {}
    out = {}
    for v in (d.get('projects') or {}).values():
        if isinstance(v, dict):
            for n in (v.get('mcpServers') or {}):
                out[norm_server(n)] = (n, 'project')
    for n in (d.get('mcpServers') or {}):
        out[norm_server(n)] = (n, 'user')
    return out


def user_hook_scripts(settings_files):
    """설정 파일의 hook 명령이 가리키는 스크립트 파일(있는 것만)"""
    out = []
    for sf in settings_files:
        try:
            s = json.load(open(sf, encoding='utf8'))
        except (OSError, ValueError):
            continue
        for groups in (s.get('hooks') or {}).values():
            for g in groups or []:
                for h in (g or {}).get('hooks') or []:
                    for tok in re.findall(r'[~\w./-]+', str((h or {}).get('command') or '')):
                        p = os.path.expanduser(tok)
                        if '/' in tok and os.path.isfile(p):
                            out.append((sf, p))
    return out


def plugin_files(plugins, user_scripts=()):
    files = []
    for name, P in sorted(plugins.items()):
        if not P['enabled']:
            continue
        for root in P['paths']:
            for r, dirs, fs in os.walk(root):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                files += [('plugin:' + name, os.path.join(r, x)) for x in sorted(fs) if x.endswith(SCRIPT_EXT)]
    return files + [('설정:' + sf, p) for sf, p in user_scripts]


def _read(p, cache={}):
    if p not in cache:
        try:
            cache[p] = open(p, encoding='utf8', errors='ignore').read() if os.path.getsize(p) <= 2000000 else ''
        except OSError:
            cache[p] = ''
    return cache[p]


def unique_owner(text, files):
    """그 글이 켜 둔 플러그인·사용자 hook 스크립트 중 딱 한 곳에만 있으면 그 주인, 아니면 None"""
    if not text or text.lower() in GENERIC or len(text) < 4:
        return None
    hits = {o for o, p in files if text in _read(p)}
    return next(iter(hits)) if len(hits) == 1 else None


def attribute_auto(auto_sessions, files):
    """자동 실행 세션(같은 첫 글로 3번 넘게 시작)을 띄운 플러그인: 첫 글 앞부분이 한 곳에만 있을 때"""
    return {t: unique_owner(t[:30], files) for t, n in auto_sessions.items() if n >= 3}


def attribute_hooks(blocks, plugins, user_scripts):
    """막힘마다 주인: 명령 경로가 있으면 경로로, 아니면 제목 글이 켜 둔 플러그인·사용자 hook 스크립트 중 한 곳에만 있을 때만.
    흔한 낱말 제목·여러 곳에서 걸림·못 찾음은 주인 없음(None)"""
    out, files = {}, plugin_files(plugins, user_scripts)
    for b in blocks:
        title, cmd = b[4], b[5]
        if (title, cmd) in out:
            continue
        owner = None
        if cmd:
            m = re.search(r'/plugins/cache/[^/]+/([^/]+)/', cmd)
            owner = ('plugin:' + norm_server(m.group(1))) if m else next((o for o, p in files if o.startswith('설정:') and p in os.path.expanduser(cmd)), None)
        else:
            owner = unique_owner(title, files)
        out[(title, cmd)] = owner
    return out


# ---------------- 끈 효과 실측 ----------------
def first_usage(stdout):
    """claude -p --output-format stream-json 출력에서 첫 응답이 읽은 입력 토큰"""
    for ln in (stdout or '').splitlines():
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get('type') == 'assistant':
            u = (e.get('message') or {}).get('usage') or {}
            v = sum(int(u.get(k) or 0) for k in ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'))
            if v > 0:
                return v
    return None


def claude_runner(settings):
    cwd = tempfile.mkdtemp(prefix='ad-measure-')
    cmd = ['claude', '-p', 'ok라고만 답해', '--output-format', 'stream-json', '--verbose', '--no-session-persistence']
    if settings:
        cmd += ['--settings', json.dumps(settings)]
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired):
        return ''
    return p.stdout if p.returncode == 0 else ''


def off_settings(source, plugins, servers):
    """출처 하나를 끄는 한 번용 설정(파일은 바꾸지 않는다). 끌 길이 확실하지 않으면 None"""
    if source.startswith('plugin:'):
        P = plugins.get(source[len('plugin:'):])
        return {'enabledPlugins': {i: False for i in P['ids']}} if P and P['ids'] else None
    n = source[len('mcp:'):]
    if n in servers:
        return {'deniedMcpServers': [{'serverName': servers[n][0]}]}
    return None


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
    return dict(base=base, base_runs=[base1, base2], stable=ok, rows=rows)


# ---------------- 처방 ----------------
def can_off(s, plugins, servers):
    if s.startswith('plugin:'):
        P = plugins.get(s[len('plugin:'):])
        return bool(P and P['enabled'])
    n = s[len('mcp:'):]
    return n in servers or n.startswith('claude_ai_')


def prescriptions(S, owners, plugins, servers, ab=None):
    """처방: 실제 기록에 근거가 있는 것만. 숫자마다 확실한 정도(실측·알 수 없음)"""
    rx = []
    groups = defaultdict(list)
    for b in S['blocks']:
        groups[(b[4], b[5])].append(b)
    for (title, cmd), bs in groups.items():
        rx.append(dict(kind='block', act='확인', title=title or '(이유 없이 막음)', command=cmd or None,
                       owner=owners.get((title, cmd)), count=len(bs), conf='실측',
                       by_project=sorted(Counter(b[1] for b in bs).items(), key=lambda x: (-x[1], x[0])),
                       by_tool=sorted(Counter(b[2] for b in bs).items(), key=lambda x: (-x[1], x[0])),
                       recent=[list(b[:4]) for b in bs[-3:]]))
    ag = defaultdict(list)
    for b in S['answer_blocks']:
        ag[(b[2], b[3])].append(b)
    for (ev, cmd), bs in ag.items():
        rx.append(dict(kind='answer_block', act='확인', title=cmd or ev, event=ev, count=len(bs), conf='실측', sample=bs[-1][4]))
    saved = {r['source']: r['saved'] for r in (ab or {}).get('rows', [])}
    blocked_owner = {r['owner'] for r in rx if r.get('owner')}
    for s, n in S['loaded'].items():
        if S['uses'].get(s, 0) or S['invoked'].get(s, 0) or not can_off(s, plugins, servers):
            continue
        P = plugins.get(s[len('plugin:'):]) if s.startswith('plugin:') else None
        feats = list(P['features']) if P else []
        if S['injected'].get(s):
            feats.append('시작 글 %d번' % S['injected'][s])
        last = S['last_used'].get(s)
        base = dict(source=s, sessions_loaded=n, uses=0, conf_uses='실측', last_used=last, also_blocks=s in blocked_owner)
        if feats:
            rx.append(dict(base, kind='works_quietly', act='확인', features=feats))
        elif last:
            rx.append(dict(base, kind='stale', act='확인'))
        else:
            v = saved.get(s)
            rx.append(dict(base, kind='unused', act='끄기', saved=v, conf_saved='실측' if v is not None else '알 수 없음',
                           scope=(servers.get(s[4:], ('', 'user'))[1] if s.startswith('mcp:') else 'user')))
    order = {'block': 0, 'answer_block': 1, 'unused': 2, 'works_quietly': 3, 'stale': 4}
    key = lambda r: (order[r['kind']], -(r.get('count') or 0), -(r.get('saved') or 0), -(r.get('sessions_loaded') or 0), r.get('source') or r.get('title') or '')
    return sorted(rx, key=key)


def run(projects_dir, plugins_json, settings_files, claude_json, days=30, until=None, do_measure=False, runner=claude_runner):
    plugins = installed_plugins(plugins_json, settings_files)
    servers = mcp_servers(claude_json)
    S = scan(projects_dir, days, until, plugins.keys())
    for n, orig in S['server_names'].items():   # claude.ai 연결: 설정 파일에 없고 시작 목록에만 원래 이름이 있다
        if n.startswith('claude_ai_') and n not in servers:
            servers[n] = (orig, 'user')
    owners = attribute_hooks(S['blocks'], plugins, user_hook_scripts(settings_files))
    ab = None
    if do_measure:
        cands = [r['source'] for r in prescriptions(S, owners, plugins, servers) if r['kind'] == 'unused' and r.get('scope') == 'user']
        ab = measure(cands, plugins, servers, runner)
    rx = prescriptions(S, owners, plugins, servers, ab)
    for t, o in sorted(attribute_auto(S['auto_sessions'], plugin_files(plugins)).items()):
        rx.append(dict(kind='auto', act='확인', title=t, owner=o, count=S['auto_sessions'][t], conf='실측'))
    owners_j = {('%s | %s' % k if k[1] else k[0]): v for k, v in sorted(owners.items())}
    return dict(scan={k: v for k, v in S.items() if k != 'starts'}, owners=owners_j, measure=ab, rx=rx)


def main(argv=None):
    H = os.path.expanduser('~')
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--projects-dir', default=os.path.join(H, '.claude', 'projects'))
    ap.add_argument('--plugins-json', default=os.path.join(H, '.claude', 'plugins', 'installed_plugins.json'))
    ap.add_argument('--settings', action='append', help='설정 파일(여러 번 가능). 기본 ~/.claude/settings.json')
    ap.add_argument('--claude-json', default=os.path.join(H, '.claude.json'))
    ap.add_argument('--days', type=int, default=30)
    ap.add_argument('--until')
    ap.add_argument('--measure', action='store_true', help='끈 효과를 claude -p로 실측(사용량이 조금 듦)')
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    try:
        res = run(a.projects_dir, a.plugins_json, a.settings or [os.path.join(H, '.claude', 'settings.json')], a.claude_json,
                  a.days, a.until, a.measure)
    except ValueError as ex:
        sys.exit(str(ex))
    json.dump(res, open(a.out, 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    s = res['scan']
    print(json.dumps(dict(sessions=s['sessions'], auto=s['auto_sessions'], start_median=s['start_median'], blocks=len(s['blocks']), rx=len(res['rx'])), ensure_ascii=False))


if __name__ == '__main__':
    main()
