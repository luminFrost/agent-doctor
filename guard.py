#!/usr/bin/env python3
"""규칙을 어겼는지 판정한다. 세기(keep.py)와 막기(Claude Code 훅)가 같은 판정을 쓴다. 이 파일 하나로 돈다(다른 파일을 부르지 않음).
  훅으로 부를 때: python3 guard.py --hook   표준 입력으로 훅 입력을 받고, 막을 때만 답을 낸다. 어떤 오류든 막지 않고 조용히 끝난다.
  막을 규칙은 같은 폴더의 rules.json, 막은 때는 log.jsonl에 적는다(때와 규칙 열쇠만, 내용은 적지 않음)."""
import fnmatch
import json
import os
import re
import shlex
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


def cut_commit(cmd):
    """확인 출력을 파이프로 자른 채 && 로 커밋을 이었나"""
    ps = parts(cmd)
    for i, (s, ws) in enumerate(ps):
        if s != '&&' or not is_commit(ws):
            continue
        for j in range(i - 1, -1, -1):
            if ps[j][0] == '|' and ps[j][1][0] in CUTTERS:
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


def inside(cwd, dirs):
    return dirs is None or any(cwd == d or cwd.startswith(d.rstrip('/') + '/') for d in dirs)


def broke(rule, tool, inp):
    """이 도구 부르기가 규칙을 어기나(부르기 전에 알 수 있는 것만)"""
    k, what, cmd = rule['kind'], rule.get('what') or '', str(inp.get('command') or '')
    if tool in EDITS:
        return k == 'nofile' and touches(str(inp.get('file_path') or inp.get('notebook_path') or ''), what)
    if tool != 'Bash':
        return False
    return (k == 'nocmd' and uses(cmd, what)) or (k == 'cut' and cut_commit(cmd))


def why(rule):
    tail = {'bg': '방금 명령은 1분 넘게 걸렸습니다. 다시 돌리지는 말고, 다음부터 이런 명령은 run_in_background로 부르세요.',
            'ko': '방금 답을 같은 내용의 한국어로 다시 쓰세요.',
            'cut': '확인 명령과 커밋을 나눠, 종료 코드를 본 뒤 커밋하세요.'}.get(rule['kind'], '막힌 일을 다른 길로 돌아가지 말고, 꼭 필요하면 사용자에게 먼저 물으세요.')
    return '사용자의 규칙입니다: "%s" — %s' % (rule['text'], tail)


def hook(data, conf):
    """훅 입력 → (답, 막은 규칙) 또는 None"""
    ev, cwd = data.get('hook_event_name'), str(data.get('cwd') or '')
    for r in conf.get('rules') or []:
        if not inside(cwd, r.get('dirs')):
            continue
        if ev == 'PreToolUse' and broke(r, data.get('tool_name'), data.get('tool_input') or {}):
            return dict(hookSpecificOutput=dict(hookEventName='PreToolUse', permissionDecision='deny', permissionDecisionReason=why(r))), r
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
