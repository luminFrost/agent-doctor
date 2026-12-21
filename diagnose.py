#!/usr/bin/env python3
"""진단(새 검사 기준): 대화 기록에서 실제로 일어난 일만 센다.
  - 막힘: hook이 Claude의 도구 호출을 막은 횟수(어느 hook·어느 플러그인·어느 프로젝트·언제)
  - 사용: 플러그인·MCP 서버마다 실제로 부른 횟수(Claude가 부른 skill·agent·도구 + 사람이 친 /명령)
  - 실림: 그 출처가 세션 시작 때 목록에 올라온 세션 수
  - 시작 토큰: 세션마다 첫 응답이 읽은 입력 토큰(실측)
  - 끈 효과(선택): 설정 파일을 바꾸지 않고 `claude -p --settings`로 한 번씩 꺼서 시작 토큰을 실측
표준 라이브러리만 쓴다(파이썬 3.9). 파일은 읽기만 한다.
  python3 diagnose.py [--projects-dir D] [--days 30] [--until ISO] [--plugins-dir D] [--measure] --out result.json"""
import argparse, glob, json, os, re, statistics, subprocess, tempfile
from collections import Counter
from datetime import datetime, timedelta, timezone

HOOK_RE = re.compile(r'(\w+)(?::(\w+))? hook (?:error|blocking error)')  # "PreToolUse:Edit hook error: ..."
TITLE_RE = re.compile(r'\[([^\]\n]{3,60})\]')
CMD_RE = re.compile(r'<command-name>/?([\w:.-]+)</command-name>')
LIST_RE = re.compile(r'^- ([\w.-]+:[\w.:-]+)')  # skill·agent 목록 한 줄: "- 출처:이름: 설명"


def source_of(name):
    """skill·agent·도구 이름 → 출처 키(plugin:<이름> / mcp:<서버>). 출처가 없으면(기본 도구·내 skill) None"""
    n = str(name or '')
    if n.startswith('mcp__plugin_'):
        return 'plugin:' + n[len('mcp__plugin_'):].split('_', 1)[0]
    if n.startswith('mcp__'):
        parts = n.split('__')
        return ('mcp:' + parts[1]) if len(parts) > 2 and parts[1] else None
    if ':' in n:
        return 'plugin:' + n.split(':', 1)[0]
    return None


def _text(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return '\n'.join(_text(x.get('text', '') if isinstance(x, dict) else x) for x in c)
    return '' if c is None else str(c)


def _iso(ts):
    try:
        d = datetime.fromisoformat(str(ts).replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def scan(pdir, days=30, until=None):
    """대화 기록 폴더를 읽어 막힘·사용·실림·시작 토큰을 센다. until(ISO)이 없으면 지금 기준"""
    end = _iso(until) if until else datetime.now(timezone.utc)
    begin = end - timedelta(days=days)
    files = sorted(glob.glob(os.path.join(pdir, '*', '*.jsonl')) + glob.glob(os.path.join(pdir, '*', '*', 'subagents', '*.jsonl')))
    blocks = []                 # (시각, 프로젝트, 도구, 대상, hook 이름)
    uses = Counter()
    loaded = Counter()          # 출처 → 그 출처가 목록에 실린 주 세션 수
    starts = []
    errors_other = 0
    sessions = 0
    seen = set()  # 이미 센 도구 호출 id·사람 메시지 id(이어 연 세션의 복사본을 두 번 세지 않는다)
    for f in files:
        sub = '/subagents/' in f.replace(os.sep, '/')
        proj = os.path.basename(os.path.dirname(f)) if not sub else os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(f))))
        tool_by_id = {}
        first = None
        here = set()
        inside = False
        for line in open(f, encoding='utf8', errors='replace'):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            t = _iso(e.get('timestamp')) if e.get('timestamp') else None
            if t is not None and (t < begin or t > end):
                continue
            if t is None and e.get('type') in ('user', 'assistant'):
                continue  # 시각 없는 대화 줄은 기간을 알 수 없어 세지 않는다
            if t is not None:
                inside = True
            side = bool(e.get('isSidechain')) or sub
            a = e.get('attachment')
            if isinstance(a, dict) and not side:
                at = a.get('type')
                names = []
                if at == 'skill_listing':
                    names = [m.group(1) for ln in str(a.get('content') or '').splitlines() for m in [LIST_RE.match(ln)] if m]
                    names += list(a.get('names') or [])
                elif at == 'agent_listing_delta':
                    names = list(a.get('addedTypes') or [])
                elif at == 'deferred_tools_delta':
                    names = [str(x).split(':', 1)[0] for x in (a.get('addedNames') or a.get('addedLines') or [])]
                elif at == 'mcp_instructions_delta':
                    names = ['mcp__%s__x' % re.sub(r'[^\w-]', '_', str(x)) for x in (a.get('addedNames') or [])]
                for nm in names:
                    s = source_of(nm)
                    if s:
                        here.add(s)
            m = e.get('message')
            if not isinstance(m, dict):
                continue
            if e.get('type') == 'assistant':
                if first is None and not side and isinstance(m.get('usage'), dict):
                    u = m['usage']
                    first = sum(int(u.get(k) or 0) for k in ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'))
                for b in m.get('content') or []:
                    if isinstance(b, dict) and b.get('type') == 'tool_use':
                        nm = b.get('name', '')
                        inp = b.get('input') if isinstance(b.get('input'), dict) else {}
                        tool_by_id[b.get('id')] = (nm, inp)
                        if ('u', b.get('id')) in seen:
                            continue
                        seen.add(('u', b.get('id')))
                        if nm == 'Skill':
                            s = source_of(inp.get('skill'))
                        elif nm in ('Agent', 'Task'):
                            s = source_of(inp.get('subagent_type'))
                        else:
                            s = source_of(nm)
                        if s:
                            uses[s] += 1
            elif e.get('type') == 'user':
                c = m.get('content')
                if not side and not e.get('isMeta') and ('m', e.get('uuid') or id(e)) not in seen:
                    seen.add(('m', e.get('uuid') or id(e)))
                    typed = _text(c) if not isinstance(c, list) else '\n'.join(_text(x.get('text', '')) for x in c if isinstance(x, dict) and x.get('type') == 'text')
                    for cmd in CMD_RE.findall(typed):
                        s = source_of(cmd)
                        if s:
                            uses[s] += 1
                if isinstance(c, list):
                    for b in c:
                        if not (isinstance(b, dict) and b.get('type') == 'tool_result' and b.get('is_error')):
                            continue
                        if ('b', b.get('tool_use_id')) in seen:
                            continue
                        seen.add(('b', b.get('tool_use_id')))
                        txt = _text(b.get('content'))
                        hm = HOOK_RE.search(txt)
                        if not hm:
                            errors_other += 1
                            continue
                        tm = TITLE_RE.search(txt[hm.end():hm.end() + 200])
                        nm, inp = tool_by_id.get(b.get('tool_use_id'), (hm.group(2) or '?', {}))
                        tgt = os.path.basename(str(inp.get('file_path') or '')) or str(inp.get('command') or '')[:60]
                        title = tm.group(1) if tm else (re.split(r'[.。\n]', txt[hm.end():].lstrip(': '))[0].strip()[:40] or '%s hook' % hm.group(1))
                        blocks.append((e.get('timestamp') or '', proj, nm, tgt, title))
        if not sub and inside:
            sessions += 1
            for s in here:
                loaded[s] += 1
            if first:
                starts.append(first)
    return dict(begin=begin.isoformat(), end=end.isoformat(), days=days, sessions=sessions, blocks=sorted(blocks),
                uses=dict(sorted(uses.items())), loaded=dict(sorted(loaded.items())), starts=starts,
                start_median=int(statistics.median(starts)) if starts else None, errors_other=errors_other)


def attribute_hooks(titles, plugins_dir):
    """hook 이름(막을 때 내는 [제목])이 어느 플러그인의 파일에 있는지 찾아 플러그인 이름을 돌려준다(못 찾으면 없음)"""
    out = {}
    want = set(titles)
    if not want or not plugins_dir or not os.path.isdir(plugins_dir):
        return out
    for root, dirs, files in os.walk(plugins_dir):
        dirs[:] = sorted(d for d in dirs if d not in ('node_modules', '.git', 'tests', 'test'))
        for fn in sorted(files):
            if not fn.endswith(('.js', '.mjs', '.cjs', '.ts', '.py', '.sh')):
                continue
            p = os.path.join(root, fn)
            try:
                if os.path.getsize(p) > 2000000:
                    continue
                s = open(p, encoding='utf8', errors='ignore').read()
            except OSError:
                continue
            for t in sorted(want):
                if t in s:
                    rel = os.path.relpath(p, plugins_dir).split(os.sep)
                    out[t] = rel[1] if len(rel) > 2 else rel[0]  # cache/<마켓>/<플러그인>/… → 플러그인
                    want.discard(t)
            if not want:
                return out
    return out


def first_usage(stdout):
    """claude -p --output-format stream-json 출력에서 첫 응답이 읽은 입력 토큰"""
    for ln in (stdout or '').splitlines():
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get('type') == 'assistant':
            u = (e.get('message') or {}).get('usage') or {}
            return sum(int(u.get(k) or 0) for k in ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'))
    return None


def claude_runner(settings):
    cwd = tempfile.mkdtemp(prefix='ad-measure-')
    cmd = ['claude', '-p', 'ok라고만 답해', '--output-format', 'stream-json', '--verbose', '--no-session-persistence']
    if settings:
        cmd += ['--settings', json.dumps(settings)]
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=300)
    return p.stdout if p.returncode == 0 else ''


def off_settings(source, plugin_ids):
    """출처 하나를 끄는 한 번용 설정(파일은 바꾸지 않는다)"""
    if source.startswith('plugin:'):
        pid = plugin_ids.get(source[len('plugin:'):])
        return {'enabledPlugins': {pid: False}} if pid else None
    if source.startswith('mcp:'):
        return {'deniedMcpServers': [{'serverName': source[len('mcp:'):]}]}
    return None


def measure(sources, plugin_ids, runner=claude_runner, tolerance=0.02):
    """지금 설정을 앞뒤로 두 번 재고(흔들림 확인) 출처마다 끈 설정으로 한 번씩 잰다.
    두 번 잰 지금 설정이 tolerance보다 많이 다르면 믿을 수 없다고 표시하고 줄어든 양을 내지 않는다"""
    base1 = first_usage(runner({}))
    rows = []
    for s in sources:
        st = off_settings(s, plugin_ids)
        rows.append(dict(source=s, tokens=first_usage(runner(st)) if st else None))
    base2 = first_usage(runner({}))
    ok = bool(base1 and base2 and abs(base1 - base2) <= tolerance * max(base1, base2))
    base = int((base1 + base2) / 2) if (base1 and base2) else (base1 or base2)
    for r in rows:
        r['saved'] = (base - r['tokens']) if (ok and r['tokens']) else None
    return dict(base=base, base_runs=[base1, base2], stable=ok, rows=rows)


def prescriptions(S, owners, ab=None, can_off=None):
    """처방: 실제 기록에 근거가 있는 것만. 숫자마다 확실한 정도(실측·알 수 없음)를 붙인다"""
    rx = []
    by_title = Counter(b[4] for b in S['blocks'])
    for title, n in sorted(by_title.items(), key=lambda x: (-x[1], x[0])):
        owner = owners.get(title)
        bs = [b for b in S['blocks'] if b[4] == title]
        rx.append(dict(kind='block', act='끄기' if owner else '확인', title=title, owner=owner, count=n, conf='실측',
                       by_project=sorted(Counter(b[1] for b in bs).items(), key=lambda x: (-x[1], x[0])),
                       by_tool=sorted(Counter(b[2] for b in bs).items(), key=lambda x: (-x[1], x[0])),
                       recent=[list(b[:4]) for b in bs[-3:]]))
    saved = {r['source']: r['saved'] for r in (ab or {}).get('rows', [])}
    blocked_owner = {r['owner'] for r in rx if r.get('owner')}
    for s, n in S['loaded'].items():
        if S['uses'].get(s, 0) or (can_off is not None and not can_off(s)):
            continue
        v = saved.get(s)
        rx.append(dict(kind='unused', act='끄기', source=s, sessions_loaded=n, uses=0, conf_uses='실측',
                       saved=v, conf_saved='실측' if v is not None else '알 수 없음',
                       also_blocks=s.startswith('plugin:') and s[len('plugin:'):] in blocked_owner))
    key = lambda r: (0 if r['kind'] == 'block' else 1, -(r.get('count') or 0), -(r.get('saved') or 0), r.get('source') or r.get('title'))
    return sorted(rx, key=key)


def plugin_ids_from(settings_path):
    try:
        s = json.load(open(settings_path, encoding='utf8'))
    except (OSError, ValueError):
        return {}
    return {k.split('@', 1)[0]: k for k, v in (s.get('enabledPlugins') or {}).items() if v}


def mcp_names_from(claude_json):
    """사용자가 넣은 MCP 서버 이름(계정 전체 + 프로젝트별). 도구 이름과 같은 꼴로"""
    try:
        d = json.load(open(claude_json, encoding='utf8'))
    except (OSError, ValueError):
        return set()
    names = set((d.get('mcpServers') or {}).keys())
    for v in (d.get('projects') or {}).values():
        if isinstance(v, dict):
            names |= set((v.get('mcpServers') or {}).keys())
    return {re.sub(r'[^\w-]', '_', n) for n in names}


def can_off_fn(plugin_ids, mcp_names):
    """끌 수 있는 출처인가: 켜 둔 플러그인, 사용자가 넣은 MCP 서버, claude.ai 연결(claude_ai_…). Claude 앱이 스스로 넣는 도구는 아님"""
    def f(s):
        if s.startswith('plugin:'):
            return s[len('plugin:'):] in plugin_ids
        n = s[len('mcp:'):]
        return n in mcp_names or n.startswith('claude_ai_')
    return f


def run(projects_dir, plugins_dir, settings, days=30, until=None, do_measure=False, runner=claude_runner, claude_json=None):
    S = scan(projects_dir, days, until)
    owners = attribute_hooks({b[4] for b in S['blocks']}, plugins_dir)
    ids = plugin_ids_from(settings)
    can_off = can_off_fn(ids, mcp_names_from(claude_json) if claude_json else set())
    ab = None
    if do_measure:
        cands = sorted(s for s in S['loaded'] if not S['uses'].get(s) and can_off(s))
        ab = measure(cands, ids, runner)
    return dict(scan={k: v for k, v in S.items() if k != 'starts'}, owners=owners, measure=ab, rx=prescriptions(S, owners, ab, can_off))


def main(argv=None):
    H = os.path.expanduser('~')
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--projects-dir', default=os.path.join(H, '.claude', 'projects'))
    ap.add_argument('--plugins-dir', default=os.path.join(H, '.claude', 'plugins', 'cache'))
    ap.add_argument('--settings', default=os.path.join(H, '.claude', 'settings.json'))
    ap.add_argument('--claude-json', default=os.path.join(H, '.claude.json'))
    ap.add_argument('--days', type=int, default=30)
    ap.add_argument('--until')
    ap.add_argument('--measure', action='store_true', help='끈 효과를 claude -p로 실측(사용량이 조금 듦)')
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    res = run(a.projects_dir, a.plugins_dir, a.settings, a.days, a.until, a.measure, claude_json=a.claude_json)
    json.dump(res, open(a.out, 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    s = res['scan']
    print(json.dumps(dict(sessions=s['sessions'], start_median=s['start_median'], blocks=len(s['blocks']), rx=len(res['rx'])), ensure_ascii=False))


if __name__ == '__main__':
    main()
