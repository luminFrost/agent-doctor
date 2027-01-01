#!/usr/bin/env python3
"""규칙을 어겼는지 판정한다. 세기(keep.py)와 막기(Claude Code 훅)가 같은 판정을 쓴다. 이 파일 하나로 돈다(다른 파일을 부르지 않음).
  훅으로 부를 때: python3 guard.py --hook   표준 입력으로 훅 입력을 받고, 막을 때만 답을 낸다. 어떤 오류든 막지 않고 조용히 끝난다.
  막을 규칙은 같은 폴더의 rules.json, 막은 때는 log.jsonl에 적는다(때와 규칙 열쇠만, 내용은 적지 않음)."""
import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import time

LONG = 60              # 이보다 오래 걸리면 오래 걸린 명령(초)
KO_MIN = 60            # 이보다 짧은 글은 어느 말인지 보지 않는다(글자)
KO_PART = 0.1          # 글자 가운데 한글이 이보다 적으면 한국어 답이 아니다
LOG_MAX = 200000       # 막은 기록이 이보다 크면 더 적지 않는다(바이트)
EDITS = ('Edit', 'Write', 'MultiEdit', 'NotebookEdit')
WRAP = {'sudo', 'time', 'nohup', 'env', 'command', 'exec', 'nice', 'caffeinate'}
CUTTERS = {'tail', 'head', 'grep', 'sed', 'awk', 'cut'}
QUOTERS = {'echo', 'printf', 'grep', 'rg'}      # 뒤에 오는 것이 글자일 뿐인 명령
TESTS = re.compile(r'\b(?:test|tests|pytest|vitest|jest|check|lint|spec|e2e|verify|tsc|typecheck)\b|/(?:test|check|run)_\w+|_test\b', re.I)
BUILDS = re.compile(r'\b(?:build|compile|make|cmake|mypy|ruff|eslint|gradlew?|mvn|xcodebuild)\b', re.I)
# 이름에 test가 들어 있어도 시험을 돌린 것이 아닌 명령(ls tests, cat a.test.js)
LOOKS = CUTTERS | QUOTERS | {'git', 'gh', 'ls', 'cat', 'find', 'wc', 'diff', 'jq', 'sort', 'uniq', 'cd', 'mkdir', 'cp', 'mv', 'rm', 'touch', 'chmod', 'open', 'code', 'vim', 'nano', 'less', 'more', 'stat', 'file', 'tree', 'du', 'pwd', 'date', 'sleep', 'true', 'export', 'source', 'test'}
OLD = re.compile(r'(?:^|/)V\d[\w.]*__[^/]*\.(?:sql|java)$|(?:^|/)migrations?/(?:.*/)?[^/]+\.(?:sql|py|rb|ts|js|php)$')      # 마이그레이션 파일
LIMIT = 1000           # 규칙 문서 하나의 글자 상한(사용자가 바꿀 수 있음)
SAVE = re.compile(r'기억해|기억하|적용해 ?(?:줘|주|둬)|앞으로는?\s|규칙(?:으로|에)\s*(?:넣|추가|저장|적)|잊지 ?(?:마|말)|\bremember (?:this|that|to)\b|\bfrom now on\b', re.I)      # 오래 남기라는 말
AUTO = ('task-notification', 'system-reminder')      # 사람이 치지 않아도 들어오는 글의 꼬리표
# 지난 일: 날짜, 작업 번호, 줄 끝 괄호 속 지난 일
PAST = re.compile(r'(?<!\d)20\d\d-\d\d-\d\d(?!\d)(?!\s*(?:까지|부터|이후|전까지))|\b20\d{6}-[a-z]|\([^()]*(?:(?:했다|됐다|였다|었다|았다|났다|받았다)(?!면)|했음|됐음|였음|었음|났음|적이 있(?!으면|다면)|지적(?!받으면|하면|할|이 있으면))[^()]*\)\s*\.?$')
GIT_WAIT = 3           # 언제 커밋했는지 git에 묻는 데 기다리는 시간(초)
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_]\w*)\1([^\n]*)\n(?:.*?\n)?[ \t]*\2(?=\s|$)", re.S)


def parts(cmd):
    """셸 명령 → [(앞의 이음표, [낱말…])]. 여러 줄 입력(heredoc) 속 글은 명령이 아니다. 읽지 못하면 []"""
    lx = shlex.shlex(re.sub(r'\d>&\d', ' ', HEREDOC.sub(r'\3', cmd or '')), posix=True, punctuation_chars='();|&\n')
    lx.whitespace, lx.commenters = ' \t\r', ''
    lx.wordchars += '~-./*?=:@%+,!#$^{}[]<>'
    out, now, sep = [], [], ''
    try:
        for w in lx:
            if w and not w.strip('();|&\n'):
                if now:
                    out.append((sep, now))
                now, sep = [], w.strip('\n') or ';'
            else:
                now.append(w)
    except ValueError:
        return []
    if now:
        out.append((sep, now))
    res = []
    for s, ws in out:
        while ws and (re.match(r'^\w+=', ws[0]) or ws[0] in WRAP):
            ws = ws[1:]
        if ws and ws[0]:
            res.append((s, [os.path.basename(ws[0])] + ws[1:]))
    return res


def is_commit(ws):
    """git commit인가(git -C 폴더 commit 포함)"""
    if ws[0] != 'git':
        return False
    i = 1
    while i < len(ws) and ws[i].startswith('-'):
        i += 2 if ws[i] in ('-C', '-c') else 1
    return i < len(ws) and ws[i] == 'commit'


def uses(cmd, what):
    """명령 안에서 what(예: 'npm publish', '--no-verify')을 썼나. 따옴표 속 글이나 검색어는 쓴 것이 아니다"""
    want = what.split()
    if not want:
        return False
    words, flags = [w for w in want[1:] if not w.startswith('-')], [w for w in want[1:] if w.startswith('-')]
    has = lambda ws, f: any(w == f or w.startswith(f + '=') for w in ws[1:])
    for _, ws in parts(cmd):
        if want[0].startswith('-'):
            if ws[0] not in QUOTERS and all(has(ws, f) for f in want):
                return True
        elif ws[0] == want[0] and all(has(ws, f) for f in flags) and [w for w in ws[1:] if not w.startswith('-')][:len(words)] == words:
            return True
    return False


def touches(path, what):
    """고치는 파일이 what(예: 'db/migration/V*.sql')에 드나"""
    p, w = os.path.normpath(path or ''), what[2:] if what.startswith('./') else what
    pats = [w, '*/' + w] + ([] if '*' in w else [w.rstrip('/') + '/*', '*/' + w.rstrip('/') + '/*'])
    return any(fnmatch.fnmatchcase(p, x) for x in pats)


def is_test(ws):
    return ws[0] not in LOOKS and bool(TESTS.search(' '.join(ws[:4])))


def is_check(ws):
    """확인하는 명령인가(시험·빌드). 보기만 하는 명령(git status, ls)은 아니다"""
    return is_test(ws) or ws[0] not in LOOKS and bool(BUILDS.search(' '.join(ws[:4])))


def born(path, seen={}):
    """이 파일을 처음 커밋한 때(초). 커밋한 적이 없거나 모르면 None"""
    if path not in seen:
        try:
            p = subprocess.run(['git', '-C', os.path.dirname(path) or '.', 'log', '--diff-filter=A', '--format=%ct', '--', os.path.basename(path)], capture_output=True, text=True, timeout=GIT_WAIT)
            seen[path] = min((int(x) for x in p.stdout.split()), default=None)
        except (OSError, ValueError, subprocess.SubprocessError):
            seen[path] = None
    return seen[path]


def cut_commit(cmd):
    """확인 출력을 파이프로 자른 채 && 로 커밋을 이었나"""
    ps = parts(cmd)
    for i, (s, ws) in enumerate(ps):
        if s != '&&' or not is_commit(ws):
            continue
        for j in range(i - 1, -1, -1):
            if ps[j][0] == '|' and ps[j][1][0] in CUTTERS:
                h = j
                while h and ps[h][0] == '|':
                    h -= 1
                if is_check(ps[h][1]):
                    return True
            if ps[j][0] not in ('&&', '|'):
                break
    return False


def plain(text):
    """코드를 뺀 글"""
    return re.sub(r'```.*?(?:```|\Z)|`[^`\n]*`|https?://\S+|</?[a-zA-Z][^>]*>', ' ', text or '', flags=re.S)


def not_korean(text):
    """True/False, 짧아서 모르면 None"""
    ls = [c for c in plain(text) if c.isalpha()]
    if len(ls) < KO_MIN:
        return None
    return sum('가' <= c <= '힣' for c in ls) < KO_PART * len(ls)


def typed(text):
    """저절로 들어온 알림을 뺀, 사람이 친 글"""
    t = text.strip()
    if any(t.startswith('<%s>' % x) and t.endswith('</%s>' % x) and t.count('<%s>' % x) == 1 for x in AUTO):      # 통째로 알림 하나(알림 글이 꼬리표를 말할 수도 있다)
        return ''
    return re.sub(r'<(%s)>(?:(?!<\1>).)*?</\1>' % '|'.join(AUTO), ' ', t, flags=re.S)


def inside(cwd, dirs):
    return dirs is None or any(cwd == d or cwd.startswith(d.rstrip('/') + '/') for d in dirs)


def broke(rule, tool, inp, at=None):
    """이 도구 부르기가 규칙을 어기나(부르기 전에 알 수 있는 것만). at: 부른 때(지난 기록을 셀 때)"""
    k, what, cmd = rule['kind'], rule.get('what') or '', str(inp.get('command') or '')
    if tool in EDITS:
        path = str(inp.get('file_path') or inp.get('notebook_path') or '')
        if k == 'old' and (touches(path, what) if what else OLD.search(path)):
            t = born(path)
            return t is not None and t <= (time.time() if at is None else at)      # 새로 만드는 것은 어긴 것이 아니다
        return k == 'nofile' and touches(path, what)
    if tool != 'Bash':
        return False
    return (k in ('nocmd', 'ask') and uses(cmd, what)) or (k == 'cut' and cut_commit(cmd))


def cells(row):
    """표 한 줄 → 칸들. 코드 속 |는 나누지 않는다"""
    got = re.split(r'(?<!\\)\|', re.sub(r'`[^`\n]*`', lambda m: m.group(0).replace('|', '\0'), row.strip().strip('|')))
    return [c.replace('\0', '|').strip() for c in got]


def is_history(text):
    """규칙이 아니라 지난 일을 적은 줄인가. 표는 칸마다 본다"""
    if text.lstrip().startswith('|'):
        return any(is_history(c) for c in cells(text) if not c.startswith('|'))
    return bool(PAST.search(re.sub(r'`[^`\n]*`', ' ', text)))


def doc_role(path, docs=()):
    """고치는 파일이 Claude가 읽는 문서인가: rule 규칙 문서 · part skill·agent·명령 · None"""
    p = (path or '').replace(os.sep, '/')
    if not p.endswith('.md'):
        return None
    if os.path.basename(p) in ('CLAUDE.md', 'CLAUDE.local.md', 'AGENTS.md') or '/.claude/rules/' in p or p in docs:
        return 'rule'
    return 'part' if re.search(r'/\.claude/(?:skills|agents|commands)/', p) else None


def after_edit(tool, inp):
    """고친 뒤의 글 (앞, 뒤). 모르면 None"""
    try:
        with open(str(inp.get('file_path')), encoding='utf8', errors='replace') as fh:
            old = fh.read()
    except OSError:
        old = ''
    if tool == 'Write':
        return old, str(inp.get('content') or '')
    new = old
    for e in inp.get('edits') or [inp]:
        a, b = str(e.get('old_string') or ''), str(e.get('new_string') or '')
        if a not in new:
            return None
        new = new.replace(a, b) if e.get('replace_all') else new.replace(a, b, 1)
    return old, new


PLACE = ('저장하기 전에 자리를 먼저 정하세요. 1) 정말 오래 지킬 규칙인가? 이번 작업에만 필요하면 저장하지 않는다. '
         '2) 어디까지 적용되나? 모든 프로젝트면 전역 규칙(~/.claude/CLAUDE.md), 이 프로젝트면 프로젝트 규칙, 특정 폴더나 작업이면 .claude/rules의 paths나 skill. 확실하지 않으면 사용자에게 묻는다. '
         '3) 무엇을 적나? 규칙 문서에는 지킬 것과 하지 말 것만 한 줄로 적고, 날짜·경위·작업 내역·긴 설명은 별도 문서에 둔다. 짧은 까닭은 "…하기 때문"처럼 규칙 옆에 남겨도 된다. '
         '4) 같은 뜻의 규칙이 이미 있으면 새로 더하지 말고 그 줄을 고친다. 어디에 왜 적었는지 한 줄로 알려 준다.')


def misplaced(rule, tool, inp):
    """규칙 문서에 이력을 더하거나 상한을 넘겨 늘리나 → 막는 까닭 또는 None"""
    kind = doc_role(str(inp.get('file_path') or ''), rule.get('docs') or ()) if tool in ('Edit', 'Write', 'MultiEdit') else None
    got = after_edit(tool, inp) if kind else None
    if not got:
        return None
    old, new = (re.sub(r'<!--.*?(?:-->|\Z)', '', x, flags=re.S) for x in got)
    had = set(old.split('\n'))
    past = [x.strip() for x in new.split('\n') if x not in had and is_history(x)]
    if past and sum(map(is_history, new.split('\n'))) > sum(map(is_history, old.split('\n'))):
        return '이 문서에는 지킬 규칙만 둡니다. 날짜·작업 내역·경위는 별도의 이력 문서에 적고, 여기에는 규칙만 남기세요. 까닭이 필요하면 지난 일이 아니라 "…하기 때문"처럼 지금의 이유로 짧게 적으세요: "%s"' % past[0][:120]
    top = rule.get('limit') or LIMIT
    if kind == 'rule' and len(new) > top and len(new) > len(old):
        return '이 규칙 문서는 %d자로 상한 %d자를 넘습니다. 이 내용이 이 문서에 맞는지 먼저 보고, 맞지 않는 내용은 맞는 문서로 옮기거나 있는 줄과 합치세요. 꼭 늘려야 하면 사용자에게 물으세요.' % (len(new), top)
    return None


def why(rule):
    if rule['kind'] == 'ask':      # 이 글은 사용자가 본다
        return '먼저 묻기로 한 명령입니다. 내 규칙: "%s"' % rule['text']
    tail = {'bg': '방금 명령은 1분 넘게 걸렸습니다. 다시 돌리지는 말고, 다음부터 이런 명령은 run_in_background로 부르세요.',
            'ko': '방금 답을 같은 내용의 한국어로 다시 쓰세요.',
            'cut': '확인 명령과 커밋을 나눠, 종료 코드를 본 뒤 커밋하세요.'}.get(rule['kind'], '막힌 일을 다른 길로 돌아가지 말고, 꼭 필요하면 사용자에게 먼저 물으세요.')
    return '사용자의 규칙입니다: "%s" — %s' % (rule['text'], tail)


def hook(data, conf):
    """훅 입력 → (답, 막은 규칙) 또는 None"""
    for r in conf.get('rules') or []:
        try:
            got = one(r, data)
        except Exception:      # 규칙 하나가 깨져도 나머지는 지킨다
            continue
        if got:
            return got
    return None


def one(r, data):
    """규칙 하나에 대 본다 → (답, 막은 규칙) 또는 None"""
    ev, cwd = data.get('hook_event_name'), str(data.get('cwd') or '')
    if not inside(cwd, r.get('dirs')):
        return None
    if r['kind'] == 'place':
        if ev == 'UserPromptSubmit' and SAVE.search(typed(str(data.get('prompt') or ''))):
            return dict(hookSpecificOutput=dict(hookEventName=ev, additionalContext=PLACE)), dict(key='say|')
        no = misplaced(r, data.get('tool_name'), data.get('tool_input') or {}) if ev == 'PreToolUse' else None
        if no:
            return dict(hookSpecificOutput=dict(hookEventName=ev, permissionDecision='deny', permissionDecisionReason=no)), r
        return None
    if ev == 'PreToolUse' and broke(r, data.get('tool_name'), data.get('tool_input') or {}):
        return dict(hookSpecificOutput=dict(hookEventName='PreToolUse', permissionDecision='ask' if r['kind'] == 'ask' else 'deny', permissionDecisionReason=why(r))), r
    if ev == 'PostToolUse' and r['kind'] == 'bg' and data.get('tool_name') == 'Bash' and not (data.get('tool_input') or {}).get('run_in_background') and (data.get('duration_ms') or 0) > LONG * 1000:
        return dict(hookSpecificOutput=dict(hookEventName='PostToolUse', additionalContext=why(r))), r      # 미리는 알 수 없어, 어긴 바로 뒤에 알려 준다
    if ev == 'Stop' and r['kind'] == 'ko' and not data.get('stop_hook_active') and not_korean(str(data.get('last_assistant_message') or '')):
        return dict(decision='block', reason=why(r)), r
    return None


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(here, 'rules.json'), encoding='utf8') as fh:
            conf = json.load(fh)
        got = hook(json.load(sys.stdin), conf)
        if not got:
            return
        sys.stdout.write(json.dumps(got[0], ensure_ascii=False))
        sys.stdout.flush()
        log = os.path.join(here, 'log.jsonl')
        if not os.path.exists(log) or os.path.getsize(log) < LOG_MAX:
            with open(log, 'a', encoding='utf8') as fh:
                fh.write(json.dumps(dict(at=int(time.time()), key=got[1]['key'])) + '\n')
    except Exception:      # 막는 장치가 고장 나서 일을 멈추게 하지 않는다
        return


if __name__ == '__main__' and '--hook' in sys.argv:
    main()
