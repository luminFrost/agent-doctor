"""문서가 한 말이 실제와 맞는지 견주기: 문서 ↔ 그것을 읽는 코드, 가리키는 파일, git, 스스로 적은 상한.
글의 뜻은 짐작하지 않는다. 양쪽을 모두 확인할 수 있는 것만 말하고, 줄마다 어느 파일의 몇 번째 줄인지 함께 낸다.
찾는 법마다 (프로젝트, 기준) → [dict(path, lines=[(파일, 줄, 글)], note, sure)]. 코드는 돌리지 않고 글로만 본다."""
import os
import re
import signal
import threading
from collections import Counter

import docs as M
import readers as W

DAY = re.compile(r'20\d\d-\d\d-\d\d')
ENTRY = re.compile(r'([-*]|#{2,4})\s+(?:\*\*[^*]{0,12}\*\*:?\s*)?20\d\d-\d\d-\d\d')      # 날짜로 시작하는 기록 한 줄
LIMIT = re.compile(r'(?:항목|기록)[^.\d`]{0,12}(\d+)\s*개를?\s*(?:넘|초과)|(?:more than|over)\s+(\d+)\s+(?:entries|items)', re.I)
BLANK = re.compile(r'\s*[-*+]\s*')
UNPICKED = re.compile(r'\s*[-*+]\s*[^:`]{1,12}:\s*[^\s/]{1,8}(?: [^\s/]{1,6})? / [^\s/]{1,8}(?: [^\s/]{1,6})?\s*')      # 구분: 이것 / 저것
SAMPLE = re.compile(r'(?:^|/)(?:defaults?|templates?|examples?|fixtures|starter)/')
WAIT = re.compile(r'병합(?:을|의)?[^.\n]{0,6}(?:대기|기다)(?!였|했)|열려 있(?!었)|\b(?:waiting|awaiting|pending)\b', re.I)
MERGED = re.compile(r'\(#(\d+)\)\s*$|^Merge pull request #(\d+)\b')
MD = re.compile(r'[\'"]((?:\./)?[\w./가-힣-]+\.md)[\'"]')
EXISTS = re.compile(r'exists|isfile|is_file|access\w*\(', re.I)
PY = re.compile(r'\b(?:re\.)?(?:compile|match|search|findall|finditer|fullmatch)\(\s*((?:r?"(?:\\.|[^"\\\n])*"\s*|r?\'(?:\\.|[^\'\\\n])*\'\s*)+)')
JS = re.compile(r'(?<![\w)\]/*])/((?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])*)/[gimsuy]*')
NESTED = re.compile(r'[+*}]\)(?:[+*]|\{\d+,)')      # 겹친 되풀이는 끝나지 않을 수 있다
FEW = 3                                 # 이만큼은 읽고 이만큼은 놓쳐야 말한다
PART = .1
TAILS = 30                              # 놓친 까닭을 볼 줄
SHOW = 3                                # 놓친 줄의 예
WAIT_S = .5                             # 식 하나에 쓰는 시간


class Slow(Exception):
    pass


def timed(f):
    """남의 코드에서 꺼낸 식은 끝나지 않을 수 있어 시간을 잰다. 못 재는 곳(다른 실)에서는 돌리지 않는다"""
    if threading.current_thread() is not threading.main_thread() or not hasattr(signal, 'setitimer'):
        return None

    def stop(*_):
        raise Slow
    was = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, WAIT_S)
    try:
        return f()
    except (Slow, RecursionError):
        return None
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, was)


def patterns(text, py):
    """코드 속 정규식 가운데 줄머리부터 날짜를 읽는 것 [(줄 번호, 식)]"""
    out = []
    for m in (PY if py else JS).finditer(text):
        src = ''.join(a or b for a, b in re.findall(r'r?"((?:\\.|[^"\\\n])*)"|r?\'((?:\\.|[^\'\\\n])*)\'', m.group(1))) if py else m.group(1)
        if not src.startswith('^') or not re.search(r'\\d|\[0-9\]', src) or NESTED.search(src):
            continue
        try:
            out.append((text[:m.start()].count('\n') + 1, src, re.compile(re.sub(r'\(\?<([A-Za-z]\w*)>', r'(?P<\1>', src), re.I)))
        except (re.error, OverflowError):
            pass
    return out


def tail(rs, t):
    """이 식들 가운데 하나가 줄의 앞부분만이면 받을 때, 그 뒤에 더 붙은 글"""
    return next((t[k:] for r in rs for k in range(len(t) - 1, 11, -1) if t[k:].strip() and r.search(t[:k])), None)


def front(line):
    """줄 앞머리의 꼴: 같은 자리에 적은 기록끼리 묶는다"""
    m = ENTRY.match(line)
    return m.group(1) if m else ''


def rules(p):
    return [x for x in p['docs'] if x['role'] in M.RULES and not SAMPLE.search(p['rel'](x['path']))] if p['dir'] else []


def states(p):
    return [os.path.join(p['dir'], f) for f in p['art'].get('state', ()) if not SAMPLE.search(f)] if p['dir'] else []


def half_read(p, rule, git):
    """문서를 여는 코드의 식이 같은 꼴의 기록 가운데 일부만 읽음"""
    out, docs = [], {}
    for f in p['files'] if p['dir'] else ():
        at = os.path.join(p['dir'], f)
        if not f.endswith(W.EXT[:7]) or re.search(r'(?:^|/)(?:tests?|spec|__tests__|e2e|vendor)/|[._-](?:test|spec)\.\w+$|(?:^|/)test_', f) or not os.path.isfile(at) or os.path.getsize(at) > W.MAX:
            continue
        text = M.read(at)
        if '.md' not in text:
            continue
        lines = text.split('\n')
        mine = [d for d in p['told'] if os.path.basename(d) in text and W.reads(lines, d, False)]
        rx = patterns(text, f.endswith('.py')) if mine else []
        if not rx:
            continue
        for d in mine:
            if d not in docs:
                docs[d] = [(n, t) for n, t in enumerate(M.plain(M.read(os.path.join(p['dir'], d))), 1) if front(t)]
        got = [(n, src, {d: timed(lambda: {k for k, t in docs[d] if r.search(t)}) for d in mine}) for n, src, r in rx]
        best = {n: max(mine, key=lambda d: len(hit[d] or ())) for n, _, hit in got}      # 식마다 가장 잘 맞는 문서 하나에만 맞댄다
        for d in mine:
            read = [(len(hit[d]), n, hit[d]) for n, _, hit in got if hit[d] and best[n] == d]
            if not read or any(hit[d] is None for _, _, hit in got):
                continue      # 다 재지 못했으면 말하지 않는다
            seen = set().union(*(h for _, _, h in read))
            kinds = {front(t) for n, t in docs[d] if n in seen}
            lost = [(n, t) for n, t in docs[d] if n not in seen and front(t) in kinds]
            if len(seen) >= FEW and len(lost) >= FEW and len(lost) >= PART * (len(lost) + len(seen)):
                n, mine_rx = max(read)[1], [r for k, _, r in rx if best[k] == d]
                more = [x for x in timed(lambda: [tail(mine_rx, t) for _, t in lost[:TAILS]]) or () if x]
                why = '놓친 %d개 가운데 %s%d개는 코드의 식이 끝나는 자리 뒤에 글이 더 있음. 예: “%s”' % (len(lost), '앞의 %d개를 보니 ' % TAILS if len(lost) > TAILS else '', len(more), more[0].strip()) if 2 * len(more) >= min(len(lost), TAILS) else ''
                out.append(dict(path=os.path.join(p['dir'], d), lines=[(os.path.join(p['dir'], d), k, t) for k, t in lost[:SHOW]] + [(at, n, lines[n - 1].strip())],
                                note='날짜로 시작하는 기록 %d개 가운데 %d개만 읽고 %d개를 놓침' % (len(seen) + len(lost), len(seen), len(lost)), seed=[d, f], cause=why))
    return out


def hook_doc(p, rule, git):
    """걸린 훅이 여는 문서가 없음. git이 무시하는 것은 돌 때 만드는 것일 수 있어 뺀다"""
    if not p['dir']:
        return []
    cmds, out = [c for f in ('.claude/settings.json', '.claude/settings.local.json') for c in W.commands(os.path.join(p['dir'], f))], []
    for f in p['files']:
        at = os.path.join(p['dir'], f)
        if not f.endswith(W.EXT) or not any(re.search(r'(?<![\w.-])%s(?![\w.-])' % re.escape(f), c) for c in cmds) or not os.path.isfile(at) or os.path.getsize(at) > W.MAX:
            continue
        text = M.read(at)
        lines, gone, when, cut = text.split('\n'), [], [], []
        for d in sorted(set(MD.findall(text))):
            rel = d[2:] if d.startswith('./') else d
            if rel.startswith(('/', '..')) or any(os.path.exists(os.path.join(b, rel)) for b in (*p['every'], os.path.dirname(at))):
                continue
            n = W.reads(lines, rel, f.endswith(('.sh', '.bash', '.zsh')))
            if not n or any(EXISTS.search(t) and rel.rsplit('/', 1)[-1] in t for t in lines) or git(p['dir'], 'check-ignore', '--', rel):
                continue
            day = (git(p['dir'], 'log', '-1', '--diff-filter=D', '--format=%cs', '--', rel) or '').strip()
            gone.append((at, n, lines[n - 1].strip()))
            cut += ['문서를 %s에 지웠는데 훅은 그대로임' % day] if day else []
            when.append('%s: %s' % (rel, '%s에 지움' % day if day else '이 폴더에 없음'))
        if gone:
            out.append(dict(path=at, lines=gone, note=', '.join(when), cause=', '.join(dict.fromkeys(cut))))
    return out


def lone_copy(p, rule, git):
    """규칙이 가리키는 문서를 git이 무시하는데 다른 작업 폴더에만 있음: 그 폴더를 지우면 사라진다"""
    import agent_doctor as A
    here = {os.path.realpath(p['dir'])} if p['dir'] else set()
    trees = [d for d in re.findall(r'(?m)^worktree (.+)$', git(p['dir'], 'worktree', 'list', '--porcelain') or '') if os.path.realpath(d) not in here] if p['dir'] else []
    out = []
    for x in rules(p) if trees else ():
        got, where, want = [], [], []
        for n, t in enumerate(M.plain(M.read(x['path'])), 1):
            for m in re.finditer(A.PATH_RE, t):
                f = m.group(1)[2:] if m.group(1).startswith('./') else m.group(1)
                if f.startswith(('/', '~', '..')) or '...' in f or re.search(A.PLACEHOLDER_RE, f) or any(os.path.exists(os.path.join(b, f)) for b in (p['dir'], os.path.dirname(x['path']))):
                    continue
                at = [d for d in trees if os.path.isfile(os.path.join(d, f))]
                if at and git(p['dir'], 'log', '-1', '--all', '--format=%h', '--', f) == '' and all(git(d, 'check-ignore', '--', f) for d in at):      # 무시하지 않는 것은 아직 커밋하지 않았을 뿐이다
                    got.append((x['path'], n, t.strip()))
                    where += ['%s/%s' % (d, f) for d in at]
                    want.append(os.path.join(p['dir'], f))
        if got:
            out.append(dict(path=x['path'], lines=list(dict.fromkeys(got)), note='git에 올리지 않는 문서인데 여기에만 있음: ' + ', '.join(dict.fromkeys(where)), cause='git이 무시하는 문서라 작업 폴더를 새로 만들어도 따라오지 않음', want=want))
    return out


def over_limit(p, rule, git):
    """문서가 스스로 적은 개수 상한을 넘음. 다른 문서의 상한을 말하는 줄은 뺀다"""
    out = []
    for f in dict.fromkeys([x['path'] for x in rules(p)] + states(p)):
        lines = M.plain(M.read(f))
        n = max(Counter(front(t) for t in lines if front(t)).values(), default=0)
        got = []
        for k, t in enumerate(lines, 1):
            m = LIMIT.search(t)
            if m and not re.search(r'\.md', t[:m.start()]) and n > int(m.group(1) or m.group(2)):
                got.append((f, k, t.strip()))
        if got:
            out.append(dict(path=f, lines=got, note='지금 %d개' % n))
    return out


def blank_form(p, rule, git):
    """틀을 가져와 다 채우지 않음: 빈 항목이나 고르지 않은 보기가 둘 이상이고 빈 항목이 하나는 있음"""
    out = []
    for x in rules(p):
        lines = M.plain(M.read(x['path']))
        empty = [(n, t) for n, t in enumerate(lines, 1) if BLANK.fullmatch(t) and not re.match(r'\s+\S', lines[n] if n < len(lines) else '')]
        both = sorted(empty + [(n, t) for n, t in enumerate(lines, 1) if UNPICKED.fullmatch(t)]) if empty else []
        if len(both) >= rule['least']:
            head = lambda n: next((re.sub(r'^#+\s*', '', lines[i]) for i in range(n - 2, -1, -1) if lines[i].startswith('#')), '')
            out.append(dict(path=x['path'], lines=[(x['path'], n, t.strip() if (n, t) not in empty else '“%s”의 빈 항목' % head(n)) for n, t in both], note=''))
    return out


def merged_pr(p, rule, git):
    """상태 문서가 병합 대기라고 적은 PR이 git에는 이미 병합됨"""
    docs = states(p)
    done = {a or b for s in (git(p['dir'], 'log', '--format=%s', '-1000') or '').split('\n') for a, b in MERGED.findall(s)} if docs else set()
    out = []
    for f in docs if done else ():
        got, nums = [], []
        for n, t in enumerate(M.plain(M.read(f)), 1):
            for m in re.finditer(r'\bPR\s*#(\d+)', t):
                rest = re.split(r'PR\s*#\d', t[m.end():m.end() + 60])[0]
                if m.group(1) in done and WAIT.search(rest):
                    got.append((f, n, t.strip()))
                    nums.append('#' + m.group(1))
        if got:
            out.append(dict(path=f, lines=list(dict.fromkeys(got)), note='이미 병합됨: ' + ', '.join(dict.fromkeys(nums)), cause='병합한 뒤 이 줄을 고치지 않음'))
    return out


FIND = dict(half_read=half_read, hook_doc=hook_doc, lone_copy=lone_copy, over_limit=over_limit, blank_form=blank_form, merged_pr=merged_pr)
