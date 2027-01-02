#!/usr/bin/env python3
"""되풀이한 일: 대화 기록에서 사람이 시킨 일마다 돌린 명령의 차례와 부른 agent를 모아, 되풀이한 절차와 되풀이한 역할을 찾는다.
전체 구조(layout.py)가 부른다. 기록은 읽기만 하고 밖으로 보내지 않는다. 조건(몇 번, 며칠)은 layout_rules.json이 정한다."""
import glob
import hashlib
import json
import os
import re
from collections import Counter
from datetime import timedelta

import diagnose as D
import repeats as R

HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?(?:\n\s*\2(?=\s|$)|\Z)", re.S)
QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"|\'([^\']*)\'', re.S)
BEFORE = re.compile(r'\w+=\S*$')                                   # 명령 앞의 환경 변수
WRAP = {'time', 'nohup', 'exec', 'env', 'command', 'caffeinate', 'then', 'do', 'else', '!', '{', 'sudo'}
FILES = {'python': 1, 'python3': 1, 'node': 1, 'bash': 1, 'sh': 1, 'zsh': 1, 'ruby': 1, 'deno': 1, 'tsx': 1}
SCRIPT = re.compile(r'[\w./~@+-]*\.(?:py|sh|bash|[cm]?js|ts|rb)$')
VALUE = {'-C', '--prefix', '--cwd', '--dir', '-W', '-X'}      # 뒤에 값이 오는 옵션
STEPS = 20000          # 차례를 찾을 때 볼 갈래의 상한(같은 기록이면 늘 같은 답)
CALLS = 400            # 견줄 agent 호출의 상한(새것부터)
PLAIN_AGENT = (None, '', 'general-purpose', 'claude')


def words(cmd):
    """명령 글 → [토큰들]. 따옴표 안의 글은 명령으로 보지 않는다"""
    cmd = HEREDOC.sub(lambda m: m.group(3) + '\n', cmd)
    cmd = re.sub(r'(?m)^\s*#.*$', '', cmd).replace('\\\n', ' ')

    def bare(m):
        t = m.group(1) if m.group(1) is not None else m.group(2)
        return t if re.fullmatch(r'[\w./~@+:=-]+', t) else '\0'      # 띄어쓰기나 변수가 든 글은 모르는 값으로
    for part in re.split(r'&&|\|\||[;|&\n()]+', re.sub(r'\d?>&\d|&>', ' ', QUOTED.sub(bare, cmd))):
        t = part.split()
        while t and (t[0] in WRAP or BEFORE.match(t[0])):
            t = t[1:]
        if t[:1] == ['timeout']:
            t = t[2:]
        if t:
            yield t


def runs(cmd, cwd, run, home):
    """명령 글에서 (폴더, 이름, 종류). 종류: file 돌린 파일(이름은 절대 경로) · cmd 명령 · tree 새로 만든 작업 폴더. run: 이름으로 삼을 명령의 정규식. 폴더를 모르면 빼고, 없는 명령은 만들지 않는다"""
    at = cwd
    into = lambda d: None if '\0' in d or '$' in d else os.path.normpath(os.path.join(at or '/', home + d[1:] if d.startswith('~') else d)) if at or d.startswith(('/', '~')) else None
    for t in words(cmd):
        if t[0] == 'cd':
            at = into(t[1]) if len(t) > 1 and t[1] != '-' else None
            continue
        here, left, i = at, [t[0]], 1
        while i < len(t):
            if t[i] in ('-C', '--prefix', '--cwd', '--dir') and i + 1 < len(t):
                here = into(t[i + 1])
            if t[0] in FILES and t[i] == '-m':
                left = t[i + 1:i + 2]      # python -m pytest → pytest
                break
            if t[i] in VALUE:
                i += 2
                continue
            if not t[i].startswith('-'):
                left.append(t[i])
                if t[0] in FILES:
                    break      # 뒤는 그 파일에 넘기는 값
            elif t[0] in FILES and t[i] in ('-c', '-e', '-', '--check', '--version'):      # 파일을 돌린 것이 아니다
                left = []
                break
            i += 1
        if not left or not here:
            continue
        if left[:3] == ['git', 'worktree', 'add']:      # 나중에 지워도 어느 저장소의 작업 폴더였는지 알게
            to = next((into(x) for x in left[3:] if '/' in x and (x[0] in '/~.' or t[t.index(x) - 1] not in ('-b', '-B'))), None)
            if to:
                yield here, to, 'tree'
            continue
        f = left[1] if left[0] in FILES and len(left) > 1 else left[0] if '/' in left[0] else ''
        if f and SCRIPT.match(f):
            p = into(f)
            if p:
                yield (here if not f.startswith(('/', '~')) else os.path.dirname(p)), p, 'file'
            continue
        m = run.match(' '.join(left))
        if m:
            yield here, m.group(0).strip(), 'cmd'


def works(pdir, days, end, run, home):
    """사람이 시킨 일마다 dict(day, cwd, runs=[(폴더, 이름, 종류)], calls=[(기록이 든 폴더의 이름, 폴더, 이름, 시킨 글)]). 이어서 연 대화의 복사본은 한 번만"""
    out, start = {}, end - timedelta(days=days)
    for f in sorted(glob.glob(os.path.join(glob.escape(pdir), '*', '*.jsonl'))):
        cur = None
        try:
            if os.path.getmtime(f) < start.timestamp():
                continue
            fh = open(f, encoding='utf8', errors='replace')
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"tool_use"' not in line and '"user"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                m = e.get('message') if isinstance(e, dict) else None
                if not isinstance(m, dict) or e.get('isSidechain'):
                    continue
                if e.get('type') == 'user':
                    said, at = R.human(e) and R.clean(m.get('content')), D.parse_ts(e.get('timestamp'))
                    if said:
                        cur = dict(day=at.astimezone().date().isoformat(), cwd=str(e.get('cwd') or ''), runs=[], calls=[]) if at and start <= at <= end else None
                        if cur:
                            i = hashlib.sha1((e['timestamp'] + said).encode()).hexdigest()
                            out.setdefault(i, []).append(cur)
                    continue
                for b in m.get('content') or () if cur and e.get('type') == 'assistant' and isinstance(m.get('content'), list) else ():
                    a = b.get('input') if isinstance(b, dict) and b.get('type') == 'tool_use' else None
                    if not isinstance(a, dict):
                        continue
                    if b.get('name') == 'Bash':
                        cur['runs'] += [x for x in runs(str(a.get('command') or ''), str(e.get('cwd') or '') or None, run, home) if x not in cur['runs']]
                    elif b.get('name') in ('Agent', 'Task') and a.get('subagent_type') in PLAIN_AGENT:
                        cur['calls'].append((os.path.basename(os.path.dirname(f)), str(e.get('cwd') or ''), R.one_line(R.mask(str(a.get('description') or '')), 80), str(a.get('prompt') or '')))
    return [max(xs, key=lambda w: len(w['runs']) + len(w['calls'])) for xs in out.values()]


def chain(seqs, least, times, days, fit=lambda pat: True):
    """[(날, [명령…])]에서 같은 차례로 되풀이한 명령들. 아낄 몫(번 × 이어진 곳)이 가장 큰 것 하나, 같으면 긴 것: (명령들, 그 차례가 든 것의 번호) 또는 None. fit: 쓸 만한 차례인가"""
    best, left = [(0, 0), None], [STEPS]
    many = lambda at: len(at) >= times and len({seqs[i][0] for i, _ in at}) >= days

    def grow(pat, at):
        left[0] -= 1
        if left[0] < 0:
            return
        got = (len(at) * (len(pat) - 1), len(pat))
        if len(pat) >= least and got > best[0] and fit(pat):
            best[:] = [got, (pat, [i for i, _ in at])]
        nxt = {}
        for i, k in at:
            for j in range(k, len(seqs[i][1])):
                nxt.setdefault(seqs[i][1][j], []).append((i, j + 1))
        go = sorted((x for x in nxt.items() if many(x[1])), key=lambda x: (-len(x[1]), x[0]))
        if max([(len(a) * (len(pat) + n - 1), len(pat) + n) for n, (_, a) in enumerate(go, 1)], default=(0, 0)) <= best[0]:
            return      # 더 붙여도 지금 것보다 나을 수 없다
        for x, a in go:
            grow(pat + (x,), a)
    grow((), [(i, 0) for i in range(len(seqs))])
    return best[1]


def bits(t):
    t = re.sub(r'\s+', ' ', t)
    return {t[i:i + 6] for i in range(len(t) - 5)}


def common(names):
    """여러 이름에 함께 든 가장 흔하고 긴 낱말 묶음(두 낱말부터). 없으면 첫 이름과 "등". 몇 회차인지와 A·B 같은 구분은 뺀다"""
    def tidy(n):
        n = re.sub(r'\d+\s*(?:회차|차)\s|\([^)]*\)|\bround \d+|[,:·—]', ' ', n + ' ')
        return [w for w in n.split() if not re.fullmatch(r'[A-Z]?\d*|[①-⑳]?-?[가나다라마바사]?', w)]
    ws, c = [tidy(n) for n in names], Counter()
    for w in ws:
        c.update({' '.join(w[i:j]) for i in range(len(w)) for j in range(i + 2, len(w) + 1)} | ({w[0]} if len(w) == 1 else set()))
    top = max(c.items(), key=lambda x: (x[1], len(x[0]), x[0]), default=('', 0))
    return top[0] if 2 * top[1] > len(names) else (' '.join(ws[0]) or names[0]) + ' 등'


def roles(calls, times, days, chars, alike):
    """[(일 번호, 날, 이름, 시킨 글)]에서 시킨 글이나 이름이 같은 묶음 가운데 여러 일에서 부른 것: [dict(name, n, works, chars, names, texts)]"""
    calls, groups = [(*x, bits(x[3])) for x in calls[-CALLS:] if len(x[3]) >= chars], []
    for x in calls:
        hit = [g for g in groups if any(len(x[4] & y[4]) >= alike * min(len(x[4]), len(y[4])) for y in g)]
        groups = [g for g in groups if g not in hit] + [sum(hit, []) + [x]]
    named = {}
    for g in sorted(groups, key=len, reverse=True):
        n = common([x[2] for x in g])
        k = next((k for k in named if ' ' in n and ' ' in k and (n in k or k in n)), n)      # "원인 판정"과 "원인 판정자"
        named.setdefault(k, []).extend(g)
    out = [dict(name=k, n=len(g), works=len({x[0] for x in g}), days=len({x[1] for x in g}), chars=round(sum(len(x[3]) for x in g) / len(g), -1), names=list(dict.fromkeys(x[2] for x in g)), texts=[x[3] for x in g]) for k, g in named.items()]
    return sorted((g for g in out if g['works'] >= times and g['days'] >= days), key=lambda g: (-g['n'], g['name']))
