#!/usr/bin/env python3
"""문서 관리: 규칙·skill·agent·hook 파일마다 역할(어디까지 적용되나)을 정하고, 그 역할에 맞지 않는 내용을 찾는다. 정리하기 전 사본을 남기고, 정리한 뒤 사라진 내용을 찾는다.
파일은 읽기만 한다. 뜻을 봐야 아는 판정은 하지 않는다(Claude Code에 맡긴다)."""
import argparse
import glob
import hashlib
import heapq
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timezone

import diagnose as D
import guard as U
import repeats as R

FORMAT = 1
HOPS = 4                # @로 이어 읽는 깊이(Claude Code와 같음)
SKILL_LINES = 500       # skill·agent·hook이 이보다 길면 길다고 말한다(줄)
COPIES = 5              # 남겨 둘 사본 묶음 수
MD_MAX = 3000           # 옮긴 내용을 찾을 때 한 프로젝트에서 읽는 md 수
MD_BIG = 2000000        # 이보다 큰 md는 읽지 않는다(바이트)
SKIP = {'node_modules', '.git', 'dist', 'build', 'target', 'vendor', '.venv', 'venv', '.next', '.trash', 'synced'}
RULES = ('global', 'project', 'task')      # 규칙 문서: 상한을 두는 것
PICKS = ('global', 'project', 'task', 'note')      # 읽히지 않는 문서에 사용자가 정할 수 있는 역할
HOOK_EXT = ('.py', '.sh', '.js', '.mjs', '.cjs', '.ts')
RULE_NAME = re.compile(r'claude|agents|rules?(?:[-_.]|$)|규칙', re.I)
MARK = re.compile(r'^\s*(?:>\s*)*(?:[-*+]\s+|\d+[.)]\s+)?')
NEAR = 0.4             # 찾지 못한 줄의 낱말이 이만큼(드문 낱말일수록 무겁게) 든 줄은 말을 바꾼 것일 수 있다
LOOK = 20              # 자세히 견줄 후보 줄 수
MUST = re.compile(r'금지|말 것|않는다|않습니다|하지 마|마라|말고|반드시|절대|필수|꼭 |항상|언제나|먼저 묻|never|must|always|do not|don\'t', re.I)      # 사라지면 바로 알릴 센 규칙
IMPORT = re.compile(r'(?:^|(?<=\s))@((?:[^\s`\\]|\\ )+)')


def read(p):
    try:
        if os.path.getsize(p) > MD_BIG:
            return ''
        with open(p, encoding='utf8', errors='replace') as fh:
            return fh.read()
    except OSError:
        return ''


def repo(d):
    """작업 폴더가 든 저장소. 같은 저장소의 다른 작업 폴더(worktree)는 하나로 본다"""
    x = d
    while True:
        g = os.path.join(x, '.git')
        if os.path.isdir(g):
            return os.path.realpath(x)
        if os.path.isfile(g):
            m = re.match(r'gitdir:\s*(.+?)/\.git/worktrees/', read(g))
            return os.path.realpath(m.group(1)) if m else os.path.realpath(x)
        up = os.path.dirname(x)
        if up == x:
            return os.path.realpath(d)
        x = up


def imports(path):
    """이 문서가 @로 이어 읽는 파일. 코드와 주석 속은 아니다"""
    t = re.sub(r'<!--.*?(?:-->|\Z)|```.*?(?:```|\Z)|`[^`\n]*`', ' ', read(path), flags=re.S)
    out = []
    for m in IMPORT.finditer(t):
        p = os.path.expanduser(m.group(1).replace('\\ ', ' '))
        p = os.path.normpath(os.path.join(os.path.dirname(path), p))
        if os.path.isfile(p):
            out.append(p)
    return out


def find_docs(config, cwds, roles=None):
    """[dict(path, role, dir, why)]. dir: 적용되는 작업 폴더(모든 프로젝트면 None)"""
    out, seen = [], set()

    def add(p, role, d, why):
        r = os.path.realpath(p)
        if r in seen or not os.path.isfile(p):
            return False
        seen.add(r)
        out.append(dict(path=p, role=role, dir=d, why=why))
        return True
    for p, c in R.rule_paths(config, cwds):
        head = re.match(r'---\n(.*?)\n---', read(p), re.S)
        part = '/rules/' in p.replace(os.sep, '/') and head and re.search(r'(?m)^paths\s*:', head.group(1))
        add(p, 'task' if part else 'project' if c else 'global', c, 'paths' if part else 'place')
    for c in cwds:
        if not any(os.path.isfile(os.path.join(c, *x)) for x in (('CLAUDE.md',), ('.claude', 'CLAUDE.md'))):
            add(os.path.join(c, 'AGENTS.md'), 'project', c, 'place')
    todo = [(x, 0) for x in out]
    while todo:
        x, n = todo.pop(0)
        for p in imports(x['path']) if n < HOPS else ():
            if add(p, x['role'], x['dir'], 'import'):
                todo.append((out[-1], n + 1))
    for base, c in [(config, None)] + [(os.path.join(c, '.claude'), c) for c in cwds]:
        g = lambda *a: sorted(glob.glob(os.path.join(glob.escape(base), *a), recursive=True))
        for p in g('skills', '*', '**', '*.md'):
            if not SKIP & set(os.path.relpath(p, base).split(os.sep)):
                add(p, 'skill', c, 'place')
        for k, role in (('agents', 'agent'), ('commands', 'command')):
            for p in g(k, '**', '*.md'):
                add(p, role, c, 'place')
        for p in g('hooks', '**', '*'):
            if p.endswith(HOOK_EXT) and not SKIP & set(os.path.relpath(p, base).split(os.sep)):
                add(p, 'hook', c, 'place')
    for c in cwds:       # 규칙처럼 보이는데 Claude가 저절로 읽지 않는 것
        for p in sorted(glob.glob(os.path.join(glob.escape(c), '*.md')) + glob.glob(os.path.join(glob.escape(c), '.claude', '*.md'))):
            if RULE_NAME.search(os.path.basename(p)[:-3]) and os.path.basename(p) != 'AGENTS.md' and add(p, 'loose', c, 'unread'):
                out[-1]['pick'] = (roles or {}).get(p)
    return out


def lines_of(x):
    """내용 줄 (번호, 글)"""
    if x['role'] == 'hook':
        return [(n, m.group(1).strip()) for n, t in enumerate(read(x['path']).split('\n'), 1) for m in [re.match(r'\s*(?:#(?!!)|//)\s*(.+)', t)] if m]
    return text_lines(read(x['path']))


# 다른 프로그램이 쓰는 문서라고 스스로 적은 말. 고쳐도 되돌아가므로 그 안의 글은 옮기거나 지우라고 하지 않는다
OWNED = [re.compile(x, re.I | re.M) for x in (
    r'\b(?:writes|generates|overwrites|regenerates)\s+this\s+file\b',
    r'\bthis\s+file\s+(?:is|was)\s+(?:auto[- ]?(?:matically\s+)?)?(?:generated|overwritten)\b',
    r'^(?![ \t]*(?:[-*+]|\d+[.)])\s).*\bgenerated\b.*\bdo\s+not\s+edit\b',
    r'이 (?:파일|문서)(?:은|는) [^.\n]{0,40}(?:자동으로 (?:만듭|만든다|만들어|생성)|자동 생성(?:됩|된 (?:파일|문서)))')]


def owned(t):
    t = re.sub(r'^[ \t]*```.*?(?:^[ \t]*```|\Z)', '', t, flags=re.S | re.M)
    return any(x.search(t) for x in OWNED)


def plain(t):
    """코드·주석·머리말을 지운 줄. 줄 번호는 그대로"""
    blank = lambda m: re.sub(r'[^\n]', '', m.group(0))
    return re.sub(r'<!--.*?(?:-->|\Z)|^[ \t]*```.*?(?:^[ \t]*```|\Z)', blank, re.sub(r'\A---\n.*?\n---(?=\n|\Z)', blank, t, flags=re.S), flags=re.S | re.M).split('\n')


def text_lines(t, table=False):
    """제목·코드·주석·머리말을 뺀 모든 줄(목록이 아닌 글도). table: 표의 줄도"""
    out = []
    for n, line in enumerate(plain(t), 1):
        s = MARK.sub('', line).strip()
        if len(re.sub(r'\W', '', s)) >= 6 and not s.startswith(('#', '@') if table else ('#', '|', '@')):
            out.append((n, R.one_line(R.mask(s), 4 * R.RULE_MAX)))
    return out


def side_lines(lines):
    """표와 제목에 든 이력 (번호, 글). 표는 이력이 든 칸만"""
    for n, line in enumerate(lines, 1):
        s = re.sub(r'^\s*(?:>\s*)*', '', line).strip()
        if s.startswith(('|', '#')) and U.is_history(s):
            yield n, R.mask(' · '.join(c for c in U.cells(s) if U.is_history(c)) if s[0] == '|' else s.lstrip('# '))


def behind(docs):
    """받아 온 기록(git)보다 뒤처진 폴더 가운데, 새 커밋에서 규칙·skill 같은 문서가 바뀐 곳 [(폴더, 커밋 수, 문서들)]. 인터넷에 묻지 않는다"""
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0')
    out = []
    for d in sorted({x['dir'] for x in docs if x['dir']}):
        def git(*a):
            return subprocess.run(['git', '-C', d, *a], capture_output=True, text=True, timeout=U.GIT_WAIT, env=env, check=True).stdout
        try:
            n = int(git('rev-list', '--count', 'HEAD..@{u}'))
            new = {os.path.join(d, p) for p in git('diff', '--name-only', '--no-ext-diff', '-z', '--relative', 'HEAD...@{u}').split('\0') if p} if n else set()
        except (OSError, ValueError, subprocess.SubprocessError):      # git이 아니거나 이어진 곳이 없다
            continue
        old = [x['path'] for x in docs if x['dir'] == d and x['path'] in new]
        if old:
            out.append((d, n, old))
    return out


def sentences(lines, n):
    """n번째 줄이 든 문장들 [(몇 번째 문장, 글)]. 여러 줄로 나뉜 글은 잇고, 괄호 속에서는 끊지 않는다"""
    stop = lambda s: not s or s.startswith(('#', '|', '@'))
    body = lambda i: re.sub(r'^\s*(?:>\s*)*', '', lines[i]).strip()
    item = lambda i: re.match(r'(?:[-*+]|\d+[.)])\s', body(i))
    a = b = n - 1
    while a > 0 and not item(a) and not stop(body(a - 1)):
        a -= 1
    while b + 1 < len(lines) and not stop(body(b + 1)) and not item(b + 1):
        b += 1
    text, spot = '', (0, 0)
    for i in range(a, b + 1):
        s = MARK.sub('', lines[i]).strip()
        text += ' ' * bool(text)
        if i == n - 1:
            spot = (len(text), len(text) + len(s))
        text += s
    out, at = [], 0
    for e in [m.end() for m in re.finditer(r'[.!?]["\'”’]*\**\s+', text)] + [len(text)]:
        s = text[at:e]
        if e < len(text) and s.count('(') > s.count(')'):
            continue
        if at < spot[1] and e > spot[0]:
            out.append(((a, at), s.strip()))
        at = e
    return out


def judge(docs, skip=()):
    """(문서마다 역할에 맞지 않는 줄, 여러 프로젝트에 같은 규칙). hist 이력 · both 전역에도 있음 · down 한 프로젝트 이야기"""
    skip = {*skip, *(x['path'] for x in docs if owned(read(x['path'])))}
    rows = [(x, n, t, R.norm(t)) for x in docs for n, t in lines_of(x)]
    top = {k for x, _, _, k in rows if x['role'] == 'global' and len(k) >= R.NEAR_MIN}
    repos, names = {}, {}
    for d in {x['dir'] for x in docs if x['dir']}:
        repos[d] = repo(d)
        for p in {d, repos[d]}:
            names[p] = os.path.basename(p)
    where = defaultdict(set)
    for x, _, t, k in rows:
        if x['role'] == 'project' and x['path'] not in skip and len(k) >= R.NEAR_MIN and '`' not in t:
            where[k].add(repos[x['dir']])
    bad, same, seen, raw = defaultdict(list), {}, set(), {}
    for x, n, t, k in rows:
        why, more = None, ''
        if x['path'] in skip:
            continue
        if U.is_history(t):
            why = 'hist'
            if x['role'] != 'hook':      # 줄이 문장 가운데서 끊겼으면 문장으로 보이고, 같은 문장은 한 번만
                if x['path'] not in raw:
                    raw[x['path']] = plain(read(x['path']))
                got = [s for s in sentences(raw[x['path']], n) if U.is_history(s[1])]
                if got:
                    if all((x['path'], s[0]) in seen for s in got):
                        continue
                    seen.update((x['path'], s[0]) for s in got)
                    t = R.mask(' '.join(s[1] for s in got))
        elif x['role'] == 'global':
            hit = next((nm for p, nm in sorted(names.items()) if p in t or p.replace(os.path.expanduser('~'), '~', 1) in t or len(nm) >= 4 and re.search(r'(?<![\w-])%s(?![\w-])' % re.escape(nm), t)), None)
            why, more = ('down', hit) if hit else (None, '')
        elif x['role'] in ('project', 'task'):
            if k in top:
                why = 'both'
            elif len(where.get(k, ())) > 1:
                key = 'same|' + hashlib.sha1(k.encode()).hexdigest()[:10]
                same.setdefault(key, dict(key=key, text=R.one_line(t, R.RULE_MAX), more=', '.join(sorted(os.path.basename(p) for p in where[k])), at=[], skip=key in skip))['at'].append(dict(path=x['path'], line=n))
        if why:
            bad[x['path']].append(dict(why=why, line=n, text=R.one_line(t, 2 * R.RULE_MAX), more=more))
    for x in docs:
        if x['role'] != 'hook' and x['path'] not in skip:
            got = [dict(why='hist', line=n, text=R.one_line(t, 2 * R.RULE_MAX), more='') for n, t in side_lines(raw.get(x['path']) or plain(read(x['path'])))]
            if got:
                bad[x['path']] = sorted(bad[x['path']] + got, key=lambda b: b['line'])
    return bad, list(same.values())


def view(store, config, cwds, limit, now):
    docs = find_docs(config, cwds, store['roles'])
    late = behind(docs)
    old = {p for _, _, ps in late for p in ps}
    (bad, same), out = judge(docs, [*store['skip'], *old]), []
    for x in docs:
        t = read(x['path'])
        n, ch = t.count('\n') + (not t.endswith('\n') and bool(t)), len(t)
        out.append(dict(x, lines=n, chars=ch, long=ch > limit if x['role'] in RULES else n > SKILL_LINES, bad=bad.get(x['path'], []), repo=x['dir'] and repo(x['dir']), skip=x['path'] in store['skip'], stale=x['path'] in old))
    order = {k: i for i, k in enumerate(('global', 'project', 'task', 'loose', 'skill', 'agent', 'command', 'hook'))}
    out.sort(key=lambda x: (order[x['role']], -len(x['bad']), -x['chars'], x['path']))
    return dict(made=now, limit=limit, docs=out, same=same, stale=[dict(key='old|' + d, dir=d, behind=n, docs=len(ps), skip='old|' + d in store['skip']) for d, n, ps in late], done=compare(store['snap'], config, cwds) if store['snap'] else None)


# ---------- 사본과 견주기
def snap(folder, docs, paths, now):
    """정리하기 전 사본. 옮길 곳까지 견줄 수 있게 같은 범위의 문서를 함께 남긴다"""
    xs = [x for x in docs if x['path'] in paths]
    if not xs or len({x['path'] for x in xs}) < len(set(paths)):
        sys.exit('오류: 문서를 찾지 못했습니다')
    to = os.path.join(folder, re.sub(r'\D', '', now)[:14])
    os.makedirs(to, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    files, homes = [], {repo(x['dir']) for x in xs if x['dir']}
    dirs = sorted({y['dir'] for y in docs if homes and y['dir'] and repo(y['dir']) in homes})
    for y in docs:
        if y['role'] != 'hook' and y['dir'] in (None, *dirs):
            c = os.path.join(to, hashlib.sha1(y['path'].encode()).hexdigest()[:10] + '.md')
            shutil.copyfile(y['path'], c)
            os.chmod(c, 0o600)
            files.append(dict(path=y['path'], copy=c, role=y['role']))
    for old in sorted(d for d in os.listdir(folder) if re.fullmatch(r'\d{14}', d))[:-COPIES]:
        shutil.rmtree(os.path.join(folder, old))
    return dict(at=now, path=paths[0], dirs=dirs, files=files)


def md_under(d):
    n = 0
    for base, ds, fs in os.walk(d):
        ds[:] = sorted(x for x in ds if x not in SKIP)
        for f in sorted(fs):
            if f.endswith('.md'):
                n += 1
                if n > MD_MAX:
                    return
                yield os.path.join(base, f)


def finder(rows):
    """줄들 [(문서, 글)] → 글과 닮은 후보 줄 [(글의 낱말이 든 몫, 문서, 글)]을 닮은 것부터 주는 함수. 짧게 줄인 줄도 놓치지 않게 양쪽 몫을 다 본다"""
    bits = lambda t: {w[i:i + 2] for w in re.findall(r'[가-힣]+|[a-z0-9_]+', t.lower()) for i in range(max(1, len(w) - 1))}
    have, at = [bits(t) for _, t in rows], defaultdict(list)
    for i, bs in enumerate(have):
        for b in bs:
            at[b].append(i)
    heavy = {b: math.log((len(rows) + 1) / len(x)) for b, x in at.items()}
    rare = math.log(len(rows) + 1)
    full = [sum(heavy[b] for b in bs) or 1 for bs in have]

    def find(t):
        want, got = bits(t), defaultdict(float)
        for b in want:
            for i in at.get(b, ()):
                got[i] += heavy[b]
        whole = sum(heavy.get(b, rare) for b in want) or 1
        best = heapq.nlargest(LOOK, got, key=got.get)
        part = {i: v / full[i] for i, v in got.items()}
        best += heapq.nlargest(LOOK, part, key=part.get)
        return [(got[i] / whole, *rows[i]) for i in dict.fromkeys(best)]
    return find


def compare(s, config, cwds):
    """사본의 줄마다: 그대로(줄인 것 포함)·다른 문서로 옮김·이력(옮기지 않았어도 규칙이 아님)·찾지 못함(near: 말을 바꾼 것 같은 줄, must: 센 규칙). 바뀐 문서가 없으면 None"""
    had = [f for f in s['files'] if os.path.isfile(f['copy'])]
    changed = [f for f in had if read(f['copy']) != read(f['path'])]
    if not changed:
        return None
    dirs = s.get('dirs') or [d for d in [s.get('dir')] if d]
    paths = [f['path'] for f in had] + [x['path'] for x in find_docs(config, cwds) if not dirs or x['dir'] in (None, *dirs)] + [p for d in dirs for p in md_under(d)]      # 전역 규칙은 어느 프로젝트로든 옮길 수 있다
    whole, rows = {}, []
    for p in dict.fromkeys(paths):
        whole[p] = R.norm(read(p))
        if p in {f['path'] for f in changed} or not any(f['path'] == p for f in had):
            rows += [(p, t) for _, t in text_lines(read(p), True)]
    find, out = finder(rows), []
    for f in changed:
        got = dict(path=f['path'], copy=f['copy'], before=len(read(f['copy'])), after=len(read(f['path'])), kept=0, moved=0, hist=0, lost=[])
        for n, t in text_lines(read(f['copy']), True):
            k = R.norm(t)
            at = f['path'] if k in whole[f['path']] else next((p for p, w in whole.items() if k in w), None)
            if not at:
                like = find(t)
                near = [(max(R.alike(k, R.norm(y)), R.shortened(y, t)), p == f['path'], p) for _, p, y in like]
                best = max((x for x in near if x[0] >= R.SHORT), default=None)
                at = best and best[2]
            if at:
                got['kept' if at == f['path'] else 'moved'] += 1
            elif U.is_history(t):
                got['hist'] += 1
            else:
                top = like[0] if like and like[0][0] >= NEAR else None
                got['lost'].append(dict(line=n, text=R.one_line(t, R.RULE_MAX), must=bool(MUST.search(t)), near=top and dict(path=top[1], text=R.one_line(top[2], R.RULE_MAX))))
        out.append(got)
    return dict(at=s['at'], docs=out)


def load(path):
    s = D.load_json(path) or {}
    if s.get('format') != FORMAT:
        s = {}
    sn = s.get('snap')
    return dict(format=FORMAT, roles={k: v for k, v in (s.get('roles') or {}).items() if v in PICKS}, skip=[x for x in s.get('skip') or [] if isinstance(x, str)], snap=sn if isinstance(sn, dict) and isinstance(sn.get('files'), list) else None)


def save(path, s):
    fd, tmp = tempfile.mkstemp(prefix='.docs-', dir=os.path.dirname(os.path.abspath(path)))
    with os.fdopen(fd, 'w', encoding='utf8') as fh:
        json.dump(s, fh, ensure_ascii=False)
    os.replace(tmp, path)


def main(argv=None):
    config = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(os.path.expanduser('~'), '.claude')
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--config', default=config)
    ap.add_argument('--store', required=True)
    ap.add_argument('--copies', required=True, help='정리하기 전 사본을 두는 폴더')
    ap.add_argument('--limit', type=int, default=U.LIMIT, help='규칙 문서 하나의 글자 상한')
    ap.add_argument('--snap', action='append', default=[], help='이 문서들을 정리하기 전에 사본을 남긴다')
    ap.add_argument('--role', nargs=2, metavar=('문서', '역할'), help='읽히지 않는 문서의 역할을 정한다')
    ap.add_argument('--skip', action='append', default=[], help='이 문서나 겹친 규칙을 목록에서 뺀다')
    ap.add_argument('--unskip', action='append', default=[], help='뺀 것을 되돌린다')
    ap.add_argument('--done', action='store_true', help='정리 결과를 닫는다(사본은 남는다)')
    ap.add_argument('--until')
    ap.add_argument('--watch-stdin', action='store_true')
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    if a.watch_stdin:
        D.watch_parent()
    now = (D.parse_ts(a.until) if a.until else datetime.now(timezone.utc)).isoformat(timespec='seconds')
    store, cwds = load(a.store), R.cwds_of(os.path.join(a.config, 'projects'))
    if a.role:
        if a.role[1] not in PICKS:
            sys.exit('오류: 모르는 역할입니다')
        store['roles'][a.role[0]] = a.role[1]
    if a.done:
        store['snap'] = None
    if a.snap:
        store['snap'] = snap(a.copies, find_docs(a.config, cwds), a.snap, now)
    if a.skip:
        v = view(store, a.config, cwds, a.limit, now)
        if set(a.skip) - {x['path'] for x in v['docs']} - {x['key'] for x in v['same'] + v['stale']}:
            sys.exit('오류: 목록에 없는 것입니다')
    store['skip'] = [x for x in dict.fromkeys(store['skip'] + a.skip) if x not in a.unskip]
    v = view(store, a.config, cwds, a.limit, now)
    save(a.store, store)
    print(json.dumps(v, ensure_ascii=False))


if __name__ == '__main__':
    main()
