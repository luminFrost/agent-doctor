"""규칙 문서를 읽는 프로그램 찾기: 훅·시험·도구의 코드에서 이 프로젝트의 문서를 여는 줄과, 그 코드가 찾는 제목.
이름이 나온다고 읽는 것은 아니다: 주석, 안내 글, 쓰기, 있는지만 보는 것, 다른 폴더의 같은 이름은 뺀다. 코드는 돌리지 않고 글로만 본다."""
import os
import re

import diagnose as D
import docs as M

EXT = ('.js', '.cjs', '.mjs', '.jsx', '.ts', '.tsx', '.py', '.rb', '.sh', '.bash', '.zsh')
MAX = 400000                            # 이보다 큰 파일은 묶어 낸 것으로 보고 읽지 않는다
NEAR = 8                                # 반복문의 변수는 이만큼 아래까지만 따라간다
KINDS = ('hook', 'code', 'test')        # 앞의 것부터 보인다
NOTE = re.compile(r'\s*(?://|#|\*|/\*)')
OPEN = re.compile(r'\bread\w*\s*\(|\.read_text\b|(?<![\w.])open\s*\((?![^\n]*,\s*(?:mode\s*=\s*)?[\'"][wax])', re.I)
SHELL = re.compile(r'(?:^|[\s;|&(`"\'])(?:cat|grep|rg|sed|awk|head|tail)\s[^|;&\n]*$|<\s*[\'"]?(?:\S*/)?$')
HERE = re.compile(r'root|repo|proj|cwd|top|here|dirname|base|workspace', re.I)
AWAY = re.compile(r'home|expanduser|tmp|temp', re.I)
NAME = re.compile(r'^\s*(?:export\s+)?(?:const\s+|let\s+|var\s+)?([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=(?!=)')
LOOP = re.compile(r'\bfor\s*\(?\s*(?:const\s+|let\s+|var\s+)?([A-Za-z_$][\w$]*)\s+(?:of|in)\b')


def commands(path):
    """설정 파일에 이어진 훅의 명령들"""
    s = D.load_json(path)
    h = s.get('hooks') if isinstance(s, dict) else None
    return [x['command'] for gs in (h.values() if isinstance(h, dict) else ()) if isinstance(gs, list) for g in gs if isinstance(g, dict) and isinstance(g.get('hooks'), list)
            for x in g['hooks'] if isinstance(x, dict) and isinstance(x.get('command'), str)]


def names(line, rel):
    """이 줄이 이 프로젝트의 그 문서를 따옴표 안에 통째로 적었나. 'docs', 'a.md'처럼 나눠 적은 것도 본다"""
    parts = r'[\'"]\s*[,/]\s*[\'"]'.join(re.escape(x) for x in rel.split('/'))
    for m in re.finditer(r'[\'"](?:\./)?(?:%s|%s)[\'"]' % (re.escape(rel), parts), line):
        before = line[:m.start()].rstrip()
        if before.count('"' if m.group(0)[0] == "'" else "'") % 2:
            continue      # 다른 글 속에 적힌 예
        up = re.search(r'([\w$.()]+)\s*(?:,|/)$', before)      # join(ROOT, 'x')·ROOT / 'x'의 앞부분
        if before.endswith((',', '/')) and before.rfind('[') <= before.rfind('(') and not (up and HERE.search(up.group(1)) and not AWAY.search(up.group(1))):
            continue
        return True
    return False


def opened(line, name):
    """이 줄이 그 변수를 여나: open(변수)·변수.read_text()·변수.map((f) => read(f))"""
    at = r'(?<![\w$])%s(?![\w$])' % re.escape(name)
    if NOTE.match(line):
        return False
    m = OPEN.search(line)
    inside = ''      # 여는 괄호 안의 글
    if m and m.group(0).endswith('('):
        deep, k = 1, m.end()
        while k < len(line) and deep:
            deep += {'(': 1, ')': -1}.get(line[k], 0)
            k += 1
        inside = line[m.end():k]
    return bool(m and (re.search(at, inside) or re.search(at + r'\s*\.(?:read\w*|open)\b', line) or re.search(at + r'\s*\.(?:map|flatMap|forEach|filter|every|some|find)\(', line[:m.start()])))


def used_later(lines, i, name, loop):
    """i번째 줄에서 만든 변수를 다른 줄에서 여나. 목록이면 그것을 도는 반복문의 변수까지"""
    for j, x in enumerate(lines):
        if j == i or loop and not i < j <= i + NEAR:
            continue
        if opened(x, name):
            return True
        m = None if loop or NOTE.match(x) else LOOP.search(x)
        if m and re.match(r'\s*%s(?![\w$])' % re.escape(name), x[m.end():]) and (opened(x[m.end():], m.group(1)) or used_later(lines, j, m.group(1), True)):
            return True
    return False


def reads(lines, rel, shell):
    """그 문서를 여는 첫 줄의 번호. 없으면 0"""
    for i, t in enumerate(lines):
        if rel.rsplit('/', 1)[-1] not in t or NOTE.match(t):
            continue
        if shell:
            if any(SHELL.search(t[:m.start()]) for m in re.finditer(r'(?<![\w.-])%s(?![\w/-])' % re.escape(rel), t)):
                return i + 1
            continue
        if not names(t, rel):
            continue
        if OPEN.search(t):
            return i + 1
        loop, name = LOOP.search(t), NAME.match(t)
        used = loop or name
        if used:
            if used_later(lines, i, used.group(1), bool(loop)):
                return i + 1
    return 0


def heads(text, code):
    """그 문서의 제목 가운데 코드가 # 표시와 함께 찾는 것"""
    out = []
    for t in M.plain(text):
        m = re.match(r'#{1,6}\s+(.+?)\s*#*$', t)
        if m and m.group(1) not in out and re.search(r'#(?:\{[\d,]+\})?[+*]?(?:\\s[+*]?|\s)*%s' % re.escape(m.group(1)), code):
            out.append(m.group(1))
    return out


def find(d, files, docs):
    """d: 프로젝트 폴더, files: 그 안의 파일(상대 경로), docs: 볼 문서(상대 경로)"""
    sets = ('.claude/settings.json', '.claude/settings.local.json')
    cmds = [(f, c) for f in sets for c in commands(os.path.join(d, f))]
    texts = {x: M.read(os.path.join(d, x)) for x in docs}
    out = []

    def add(doc, by, n, kind, code):
        out.append(dict(doc=doc, path=os.path.join(d, doc), by=by, n=n, kind=kind, heads=heads(texts[doc], code)))
    for doc in docs:
        by = next((f for f, c in cmds if reads([c], doc, True)), None)
        if by:
            add(doc, by, 0, 'hook', '\n'.join(c for f, c in cmds if f == by))
    for f in files:
        p = os.path.join(d, f)
        if not f.endswith(EXT) or not os.path.isfile(p) or os.path.getsize(p) > MAX:
            continue
        text = M.read(p)
        if '.md' not in text:
            continue
        lines = text.split('\n')
        kind = 'hook' if any(re.search(r'(?<![\w.-])%s(?![\w.-])' % re.escape(f), c) for _, c in cmds) else 'test' if re.search(r'(?:^|/)(?:tests?|spec|__tests__|e2e)/|[._-](?:test|spec)\.\w+$|(?:^|/)test_', f) else 'code'
        for doc in docs:
            if doc.rsplit('/', 1)[-1] not in text:      # 이름이 없는 파일은 줄마다 보지 않는다
                continue
            n = reads(lines, doc, f.endswith(('.sh', '.bash', '.zsh')))
            if n:
                add(doc, f, n, kind, '\n'.join(t for t in lines if not NOTE.match(t)))
    return sorted(out, key=lambda x: (KINDS.index(x['kind']), x['by'], x['doc']))
