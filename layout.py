#!/usr/bin/env python3
"""전체 구조: 이 PC의 지침·skill·agent·산출물과 되풀이한 일을 프로젝트마다 모아, 지금 구조와 권하는 구조를 나란히 만든다.
무엇을 찾아 어디로 권할지는 layout_rules.json(기준표)이 정하고, 여기에는 찾는 법만 둔다. 파일은 읽기만 하고 밖으로 보내지 않는다."""
import argparse
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import agent_doctor as A
import diagnose as D
import docs as M
import guard as U
import habits as H
import meaning as N
import readers as W
import relations as X
import repeats as R

FORMAT = 1
RULES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'layout_rules.json')
SURE = ('확실', '권장', '참고')          # 참고는 세지 않고, 권하는 구조에도 넣지 않는다
TAKEN = ('rule', 'project', 'path', 'note', 'ver', 'want', 'docs', 'files', 'peers', 'lines')
FIXED = ('key', 'rule', 'project', 'path', 'note', 'at', 'back')
MARK = re.compile(r'\[agent-doctor\][ \t*`(:：]*(?:열쇠[ \t*`(:：]*)?([a-z-]+)\\?\|([0-9a-f]{10})[ \t*`):：—–|-]*(그대로|고침)\b[ \t*`:：—–|-]*([^\n]*)')      # 맡긴 대화의 끝에 Claude가 적는 줄. 꼴이 조금 달라도 읽되 한 줄을 넘지 않는다
PICKS = ('take', 'keep', 'wrong')       # 정리에 담기 · 그대로 두기 · 틀림
LOW = 3                                 # 한 PC에서 이만큼, 그리고 절반 넘게 틀린 기준은 참고로 내린다
FILES_MAX = 20000
RATED = 30                              # 쓴 날을 세는 기간
DATED = 5                               # 지운 날을 찾아볼 파일 수(git 기록을 끝까지 읽어 느리다)
FIXED_MAX = 300
TEXT = 160                              # 화면에 보일 글 한 줄
STATE, LOG = 'docs/STATUS.md', 'docs/history.md'      # 같은 역할의 문서가 없을 때만 권하는 이름
WRITE = re.compile(r'적|남기|남긴|쓰|쓴|저장|만들|만든|기록|추가|\b(?:write|append|save|log)\b', re.I)
DOCS = re.compile(r'[^/]+$|(?:docs?|documentation|wiki|notes|adrs?|decisions?|specs?|plans?|research|handoff|reviews?|\.aif|_?workspace)/', re.I)      # 작업 문서를 두는 자리. 제품 폴더 안의 md는 역할을 말하지 않는다
GUIDES = ('CLAUDE.md', 'CLAUDE.local.md', '.claude/CLAUDE.md', 'AGENTS.md')
CODE = re.compile(r'`([^`\n]+)`')


def is_project(d, home):
    """집 폴더와 임시 폴더는 프로젝트로 세지 않는다(집이 임시 폴더 안인 시험은 빼고)"""
    return d != home and (bool(re.match(A.TMP_RE, home + '/')) or not re.match(A.TMP_RE, d + '/'))


def git(d, *a):
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0')
    try:
        p = subprocess.run(['git', '-C', d, *a], capture_output=True, text=True, errors='replace', timeout=20, env=env)
        return p.stdout if p.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def files_of(d):
    """프로젝트의 파일(상대 경로). git이면 무시하는 것을 뺀다: 시험이 만든 결과물을 문서로 세지 않게"""
    out = git(d, 'ls-files', '-co', '--exclude-standard', '-z')
    if out is not None:
        return [f for f in out.split('\0') if f][:FILES_MAX]
    got = []
    for base, ds, fs in os.walk(d):
        ds[:] = sorted(x for x in ds if x not in M.SKIP)
        got += [os.path.relpath(os.path.join(base, f), d) for f in sorted(fs)]
        if len(got) > FILES_MAX:
            break
    return got[:FILES_MAX]


def projects(talks, home):
    """작업 폴더 → 프로젝트. 같은 저장소의 작업 폴더(worktree)와 그 안의 폴더는 하나로. dir이 대표 폴더"""
    count = Counter(os.path.realpath(c) for _, c, said in talks if said)
    dirs = sorted(d for d in {os.path.realpath(c) for _, c, _ in talks} if is_project(d, home))
    main = {d: M.repo(d) for d in dirs}
    root = {d for d in dirs if os.path.exists(os.path.join(d, '.git'))}
    roots = {main[d] for d in root}
    got = defaultdict(list)
    for d in dirs:
        got[main[d] if main[d] in roots and main[d] != home else d].append(d)
    out = []
    for key, ds in sorted(got.items()):
        rep = key if key in ds else next((d for d in ds if d in root), ds[0])
        out.append(dict(key=key, name=os.path.basename(key), dir=rep, repo=main[rep], dirs=ds, talks=sum(count[d] for d in ds)))
    return out


def unseen(ps, home):
    """지침은 있는데 대화 기록이 없어 보지 않은 이웃 폴더의 이름"""
    known, out = {d for p in ps for d in [p['key'], *p['dirs']]}, set()
    for up in {os.path.dirname(d) for d in known} - {home}:
        if any(up == d or up.startswith(d + '/') for d in known):
            continue      # 프로젝트 안의 폴더
        for f in sorted(os.listdir(up)) if os.path.isdir(up) else ():
            d = os.path.realpath(os.path.join(up, f))
            if not f.startswith('.') and d not in known and any(os.path.isfile(os.path.join(d, x)) for x in GUIDES) and M.repo(d) not in known:
                out.add(f)
    return sorted(out)


def hooks(path):
    """설정 파일에 이어진 훅의 수"""
    s = D.load_json(path)
    h = s.get('hooks') if isinstance(s, dict) else None
    return sum(len(g['hooks']) for gs in (h.values() if isinstance(h, dict) else ()) if isinstance(gs, list) for g in gs if isinstance(g, dict) and isinstance(g.get('hooks'), list))


def item(rule, path, lines, note='', go=None, sure=None, seed=None, cause='', want=()):
    """찾은 것 하나. 열쇠에 글의 지문이 들어, 글이 바뀌면 사람에게 다시 묻는다. seed: 글 대신 지문으로 삼을 것(셀 때마다 조금씩 달라지는 것). cause: 확인한 원인(모르면 빈 글), want: 이 파일들이 생기면 고친 것"""
    seed = json.dumps([path, seed or [t for _, t in lines]], ensure_ascii=False)
    return dict(key='%s|%s' % (rule['id'], hashlib.sha1(seed.encode()).hexdigest()[:10]), rule=rule['id'], path=path, sure=sure or rule['sure'], note=note, go=go, cause=R.one_line(R.mask(cause), TEXT), want=list(want),
                lines=[dict(n=n, text=shown(t)) for n, t in lines])


def shown(t):
    """화면에 보일 글 한 줄"""
    return R.one_line(R.mask(M.MARK.sub('', t)), TEXT)


def sections(lines):
    """제목마다 (줄 번호, 제목, 그 아래의 [(줄 번호, 글)]). 더 작은 제목은 품는다"""
    heads = [(i, len(m.group(1)), m.group(2).strip()) for i, t in enumerate(lines) for m in [re.match(r'(#{1,6})\s+(.+?)\s*#*$', t)] if m]
    for k, (i, deep, name) in enumerate(heads):
        end = next((j for j, d, _ in heads[k + 1:] if d <= deep), len(lines))
        yield i + 1, name, [(j + 1, lines[j].strip()) for j in range(i + 1, end) if re.search(r'\w', lines[j])]


# ---------- 찾는 법: (프로젝트, 기준) → [item]. 기준표의 find가 부른다
def missing(p, rule):
    out = []
    for x in p['docs'] if p['dir'] else ():
        if x['role'] not in M.RULES:
            continue
        lines, gone, hidden = M.plain(M.read(x['path'])), [], []
        maybe = A.maybe_absent('\n'.join(lines))
        for n, t in enumerate(lines, 1):
            if re.search(A.COND_RE, t) or re.search(A.RECORD_WORDS, t):
                continue
            for m in re.finditer(A.PATH_RE, t):
                f = m.group(1)
                if f in maybe or f.startswith(('/', '~')) or '...' in f or re.search(A.PLACEHOLDER_RE, f) or re.match(r'[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|io|dev|kr)/', f) or set(f.split('/')) & M.SKIP:
                    continue
                if re.match(r'(?:에|로|으로)(?:만|는|도)?\s', t[m.end():]) and WRITE.search(re.split(r'\.\s', t[m.end():])[0]):
                    continue      # 결과를 적을 곳은 아직 없어도 된다
                f = f[2:] if f.startswith('./') else f
                if any(os.path.exists(os.path.join(b, f)) for b in (os.path.dirname(x['path']), *p['every'])) or any(a.endswith('/' + f) for a in p['files']):
                    continue
                (hidden if git(p['dir'], 'check-ignore', '--', f) else gone).append((n, f))
        rel = p['rel'](x['path'])
        if gone:
            days = [(f, (git(p['dir'], 'log', '-1', '--diff-filter=D', '--format=%cs', '--', f) or '').strip()) for f in list(dict.fromkeys(f for _, f in gone))[:DATED]]
            out.append(item(rule, x['path'], gone, go=dict(p=rel, what='맞는 위치만'), cause=', '.join('%s: %s에 지우거나 옮김' % x for x in days if x[1])))
        if hidden:
            out.append(item(rule, x['path'], hidden, 'git에 올리지 않는 파일이라 이 폴더에만 없을 수 있습니다', sure='참고'))
    return out


def scripts(p):
    """npm 명령의 이름 → 하는 일(여러 package.json에 있으면 이어 붙임)"""
    out = defaultdict(str)
    for f in sorted({f for f in p['files'] if os.path.basename(f) == 'package.json'} | {'package.json'}):
        for b in p['every']:
            s = D.load_json(os.path.join(b, f))
            s = s.get('scripts') if isinstance(s, dict) else None
            for k, v in s.items() if isinstance(s, dict) else ():
                out[k] += ' ; %s' % v
    return dict(out)


def command(p, rule):
    """규칙이 돌리라고 한 npm 명령이 어느 package.json에도 없음"""
    out, names = [], scripts(p) if p['dir'] else {}
    for x in p['docs'] if p['dir'] else ():
        gone = []
        for n, t in enumerate(M.plain(M.read(x['path'])), 1) if x['role'] in M.RULES else ():
            if re.search(A.COND_RE, t) or re.search(A.RECORD_WORDS, t):
                continue
            for c in CODE.finditer(t):
                m = re.search(r'(?:^|&&\s*)npm (?:run ([\w:.-]+)|(test))(?=\s|$)', c.group(1))
                if m and not re.search(r'\bcd\s', c.group(1)) and (m.group(1) or m.group(2)) not in names and not re.match(r'(?:은|는|을|를)?\s*(?:쓰지|돌리지|실행하지)', t[c.end():]):
                    gone.append((n, m.group(0).lstrip('& ')))
        if gone:
            out.append(item(rule, x['path'], gone, go=dict(p=p['rel'](x['path']), what='맞는 명령만')))
    return out


def state(p, rule):
    rx, stay, out = re.compile(r'(?:%s)\s*(?:\([^)]*\))?' % rule['pattern'], re.I), re.compile(rule['stay'], re.I), []
    for x in p['docs']:
        for n, name, body in sections(M.plain(M.read(x['path']))) if x['role'] in M.RULES else ():
            if all(rx.fullmatch(s) for s in re.split(r'\s+/\s+', re.sub(r'^\d+[.)]\s*', '', name))) and len([t for _, t in body if not re.search(r'`[^`]+\.md`|\]\([^)]+\.md', t)]) >= 2:
                parts = []      # 목록 하나와 그 이어진 줄
                for b in body:
                    parts.append([b]) if not parts or re.match(r'[-*+]\s|\d+[.)]\s', b[1]) else parts[-1].append(b)
                move = [b for ps in parts if not stay.search(' '.join(t for _, t in ps)) for b in ps]
                left = len(body) - len(move)
                if move:
                    out.append(item(rule, x['path'], [(n, name)] + move, '규칙으로 보이는 %d줄은 옮길 것에서 뺌' % left if left else '', go=p['dir'] and dict(p=p['at'].get('state', STATE), what='지금 상태')))
    return out


def history(p, rule):
    rx, out = re.compile(rule['pattern']), []
    for x in p['docs']:
        if x['role'] in M.RULES:
            old = {b['line']: b['text'] for b in p['bad'].get(x['path'], ()) if b['why'] == 'hist'}
            short = {n: t for n, t in M.text_lines(M.read(x['path'])) if n not in old and rx.search(CODE.sub(' ', t))}
            got = sorted({**old, **{n: around(t, rx) for n, t in short.items()}}.items())
            if got:
                out.append(item(rule, x['path'], got, go=p['dir'] and dict(p=p['at'].get('log') or LOG, what='지난 일')))
    return out


def around(t, rx):
    """긴 줄에서 찾은 자리가 든 문장(괄호면 그 괄호)"""
    m = rx.search(t)
    if not m:
        return t
    a = max(t.rfind('(', 0, m.start()), t.rfind('. ', 0, m.start()) + 1, 0)
    ends = [e for e in (t.find(')', m.end()), t.find('. ', m.end())) if e >= 0]
    return t[a:min(ends) + 1 if ends else len(t)].strip(' ()')


def no_guide(p, rule):
    if not p['dir'] or p['recent'](rule['days']) < rule['talks'] or any(x['role'] in ('project', 'task') for x in p['docs']):
        return []
    d = p['dir']
    while os.path.dirname(d) != d:      # 위 폴더의 지침은 저절로 물려받는다
        if any(os.path.isfile(os.path.join(d, f)) and os.path.realpath(os.path.join(d, f)) != p['top'] for f in GUIDES):      # 전역 규칙은 지침으로 치지 않는다
            return []
        d = os.path.dirname(d)
    return [item(rule, p['dir'], [], '최근 %d일에 대화 %d번' % (rule['days'], p['recent'](rule['days'])), go=dict(p='CLAUDE.md', what='코드만 봐서는 모르는 것'))]


def open_agent(p, rule):
    rx, out = re.compile(rule['pattern'], re.I), []
    for x in p['docs']:
        if x['role'] != 'agent':
            continue
        t = M.read(x['path'])
        m = re.match(r'---\n(.*?)\n---\n?(.*)', t, re.S)
        head, body = m.groups() if m else ('', t)
        hit = rx.search(body)

        def tools(name):
            k = re.search(r'(?m)^%s[ \t]*:[ \t]*(.*(?:\n[ \t]*-[ \t].*)*)' % name, head)
            return set(re.findall(r'[A-Za-z_*]+', k.group(1))) if k else None
        may, no = tools('tools'), tools('disallowedTools') or set()
        if hit and 'Edit' not in no and (may is None or may & {'Edit', '*'}):
            n = t[:len(t) - len(body) + hit.end()].count('\n') + 1
            out.append(item(rule, x['path'], [(n, t.split('\n')[n - 1].strip())], '도구 제한이 없음' if may is None else '도구 목록에 Edit가 있음', go=dict(p=p['rel'](x['path']), what='Edit를 뺀 도구 목록')))
    return out


def steps(p, rule):
    out = []
    for x in p['docs']:
        run = []
        for n, t in enumerate([*M.plain(M.read(x['path'])), '#'] if x['role'] in ('global', 'project') else (), 1):
            if re.match(r'\d+[.)]\s', t):
                run.append((n, t))
            elif t.strip() and not t.startswith((' ', '\t')):
                if len(run) >= rule['least'] and sum(any(re.search(r'\S\s+\S|^\./', c) for c in CODE.findall(s)) for _, s in run) >= rule['commands']:
                    out.append(item(rule, x['path'], run, go=p['dir'] and dict(p='.claude/skills/', what='이 절차의 skill')))
                run = []
    return out


def one_folder(p, rule):
    out = []
    for x in p['docs'] if p['dir'] else ():
        for n, name, body in sections(M.plain(M.read(x['path']))) if x['role'] == 'project' else ():
            tops = [{c.split('/')[0] for c in CODE.findall(t) if re.match(r'[\w.-]+/[\w./*-]+$', c)} for _, t in body]
            if len(body) >= rule['least'] and tops[0] and all(t == tops[0] for t in tops) and len(tops[0]) == 1 and not tops[0] & {'docs', 'doc', '.claude'} and os.path.isdir(os.path.join(p['dir'], *tops[0])):
                out.append(item(rule, x['path'], [(n, name)] + body))
    return out


def fed(talks, q):
    """이 프로젝트의 마지막 대화를 시작할 때 훅이 넣은 글의 줄(지문). 옛 대화는 보지 않는다: 그사이 훅을 껐을 수 있다"""
    mine, out = {q['dir'], *q['dirs']}, set()
    f = max({f for f, c, said in talks if said and c in mine}, key=os.path.getmtime, default=None)
    with open(f or os.devnull, encoding='utf8', errors='replace') as fh:
        for line in fh:
            if 'hook_additional_context' not in line and '"assistant"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict) or e.get('type') == 'assistant':
                break
            a = e.get('attachment')
            if isinstance(a, dict) and a.get('type') == 'hook_additional_context' and a.get('hookEvent') == 'SessionStart':
                c = a.get('content')
                out |= {hashlib.sha1(R.norm(re.sub(r'^\s*(?:[-*+]|\d+[.)])\s+', '', t)).encode()).hexdigest()[:10] for x in (c if isinstance(c, list) else [c]) if isinstance(x, str) for t in x.split('\n')}
    return out


def same(p, rule):
    """전체 공통에서만 본다: 여러 저장소에 똑같은 규칙·skill·agent"""
    if p['dir']:
        return []
    out = [dict(item(rule, s['at'][0]['path'], [(None, s['text'])], s['more']), paths=[x['path'] for x in s['at']]) for s in p['same']]
    got = {}
    for x, s in zip(out, p['same']):      # 훅이 이미 넣는 글이면 모을 것이 아니라 사본을 지울 것이다
        by = []
        for q in p['others']:
            if any(f.startswith(d + '/') for f in x['paths'] for d in {q['dir'], *q['dirs']}):
                if q['key'] not in got:
                    got[q['key']] = fed(p['talks'], q)
                by += [q['name']] * (s['key'].split('|')[1] in got[q['key']])
        if by:
            x.update(to=rule['fed']['to'], why=rule['fed']['why'] % ', '.join(sorted(by)), gives=sorted(by))
    have = defaultdict(dict)
    for q in p['others']:
        for x in q['docs']:
            m = re.search(r'/\.claude/(?:skills/([^/]+)/SKILL|agents/(?:.*/)?([^/]+))\.md$', x['path'].replace(os.sep, '/'))
            if m:
                body = R.norm(re.sub(r'\A---\n.*?\n---', '', M.read(x['path']), flags=re.S))
                if body:
                    have['skill ' + m.group(1) if m.group(1) else 'agent ' + m.group(2), body][q['name']] = x['path']
    return out + [dict(item(rule, sorted(at.values())[0], [(None, name)], ', '.join(sorted(at))), paths=sorted(at.values())) for (name, _), at in sorted(have.items()) if len(at) > 1]


# ---------- 대화 기록에서: 되풀이한 절차와 역할
def owner(ps, works, home):
    """폴더 → (프로젝트, 그 작업 폴더의 맨 위). 더 깊은 것이 먼저. 지금은 지운 작업 폴더(worktree)도 기록에 만든 명령이 있으면 안다"""
    own = {d: (p, d) for p in ps for d in [p['key'], *p['dirs']]}

    def of(d):
        while d and d not in own and os.path.dirname(d) != d:
            d = os.path.dirname(d)
        return own.get(d, (None, None))
    for here, to, kind in [r for w in works for r in w['runs'] if r[2] == 'tree']:
        if to not in own and to != home and of(here)[0]:
            own[to] = (of(here)[0], to)
    return own, of


def habits(ps, works, home):
    """일마다 돌린 명령과 부른 agent를 그 일을 한 프로젝트에 나눈다: 연 폴더가 아니라 돌린 파일과 폴더로. p['did'] = [(날, [명령])], p['called'] = [(일 번호, 날, 이름, 시킨 글)]"""
    (own, of), npm = owner(ps, works, home), {p['key']: scripts(p) for p in ps}
    names = {re.sub(r'[^A-Za-z0-9]', '-', d): p for d, (p, _) in own.items()}
    for p in ps:
        p['did'], p['called'], p['on'] = [], [], set()
    for i, w in enumerate(works):
        p = names.get(re.sub(r'[^A-Za-z0-9]', '-', w['cwd'])) or of(w['cwd'])[0]
        if p:
            p['on'].add(w['day'])
        by, most = defaultdict(list), Counter()
        for d, name, kind in w['runs']:
            p, top = of(d if kind == 'cmd' else name)
            if not p or kind == 'tree':
                continue
            most[p['key']] += 1
            if kind == 'file':      # 지금도 있는 파일만. 폴더를 옮겨 가며 돌렸으면 뒤쪽 경로로 찾는다
                name, base = os.path.relpath(name, top), top if os.path.isdir(top) else p['dir']
                while '/' in name and not os.path.isfile(os.path.join(base, name)):
                    name = name.split('/', 1)[1]
                if not os.path.isfile(os.path.join(base, name)):
                    continue
            m = re.match(r'(?:npm|pnpm|yarn|bun) (?:run )?(\S+)', name) if kind == 'cmd' else None
            if m and m.group(1) not in npm[p['key']]:
                continue
            if name not in by[p['key']]:
                by[p['key']].append(name)
        for p in ps:
            if by[p['key']]:
                p['did'].append((w['day'], by[p['key']]))
        for folder, d, name, text in w['calls']:      # 시킨 글이 말한 폴더 → 그 일에서 명령을 가장 많이 돌린 곳 → 대화가 든 폴더
            spots = [os.path.normpath(home + x[1:] if x[0] == '~' else x) for x in re.findall(r'(?<![\w./-])(?:~|%s)/[\w.@/-]*\w' % re.escape(home), text)]
            spots = [x for x in spots if '/.' not in x[len(home):]]      # 설정 폴더는 어느 프로젝트의 것도 아니다
            said = Counter(p['key'] for x in spots for p in [of(x)[0]] if p)
            if spots and not said:
                continue      # 이 PC에 이제 없는 프로젝트의 일
            top = (said or most).most_common(1)
            p = next(p for p in ps if p['key'] == top[0][0]) if top else names.get(folder) or of(d)[0]
            if p:
                p['called'].append((i, w['day'], name, text))


def inside_of(p, step):
    """이 명령이 저절로 돌리는 다른 명령인지 가리는 함수: npm 명령이 부르는 npm 명령까지 따라간다"""
    npm, seen, todo = p['npm'], set(), [step]
    while todo:
        m = re.match(r'(?:npm|pnpm|yarn|bun) (?:run )?(\S+)', todo.pop())
        if m and m.group(1) not in seen:
            seen.add(m.group(1))
            todo += re.findall(r'(?:npm|pnpm|yarn|bun) (?:run [\w:.-]+|test)', npm.get(m.group(1), ''))
    body = ' ; '.join(npm.get(k, '') for k in seen)
    return lambda s: s != step and bool(body) and bool(re.search(r'(?<![\w./-])%s(?![\w:-])' % re.escape(re.sub(r'^(?:npx|bunx) ', '', s)), body))


def in_order(text, steps):
    """글 한곳(스무 줄 안)에 이 명령들이 차례대로 적혀 있나"""
    lines = text.split('\n')
    for a in range(len(lines)):
        if steps[0] in lines[a]:
            part, at = '\n'.join(lines[a:a + 20]), 0
            for s in steps:
                at = part.find(s, at) + len(s) if part.find(s, at) >= 0 else -1
                if at < 0:
                    break
            if at >= 0:
                return True
    return False


def habit_steps(p, rule):
    if not p['dir']:
        return []
    p['npm'] = scripts(p)
    git_only = re.compile(r'(?:git|gh) ')
    has = {s: inside_of(p, s) for _, seq in p['did'] for s in seq}
    seqs = [(day, [s for s in seq if not any(has[t](s) for t in seq)]) for day, seq in p['did']]      # 다른 명령이 이미 돌리는 것은 뺀다
    got = H.chain(seqs, rule['least'], rule['times'], rule['days'], lambda pat: sum(not git_only.match(s) for s in pat) >= rule['own'])
    if not got:
        return []
    steps, at = got
    own = [os.path.basename(s) if re.search(r'\.\w+$', s) else s for s in steps if not git_only.match(s)]
    if any(in_order(M.read(x['path']), own) for x in p['docs'] + p['wide'] if x['role'] in (*M.RULES, 'skill', 'command')):
        return []
    told = next((f for f in p['told'] if in_order(M.read(os.path.join(p['dir'], f)), own)), None)
    count = Counter(s for _, seq in seqs for s in set(seq))
    anchor = max((s for s in steps if not git_only.match(s)), key=lambda s: (count[s], s))
    return [item(rule, p['dir'], [(None, ' → '.join(steps))], '대화 기록에서 %d일 동안 %d번%s' % (len({seqs[i][0] for i in at}), len(at), ' · 차례가 %s에 적혀 있음' % told if told else ''), go=dict(p='.claude/skills/', what='되풀이한 절차의 skill'), seed=[anchor])]


def habit_roles(p, rule):
    out, rx = [], re.compile(rule['from'])
    heads = [re.sub(r'\s+', ' ', M.read(x['path'])[:2000]) for x in p['docs'] + p['wide'] if x['role'] == 'agent'] if p['dir'] else []
    for g in H.roles(p['called'], rule['times'], rule['days'], rule['chars'], rule['alike']) if p['dir'] else ():
        if any(re.sub(r'(?<= )(\S+) 등$', r'\1', g['name']) in h for h in heads):      # 이름이 저마다 다른 묶음은 끝에 '등'이 붙는다. 한 낱말만 남으면 다른 일을 하는 agent에도 들어 있기 쉬워 떼지 않는다
            continue      # 이미 그 일을 하는 agent가 있다
        plug = 2 * sum(bool(rx.search(t)) for t in g['texts']) > g['n']
        out.append(item(rule, p['dir'], [(None, ', '.join(g['names'][:6]) + (' 외 %d' % (len(g['names']) - 6) if len(g['names']) > 6 else ''))],
                        '%s: 시킨 일 %d번에서 %d번 부름 · 부를 때마다 약 %s자%s' % (g['name'], g['works'], g['n'], format(int(g['chars']), ','), ' · 쓰고 있는 plugin이 시킨 일로 보임' if plug else ''),
                        go=dict(p='.claude/agents/', what='되풀이한 역할의 agent'), sure='참고' if plug else None, seed=[g['name']]))
    return out


def meaning(p, rule):
    """Claude가 답한 것 가운데 지금도 원문에 있는 것. 여러 프로젝트에 걸치면 전체 공통에서, 아니면 그 프로젝트에서 말한다"""
    out = []
    for g in p['ai']:
        where = {r['project'] for r in g['rows']} - {''}
        if g['kind'] != rule['kind'] or (where.pop() if len(where) == 1 else '') != p.get('key', ''):
            continue
        names = sorted({p['names'][r['project']] for r in g['rows']})
        low = N.weight(g['rows'], rule['projects']) if g['kind'] == 'same' else ''
        x = item(rule, g['rows'][0]['path'], [(r['n'], r['text']) for r in g['rows']], ' · '.join(t for t in (', '.join(names) if len(names) > 1 else '', g['why'], low) if t), sure='참고' if low else None)
        out.append(dict(x, say=g['say'], paths=sorted({r['path'] for r in g['rows']}), lines=[dict(l, at=r['path']) for l, r in zip(x['lines'], g['rows'])], marks=[N.mark(r) for r in g['rows']]))      # marks: 화면에 보일 만큼 자르기 전의 글로
    return out


def related(find):
    """실제와 견준 것(relations.py) → item. 줄마다 어느 파일인지 적고, 문서 관리가 아는 문서만 사본을 남길 것으로 넘긴다"""
    def run(p, rule):
        known = {x['path'] for x in p['docs']}
        return [dict(x, paths=[g['path']] if g['path'] in known else [], lines=[dict(l, at=f) for l, (f, _, _) in zip(x['lines'], g['lines'])])
                for g in find(p, rule, git) for x in [item(rule, g['path'], [(n, t) for _, n, t in g['lines']], g['note'], seed=g.get('seed'), cause=g.get('cause', ''), want=g.get('want', ()))]]
    return run


FIND = dict({k: related(f) for k, f in X.FIND.items()}, meaning=meaning, habit_steps=habit_steps, habit_roles=habit_roles, missing=missing, command=command, state=state, history=history, no_guide=no_guide, open_agent=open_agent, steps=steps, one_folder=one_folder, same=same)


# ---------- 지금 구조와 권하는 구조
def tree(p, roles):
    """지금 구조 [dict(p 자리, what 역할, mark)]. 산출물은 역할마다 한 줄. 역할을 모르는 문서는 말하지 않는다"""
    rows = [dict(p=p['rel'](x['path']), what={'project': '프로젝트 규칙', 'task': '작업별 규칙'}[x['role']]) for x in p['docs'] if x['role'] in ('project', 'task') and '/.claude/rules/' not in x['path']]
    kinds = Counter('rule' if x['role'] in ('project', 'task') else 'skill' if x['path'].endswith('/SKILL.md') else x['role'] for x in p['docs'] if x['role'] in ('agent', 'command') or x['role'] == 'hook' and not p['hooks'] or '/.claude/rules/' in x['path'] or x['path'].endswith('/SKILL.md'))
    rows += [dict(p='.claude/%ss/' % k, what='%s %d개' % (name, kinds[k])) for k, name in (('rule', '규칙'), ('skill', 'skill'), ('agent', 'agent'), ('command', '명령'), ('hook', '훅')) if kinds[k]]
    rows += [dict(p=f, what='훅 %d개' % n) for f, n in p['hooks']]
    for r in roles:
        got = p['art'].get(r['id'])
        if got:
            top = os.path.commonpath([os.path.dirname(f) for f in got]) if len(got) > 1 else ''
            most = Counter(os.path.dirname(f) for f in got).most_common(1)[0][0]
            where = got[0] if len(got) == 1 else top + '/' if top else '%s 외' % (most + '/' if most else got[0])
            rows.append(dict(p=where, what=r['name'] + (' %d개' % len(got) if len(got) > 1 else '')))
    return [dict(r, mark='') for r in rows]


def target(now, items, rel, files):
    """받아들일 제안만 옮긴 구조. 같은 자리가 있으면 그 이름을 그대로 쓴다"""
    go = [x for x in items if x['go'] and x['sure'] != '참고' and x['pick'] not in ('keep', 'wrong')]
    if not go:
        return []
    out = [dict(r) for r in now]
    for x in go:
        for r in now:
            if r['p'] == rel(x['path']) or r['p'].endswith('/') and rel(x['path']).startswith(r['p']):
                r['mark'] = 'out'
        src = next((r for r in out if r['p'] == rel(x['path'])), None)
        if src and x['go']['p'] != src['p']:      # 옮기고 남는 문서
            src.update(mark='mod', what='지킬 것만')
        hit = next((r for r in out if r['p'] == x['go']['p']), None)
        if hit:
            hit.update(mark='new' if hit['mark'] == 'new' else 'mod', what=x['go']['what'] if not hit['mark'] else hit['what'])
        else:
            at = next((i + 1 for i, r in enumerate(out) if r['p'].endswith('/') and x['go']['p'].startswith(r['p'])), 0 if x['go']['p'] == 'CLAUDE.md' else len(out))      # 든 폴더 바로 아래
            out.insert(at, dict(p=x['go']['p'], what=x['go']['what'], mark='mod' if x['go']['p'] in files else 'new'))
    return out


def inside(p, items, parts):
    """섞인 줄이 있는 규칙 문서마다, 있는 줄을 네 칸(정본·확인 명령·규칙·자주 틀리는 것)에 나눈다. 새 글은 만들지 않고, 빈 칸은 비워 둔다"""
    out = []
    for x in p['docs']:
        mine = [i for i in items if i['path'] == x['path'] and i['sure'] != '참고' and i['pick'] not in ('keep', 'wrong')]
        if x['role'] != 'project' or not any(i['rule'] in ('state-in-rule', 'history-in-rule', 'steps-in-rule') for i in mine):
            continue
        away = {l['n'] for i in mine if i['rule'] in ('state-in-rule', 'steps-in-rule') for l in i['lines']}      # 다른 문서로 갈 줄
        old, dead = ({l['n'] for i in mine if i['rule'] == k for l in i['lines']} for k in ('history-in-rule', 'missing-cmd'))
        lines, head, blocks = M.plain(M.read(x['path'])), '', []      # blocks: [칸, 첫 줄, 끝 줄]. 목록 하나와 그 이어진 줄이 한 덩이
        for n, t in enumerate(lines, 1):
            h = re.match(r'#{1,6}\s+(.+?)\s*#*$', t)
            if h:
                head = h.group(1)
            elif not re.search(r'\w', t) or n in away or t.lstrip().startswith(('|', '@')):
                continue
            elif blocks and blocks[-1][2] == n - 1 and not re.match(r'\s*(?:[-*+]|\d+[.)])\s', t):
                blocks[-1][2] = n
            else:
                kind = next((q['id'] for q in parts if re.search(q['head'], head, re.I)), None) or next((q['id'] for q in parts if re.search(q['re'], M.MARK.sub('', t).strip(), re.I)), None)
                kind = kind or ('rule' if re.match(r'\s*(?:[-*+]|\d+[.)])\s', t) else None)
                blocks.append([kind, n, n])
        rows = []
        for k, name in [('source', None), ('cmd', None), ('rule', '지킬 규칙'), ('trap', None)]:
            name = name or next(q['name'] for q in parts if q['id'] == k)
            runs = []      # 다른 칸이 끼지 않고 이어진 자리
            for i, (kind, a, b) in enumerate(blocks):
                if kind == k:
                    if runs and blocks[i - 1][0] == k:
                        runs[-1][1] = b
                    else:
                        runs.append([a, b])
            at = {n for a, b in runs for n in range(a, b + 1)}
            to = '비워 둠. 억지로 채우지 않아도 됩니다' if not runs else ' '.join(['그대로' if len(runs) == 1 else '한곳에 모으기'] + ['· 지난 일은 이력 문서로'] * bool(at & old) + ['· 없는 명령은 빼기'] * (k == 'cmd' and bool(at & dead)))
            rows.append(dict(name=name, now=', '.join('%d~%d' % (a, b) if b > a else str(a) for a, b in runs), to=to.replace('그대로 · ', '')))
        out.append(dict(path=x['path'], rows=rows))
    return out


# ---------- 담은 것이 고쳐졌나
def digest(f):
    try:
        with open(f, 'rb') as fh:
            return hashlib.sha1(fh.read()).hexdigest()[:12]
    except OSError:
        return ''


def mended(t, rule, docs, ver):
    """담은 것이 사라진 까닭이 고쳤기 때문인가. 사라진 것만으로는 말하지 않는다: 기간이 지났거나, 앱의 찾는 법이 바뀌었거나, 잃었을 수 있다"""
    if t['want'] and all(os.path.exists(f) for f in t['want']):
        return True
    if rule.get('proof') == 'new':
        return bool(set(docs) - set(t['docs']))
    if all(digest(f) == h for f, h in t['files'].items()):
        return rule.get('proof') == 'exists' and ver == t['ver']      # 문서는 그대로인데 가리키던 것이 생김
    if ver == t['ver'] and rule['how'] != 'ai':
        return True
    have = {f: {shown(x) for x in M.read(f).split('\n')} if os.path.isfile(f) else set() for f in t['files']}
    return any(not any(x.rstrip('…') in y for y in have[f]) for f, x in t['lines'] if f in have)      # 짚은 줄이 정말 없어졌나


def told(f, after):
    """대화 파일 하나에서 Claude가 적은 답 (때, 열쇠, 정한 것, 까닭). 읽지 못하는 파일은 건너뛴다"""
    try:
        if not f.endswith('.jsonl') or not os.path.isfile(f) or os.path.getmtime(f) < after:
            return
        with open(f, encoding='utf8', errors='replace') as fh:
            for line in fh:
                if '[agent-doctor]' not in line or '"assistant"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                at = D.parse_ts(e.get('timestamp')) if isinstance(e, dict) and e.get('type') == 'assistant' and not e.get('isSidechain') else None
                c = e['message'].get('content') if at and isinstance(e.get('message'), dict) else None
                for t in (x.get('text') for x in c if isinstance(x, dict) and x.get('type') == 'text') if isinstance(c, list) else ():
                    for rule, k, what, why in MARK.findall(t) if isinstance(t, str) else ():
                        yield at, '%s|%s' % (rule, k), what, why.strip(' `*|')
    except OSError:
        return


def answers(config, store):
    """맡긴 뒤 Claude Code에서 정한 것을 대화 기록에서 읽는다. 그대로 두기로 했으면 앱에서도 그대로. 고쳤다는 말은 믿지 않고 적어만 둔다(고쳐졌는지는 문서를 보고 정한다)"""
    sent = {k: (k, D.parse_ts(at)) for k, at in store['sent'].items() if store['picks'].get(k) == 'take'}
    for k, (to, at) in store['alias'].items():      # 맡긴 뒤 열쇠가 바뀐 것: Claude는 맡긴 때의 열쇠로 답한다
        if store['picks'].get(to) in (None, 'take'):
            sent[k] = to, max(D.parse_ts(at), sent[to][1] if to in sent else D.parse_ts(at))
    if not sent:
        return
    first, got = min(at for _, at in sent.values()).timestamp(), {}
    for d, _, fs in os.walk(os.path.join(config, 'projects')):
        for f in fs:
            for at, k, what, why in told(os.path.join(d, f), first):
                to, since = sent.get(k) or (None, None)
                if to and at > since and (to not in got or at >= got[to][0]):
                    got[to] = (at, what, why)
    for k, (_, what, why) in got.items():
        store['said'][k] = dict(what=what, why=R.one_line(R.mask(why), TEXT))
        if what == '그대로':
            store['picks'][k] = 'keep'
            store['taken'].pop(k, None)
            store['sent'].pop(k, None)


def carry(store, xs, ai):
    """AI는 물을 때마다 조금 다르게 묶는다. 전에 정한 줄뿐인 묶음이면 정한 것을 이어받고, 새 줄이 더해졌으면 몇 줄인지 적는다. 돌려주는 것: {옛 열쇠: 새 열쇠}"""
    picks, marks, alias, live, gone = store['picks'], store['marks'], store['alias'], {x['key'] for x in xs}, {}

    def follow(k, to):      # 맡긴 뒤 열쇠가 바뀌면 옛 열쇠로 오는 답도 받는다
        alias.update({a: [to, at] for a, (t, at) in alias.items() if t == k})
        if k in store['sent']:
            alias[k] = [to, store['sent'][k]]
    for x in xs:
        x['more'] = 0
        if x['rule'] not in ai:
            continue
        mine = set(x.pop('marks'))
        for k in [k for k in marks if k not in live and k in picks and k.split('|')[0] == x['rule']] if x['key'] not in picks else ():
            old, t = set(marks[k]), store['taken'].get(k)
            if mine <= old:
                follow(k, x['key'])
            if mine <= old and (picks[k] != 'take' or t and all(digest(f) == h for f, h in t['files'].items())):
                picks[x['key']] = picks[k]
                mine |= old      # 처음 묶음으로 돌아와도 알아보게
                for box in (store['sent'], store['said']):
                    if k in box:
                        box[x['key']] = box[k]
                gone[k] = x['key']
                break
            if len(mine & old) > 1:
                x['more'] = len(mine - old)
        if x['key'] in picks:
            marks[x['key']] = sorted(mine | set(marks.get(x['key'], ())))
    for k in gone:
        for box in (picks, store['taken'], store['sent'], store['said']):
            box.pop(k, None)
    for box in (marks, store['sent'], store['said']):
        for k in [k for k in box if k not in picks]:
            del box[k]
    for k in [k for k, (to, _) in alias.items() if to not in live or picks.get(to) in ('keep', 'wrong')]:
        del alias[k]
    return gone


def settle(store, groups, rules, hidden, ver, now):
    """담은 것을 적어 두었다가, 사라지면 고쳐졌는지 정한다. groups: [(프로젝트 열쇠, 제안들, 문서 경로들)]"""
    rule, live = {r['id']: r for r in rules}, {x['key']: x for _, xs, _ in groups for x in xs}
    where, picks, taken, left = {k: (xs, ds) for k, xs, ds in groups}, store['picks'], store['taken'], store['left']
    for key, t in list(taken.items()):
        if key in live or t['project'] not in where or t['rule'] not in rule or set(t['files']) & hidden:
            continue      # 지금 보지 않는 것은 판단하지 않는다
        xs, docs = where[t['project']]
        new = [x for x in xs if x['rule'] == t['rule'] and x['path'] == t['path'] and x['key'] not in t['peers'] and x['sure'] != '참고']
        del taken[key]
        picks.pop(key, None)
        if new and not all(digest(f) == h for f, h in t['files'].items()):      # 글은 그대로인데 묶음만 달라진 것은 바뀐 것이 아니다
            left += [x['key'] for x in new]
        elif not new and mended(t, rule[t['rule']], docs, ver):
            store['fixed'] = [f for f in store['fixed'] if f['key'] != key] + [dict(key=key, rule=t['rule'], project=t['project'], path=t['path'], note=t['note'], at=now, back=False)]
    for f in store['fixed']:
        f['back'] = f['back'] or f['key'] in live
    store['fixed'], store['left'] = store['fixed'][-FIXED_MAX:], sorted({k for k in left if k in live})
    back = {f['key'] for f in store['fixed'] if f['back']}
    for k, xs, docs in groups:
        for x in xs:
            said = store['said'].get(x['key']) or {}
            x.update(pick=picks.get(x['key']), left=x['key'] in store['left'], back=x['key'] in back, sent=store['sent'].get(x['key']), claim=said.get('what') == '고침', said=said.get('why', '') if said.get('what') == '그대로' else '')
            if x['pick'] != 'take':
                taken.pop(x['key'], None)
                continue
            files = sorted({l.get('at') or x['path'] for l in x['lines']} | set(x.get('paths') or [x['path']]))
            taken[x['key']] = dict(rule=x['rule'], project=k, path=x['path'], note=x['note'], ver=ver, want=x['want'], docs=docs if rule[x['rule']].get('proof') == 'new' else [], files={f: digest(f) for f in files if os.path.isfile(f)},
                                   peers=[y['key'] for y in xs if y['rule'] == x['rule'] and y['path'] == x['path']], lines=[[l.get('at') or x['path'], l['text']] for l in x['lines']])


def gather(config, skip, home):
    """(대화들, 프로젝트들, 모든 문서, 볼 문서, 규칙 줄)"""
    talks = list(R.talks_of(os.path.join(config, 'projects')))
    ps = projects(talks, home)
    docs = M.find_docs(config, [p['dir'] for p in ps] + [d for p in ps for d in p['dirs'] if d.startswith(p['dir'] + '/')])
    late = {f for _, _, fs in M.behind(docs) for f in fs}      # 새 커밋에서 바뀐 옛 문서는 받은 뒤에 본다
    docs = [x for x in docs if x['role'] != 'loose']
    seen = [x for x in docs if x['path'] not in late and x['path'] not in skip]
    lines = N.pool([x for x in seen if not M.owned(M.read(x['path']))], lambda x: next((p['key'] for p in ps if x['dir'] and (x['dir'] == p['dir'] or x['dir'] in p['dirs'])), ''))
    return talks, ps, docs, seen, lines


def view(config, store, skip, rules, now, home, again=False):
    """again: 되풀이한 일은 지난번에 찾은 것을 쓴다(단추를 누를 때마다 대화 기록을 다시 읽지 않게)"""
    talks, ps, docs, seen, lines = gather(config, skip, home)
    bad, twice = M.judge(seen)
    end = D.parse_ts(now).timestamp()
    when = [(os.path.realpath(c), os.path.getmtime(f)) for f, c, said in talks if said]
    rx = [(r['id'], re.compile(r['re'], re.I)) for r in rules['roles']]
    for p in ps:
        d, mine = p['dir'], set(p['dirs'])
        ours = lambda x: x['dir'] and (x['dir'] == d or x['dir'].startswith(d + '/') and x['dir'] in mine)
        p['all'], p['docs'] = [x for x in docs if ours(x)], [x for x in seen if ours(x)]
        p['files'], p['every'] = files_of(d), [d, *(x for x in p['dirs'] if x != d)]
        p['hooks'] = [(f, n) for f in ('.claude/settings.json', '.claude/settings.local.json') for n in [hooks(os.path.join(d, f))] if n]
        p['rel'] = lambda f, d=d: os.path.relpath(f, d)
        known, art = {os.path.relpath(x['path'], d) for x in p['all']}, defaultdict(list)
        named = {f for x in p['all'] if x['role'] in M.RULES for f in re.findall(A.PATH_RE, M.read(x['path'])) if f.endswith('.md') and os.path.isfile(os.path.join(d, f))}      # git에 없어도 지침이 가리키면 이 프로젝트의 문서다
        for f in sorted({f for f in p['files'] if f.endswith('.md')} | named, key=lambda f: (f.count('/'), f)):
            k = next((i for i, r in rx if r.search(f)), None) if f not in known and DOCS.match(f) else None
            if k:
                art[k].append(f)
        p['told'] = sorted(named | {f for f in p['files'] if f.endswith('.md') and f not in known and DOCS.match(f)}, key=lambda f: (f.count('/'), f))[:500]
        p['art'], p['at'] = art, {k: v[0] for k, v in art.items() if k == 'state' or k == 'log' and '/archive/' not in '/' + v[0]}
        p['recent'] = lambda days, mine=mine: sum(c in mine and end - days * 86400 <= at <= end for c, at in when)
        p['bad'], p['top'] = bad, os.path.realpath(os.path.join(config, 'CLAUDE.md'))
        mem = os.path.join(config, 'projects', re.sub(r'[^A-Za-z0-9]', '-', d), 'memory')
        p['memory'] = len([f for f in os.listdir(mem) if f.endswith('.md') and f != 'MEMORY.md']) if os.path.isdir(mem) else 0
    top = dict(dir=None, docs=[x for x in seen if not x['dir']], bad=bad, same=twice, others=ps, talks=talks, at={}, rel=lambda f: f)
    wide = [x for x in seen if not x['dir']]
    habit = [r for r in rules['rules'] if r['find'].startswith('habit_')]
    old = store.get('habits') if again else None
    if not old or old.get('version') != rules['version']:
        for p in ps:
            p['wide'] = wide
        habits(ps, H.works(os.path.join(config, 'projects'), max(r['span'] for r in habit), D.parse_ts(now), re.compile(next(r['run'] for r in habit if 'run' in r)), home), home)
        first = (D.parse_ts(now).astimezone() - timedelta(days=RATED)).date().isoformat()
        old = store['habits'] = dict(version=rules['version'], used={p['key']: sum(d >= first for d in p['on']) for p in ps}, found={p['key']: [x for r in habit for x in FIND[r['find']](p, r)] for p in ps})
    answers(config, store)
    ai = store['ai'] or dict(at=None, groups=[], seen=[])
    for p in [top, *ps]:
        p['ai'], p['names'] = list(N.still(ai['groups'], lines)), {'': '전역', **{q['key']: q['name'] for q in ps}}
    known = set(ai['seen'])
    picks, info, ver, rank = store['picks'], {}, '%s/%s' % (A.VERSION, rules['version']), {r['id']: [g['id'] for g in rules['groups']].index(r['group']) for r in rules['rules']}
    for r in rules['rules']:
        said = [v for k, v in picks.items() if k.split('|')[0] == r['id']]
        n = said.count('wrong')
        info[r['id']] = dict(name=r['name'], to=r['to'], why=r['why'], sure=r['sure'], source=r['source'], group=r['group'], check=r['check'], low=n >= LOW and 2 * n > len(said) + sum(f['rule'] == r['id'] and not f['back'] for f in store['fixed']))

    def find(p):
        out = [x for r in rules['rules'] if r['find'] in FIND and r not in habit for x in FIND[r['find']](p, r)] + [dict(x) for x in old['found'].get(p.get('key'), ())]
        out = [x for x in out if not os.path.isfile(x['path']) or not M.owned(M.read(x['path']))]      # 고쳐도 되돌아가는 문서
        for x in out:
            if info[x['rule']]['low']:
                x['sure'] = '참고'
        return sorted(out, key=lambda x: (x['sure'] == '참고', rank[x['rule']]))
    common = [x for x in docs if not x['dir']]
    out, found = [], {p.get('key', ''): find(p) for p in [top, *ps]}
    moved = carry(store, [x for xs in found.values() for x in xs], {r['id'] for r in rules['rules'] if r['how'] == 'ai'})
    settle(store, [(k, xs, sorted(x['path'] for x in (next((p['all'] for p in ps if p['key'] == k), common)))) for k, xs in found.items()], rules['rules'], {x['path'] for x in docs} - {x['path'] for x in seen}, ver, now)
    for r in rules['rules']:      # 맞은 것은 담은 뒤 고쳐진 것, 틀린 것은 사람이 틀림을 누른 것. 담기만 한 것은 세지 않는다
        info[r['id']].update(right=sum(f['rule'] == r['id'] and not f['back'] for f in store['fixed']), wrong=sum(k.split('|')[0] == r['id'] and v == 'wrong' for k, v in picks.items()))
    used = old.get('used') or {}
    for p in ps:
        got, rows = found[p['key']], tree(p, rules['roles'])
        nxt = target(rows, got, p['rel'], {*p['files'], *(f for fs in p['art'].values() for f in fs)})
        out.append(dict({k: p[k] for k in ('key', 'name', 'dir', 'repo', 'dirs', 'talks', 'memory')}, items=got, used=used.get(p['key'], 0), fixed=mends(store, p['key'], now), now=rows, next=nxt, inside=inside(p, got, rules['parts']),
                        readers=W.find(p['dir'], p['files'], sorted({p['rel'](x['path']) for x in p['all'] if x['path'].endswith('.md')} | set(p['told'])))))
    hot = lambda xs: [x for x in xs if x['sure'] != '참고' and x['pick'] not in ('keep', 'wrong')]
    out.sort(key=lambda p: (min([rank[x['rule']] for x in hot(p['items'])], default=len(rank)), -p['used'], -len(hot(p['items'])), -len(p['items']), p['name']))
    most = max([p['used'] for p in out], default=0)      # 전체 공통은 모든 프로젝트에 걸린다
    order = sorted([(rank[x['rule']], -u, k, x['key']) for k, u, xs in [('', most, found[''])] + [(p['key'], p['used'], p['items']) for p in out] for x in hot(xs)], key=lambda x: x[:2])
    return dict(format=FORMAT, made=now, version=rules['version'], moved=moved, rules=info, groups=rules['groups'], order=[x[2:] for x in order], projects=out, unseen=unseen(ps, home), ai=dict(at=ai['at'], lines=len(lines), new=sum(N.mark(x) not in known for x in lines)),
                common=dict(items=found[''], fixed=mends(store, '', now), rules=sum(x['role'] == 'global' for x in common), chars=sum(len(M.read(x['path'])) for x in common if x['role'] == 'global'),
                            skills=sum(x['path'].endswith('/SKILL.md') for x in common), agents=sum(x['role'] == 'agent' for x in common), hooks=hooks(os.path.join(config, 'settings.json'))))


def mends(store, key, now):
    """이 프로젝트에서 최근에 고쳐진 것. 새것부터"""
    end = D.parse_ts(now)
    return [{k: f[k] for k in ('key', 'rule', 'path', 'note', 'at')} for f in reversed(store['fixed']) if f['project'] == key and not f['back'] and end - timedelta(days=RATED) <= D.parse_ts(f['at'])]


def load(path):
    s = D.load_json(path)
    s = s if isinstance(s, dict) and s.get('format') == FORMAT and isinstance(s.get('picks'), dict) else {}
    h = s.get('habits')
    ai = s.get('ai')
    taken, fixed, left = s.get('taken'), s.get('fixed'), s.get('left')
    full = lambda x, ks: isinstance(x, dict) and all(k in x for k in ks)
    text = lambda v: isinstance(v, str)
    some = lambda v, good: {k: x for k, x in v.items() if good(x)} if isinstance(v, dict) else {}
    return dict(format=FORMAT, marks=some(s.get('marks'), lambda x: isinstance(x, list) and all(map(text, x))), sent=some(s.get('sent'), lambda x: text(x) and D.parse_ts(x)), alias=some(s.get('alias'), lambda x: isinstance(x, list) and len(x) == 2 and all(map(text, x)) and D.parse_ts(x[1])), said=some(s.get('said'), lambda x: full(x, ('what', 'why')) and text(x['why'])), taken={k: t for k, t in taken.items() if full(t, TAKEN)} if isinstance(taken, dict) else {}, left=[k for k in left if isinstance(k, str)] if isinstance(left, list) else [],
                fixed=[f for f in fixed if full(f, FIXED) and D.parse_ts(f['at'])] if isinstance(fixed, list) else [], ai=ai if isinstance(ai, dict) and isinstance(ai.get('groups'), list) and isinstance(ai.get('seen'), list) else None, picks={k: v for k, v in s.get('picks', {}).items() if v in PICKS}, habits=h if isinstance(h, dict) and isinstance(h.get('found'), dict) else None)


def save(path, s):
    fd, tmp = tempfile.mkstemp(prefix='.layout-', dir=os.path.dirname(os.path.abspath(path)))      # mkstemp는 나만 읽게 만든다
    with os.fdopen(fd, 'w', encoding='utf8') as fh:
        json.dump(s, fh, ensure_ascii=False)
    os.replace(tmp, path)


def main(argv=None):
    home = os.path.realpath(os.path.expanduser('~'))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--config', default=os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(home, '.claude'))
    ap.add_argument('--store', required=True, help='사람이 정한 것을 두는 파일')
    ap.add_argument('--docs', help='문서 관리의 저장 파일: 목록에서 뺀 문서를 여기서도 뺀다')
    ap.add_argument('--pick', nargs=2, metavar=('열쇠', '정한것'), help='take 담기 · keep 그대로 두기 · wrong 틀림 · none 되돌리기')
    ap.add_argument('--sent', nargs='+', metavar='열쇠', help='담은 것을 Claude Code에 맡겼음을 적는다')
    ap.add_argument('--plan-json', action='store_true', help='뜻 견주기에서 무엇을 보낼지만 보인다(보내지 않음)')
    ap.add_argument('--run', action='store_true', help='뜻 견주기: 규칙 줄을 Claude에게 보낸다(사용량이 듦)')
    ap.add_argument('--yes', action='store_true', help='--run에서 계획을 보고 동의함')
    ap.add_argument('--expect', help='계획의 digest. 보낼 글이 다르면 보내지 않고 종료 코드 3')
    ap.add_argument('--exclude', action='append', default=[], help='보내지 않을 프로젝트 이름')
    ap.add_argument('--until')
    ap.add_argument('--watch-stdin', action='store_true')
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    if a.watch_stdin:
        D.watch_parent()
    if a.run and not (a.yes and a.expect):
        sys.exit('오류: 뜻 견주기는 계획(--plan-json)을 보고 --yes와 --expect를 함께 줄 때만 합니다')
    now = (D.parse_ts(a.until) if a.until else datetime.now(timezone.utc)).isoformat(timespec='seconds')
    with open(RULES_FILE, encoding='utf8') as fh:
        rules = json.load(fh)
    store, skip = load(a.store), set(M.load(a.docs)['skip'] if a.docs else ())
    if a.plan_json or a.run:
        _, ps, _, _, lines = gather(a.config, skip, home)
        rows, left = N.pick(lines, {p['key'] for p in ps if p['name'] in a.exclude})
        text = N.prompt(rows)
        if a.plan_json:
            count, exe = Counter(x['project'] for x in lines), D.find_claude()
            print(json.dumps(dict(n=len(rows), files=len({r['path'] for r in rows}), left=left, chars=len(text), est_tokens=len(text) + 4000 + 20000, digest=D.digest(text), text=text,
                                  projects=[dict(name=p['name'], n=count[p['key']]) for p in ps if count[p['key']]], common=count[''], claude=exe, claude_error=None if exe else D.no_claude_msg()), ensure_ascii=False))
            return
        if D.digest(text) != a.expect:
            sys.stderr.write('오류: 계획을 본 뒤 보낼 글이 바뀌어 보내지 않았습니다. 계획을 다시 보세요\n')
            sys.exit(3)
        if len(rows) < 2:
            sys.exit('오류: 견줄 규칙이 없습니다')
        try:
            groups = N.read(D.review_runner(text) or '', rows)
        except (RuntimeError, ValueError) as ex:
            sys.exit('오류: %s' % ex)      # 저장하지 않으므로 다시 보낼 수 있다
        first = view(a.config, store, skip, rules, now, home, True)['moved']      # 묶음을 바꾸기 전에 지금 묶음의 줄을 적어 둔다(지난 버전에서 정한 것에는 적힌 것이 없다)
        store['ai'] = dict(at=now, groups=groups, seen=[N.mark(r) for r in rows])
    key, what = a.pick or (None, None)
    if a.pick:      # 정한 것을 넣고 한 번만 읽는다. 저장은 목록에 있는 것을 확인한 뒤에
        for box in ('picks', 'sent', 'said'):      # 사람이 다시 정하면 지난 답은 쓰지 않는다
            store[box].pop(key, None)
        store['alias'] = {k: x for k, x in store['alias'].items() if x[0] != key}
        if what in PICKS:
            store['picks'][key] = what
    for k in a.sent or ():
        if store['picks'].get(k) == 'take':
            store['sent'][k] = now
            store['said'].pop(k, None)
    v = view(a.config, store, skip, rules, now, home, bool(a.pick or a.run or a.sent))
    if a.run:
        v['moved'] = {**{k: v['moved'].get(to, to) for k, to in first.items()}, **v['moved']}
    if a.pick and (what not in (*PICKS, 'none') or key not in {x['key'] for g in [v['common'], *v['projects']] for x in g['items']}):
        sys.exit('오류: 목록에 없는 것입니다. 다시 검사한 뒤 눌러 주세요')
    save(a.store, store)
    print(json.dumps(v, ensure_ascii=False))


if __name__ == '__main__':
    main()
