"""구조 보기 — agent_doctor.py가 부른다.

build_links(files): 파일끼리(md 링크·경로 표기·파일 이름 언급)와 코드에서 md를 가리키는 곳을 계산한다.
render_structure(...): tree.html(계정·플러그인·프로젝트 → 폴더 → 파일, 접기·펼치기)과
files/<id>.html(파일 상세: 정보·연결·빼면 영향·지적 줄을 표시한 본문)을 만든다. JavaScript 없이 열린다.
"""
import bisect, hashlib, html, math, os, re
from collections import Counter, defaultdict

HOME = os.path.expanduser('~')
E = html.escape
CODE_EXT = ('.ts', '.tsx', '.js', '.mjs', '.cjs', '.py', '.sh', '.json', '.yml', '.yaml', '.gd', '.go', '.rs', '.java', '.kt', '.swift', '.html', '.css', '.toml')
SKIP = {'node_modules', '.git', 'dist', 'build', 'release', 'out', '.venv', 'venv', 'vendor', '.next', 'coverage', 'reports', '__pycache__'}


PROTECTED = ('Desktop', 'Documents', 'Downloads')  # macOS가 앱마다 접근 허용을 묻는 홈 폴더


def protected(p):
    """그 경로가 문서·데스크톱·다운로드 폴더 안인가(글자로만 본다)"""
    p = os.path.normpath(os.path.abspath(os.path.expanduser(p)))
    return any(p.startswith(os.path.join(HOME, d) + os.sep) for d in PROTECTED)


def real(p):
    """실제 경로(심볼릭 링크를 푼 것). 단 문서·데스크톱·다운로드 안이면 디스크를 건드리지 않고 글자로만 정리한다
    — 건드리면 macOS가 앱에 접근 허용을 묻는다. 대화 기록에 적힌 경로를 셀 때 쓴다"""
    if not p:
        return os.path.realpath(p)
    return os.path.normpath(os.path.abspath(os.path.expanduser(p))) if protected(p) else os.path.realpath(p)


def fid(path):
    return hashlib.sha1(os.path.realpath(path).encode()).hexdigest()[:12]


def short(p):
    return p.replace(HOME, '~')


def aliases(path):
    """번호로 시작하는 파일(예: docs/adr/0012-tab-recording.md)을 가리키는 번호 표기: ADR-0012, ADR-12, ADR 0012"""
    m = re.match(r'^(\d{3,4})-', os.path.basename(path))
    if not m:
        return []
    n = m.group(1)
    return [f'ADR-{n}', f'ADR {n}', f'ADR-{int(n)}', f'ADR{n}']


def key_pattern(keys):
    """이름 여러 개 중 하나와 맞는 곳(뒤가 낱말 글자가 아닌 곳)을 찾는 정규식.
    이름들을 길이순으로 이어 붙인 것(가장 긴 이름부터 시도)과 결과가 같지만, 앞글자가 같은 이름끼리 나무 모양으로 묶어
    글자 위치마다 이름 수만큼 시도하지 않는다(이름 수백 개 × 코드 수십만 줄에서 수십 배 빠름)."""
    trie = {}
    for k in keys:
        node = trie
        for ch in k:
            node = node.setdefault(ch, {})
        node[''] = True  # 여기서 끝나는 이름

    def emit(node):
        alts = []
        for ch in sorted(c for c in node if c):
            lit, cur = ch, node[ch]
            while len(cur) == 1 and '' not in cur:  # 갈래 없는 사슬은 글자 하나로 합쳐 깊이를 줄인다
                (c2, cur), = cur.items()
                lit += c2
            alts.append(re.escape(lit) + emit(cur))
        if '' in node:
            alts.append('')  # 끝나는 것은 맨 뒤: 더 긴 이름을 먼저 시도한다
        if not alts or alts == ['']:
            return ''
        return '(?:' + '|'.join(alts) + ')'
    return re.compile(emit(trie) + r'(?![A-Za-z0-9_-])')


RULE_SAME_MIN = 6   # 늘 읽는 규칙 파일의 줄은 기호·띄어쓰기를 뺀 글자가 이만큼이면 통째로 같을 때 겹친 것으로 본다


def scope_dir(p):
    """그 지시 문서가 읽히는 폴더: 계정 것은 '' (모든 곳), 프로젝트 것은 그 폴더, 어디서 읽히는지 모르는 문서는 None"""
    p = os.path.abspath(os.path.expanduser(p)).replace(os.sep, '/')
    home = os.path.abspath(os.path.expanduser('~')).replace(os.sep, '/')
    if p.startswith(home + '/.claude/'):
        return None if p.startswith(home + '/.claude/projects/') else ''
    if '/.claude/' in p:
        return p.split('/.claude/')[0]
    return os.path.dirname(p) if os.path.basename(p) in ('CLAUDE.md', 'CLAUDE.local.md', 'AGENTS.md') else None


def apart(paths):
    """같은 규칙이 적힌 파일들이 서로 따로 읽히나: 한 곳에만 남기면 다른 곳에서는 그 규칙을 못 읽게 되면 True.
    한 파일의 폴더가 나머지를 모두 품으면(계정 공통, 위 폴더) 한 곳에 남겨도 된다. 모르는 문서가 섞이면 False"""
    ds = {scope_dir(p) for p in paths}
    if None in ds or len(ds) < 2:
        return False
    return not any(all(d == '' or x == d or x.startswith(d + '/') for x in ds) for d in ds)


def dup_pairs(gs, threshold, cap=2000, progress=None):
    """거의 같은 줄의 짝 (n, m, 비율) — n < m, n·m 순서. gs: 줄마다 글자 3개 묶음 집합.
    조건(예전과 같음): 너무 흔한 묶음(cap 줄 이상에 나옴)을 뺀 공유 묶음 수가 기준×줄 묶음 수×0.5 이상이고, 묶음 비율(Jaccard)이 기준 이상.
    세는 일은 번호순 목록을 잘라 Counter에 통째로 넘겨(C로 셈) 줄마다 파이썬으로 하나씩 거르지 않는다."""
    freq = Counter(x for g in gs for x in g)
    idx = defaultdict(list)  # 흔하지 않은 묶음 → 그 묶음이 있는 줄(번호순)
    for n, g in enumerate(gs):
        for x in g:
            if freq[x] < cap:
                idx[x].append(n)
    out = []
    for n, u in enumerate(gs):
        if progress and n % 500 == 0:
            progress(n, len(gs))
        cnt = Counter()
        for x in u:
            post = idx.get(x)
            if post and post[-1] > n:
                cnt.update(post[bisect.bisect_right(post, n):])
        need = threshold * len(u) * 0.5
        for m in sorted(m for m, sh in cnt.items() if sh >= need):
            v = gs[m]
            j = len(u & v) / len(u | v)
            if j >= threshold:
                out.append((n, m, j))
    return out


def build_links(files, progress=None):
    """f['out']: 이 파일이 가리키는 파일, f['in']: 이 파일을 가리키는 md, f['code_in']: 이 파일을 가리키는 코드 위치"""
    by_real = {f['real']: f for f in files}
    by_root_name = defaultdict(lambda: defaultdict(list))
    for f in files:
        f['out'], f['in'], f['code_in'] = set(), set(), []
        if f.get('root'):
            by_root_name[f['root']][os.path.basename(f['path'])].append(f)
    alias_pats = defaultdict(list)
    for g in files:
        if g.get('root') and aliases(g['path']):
            alias_pats[g['root']].append((g, [re.compile(re.escape(a) + r'(?!\d)') for a in aliases(g['path'])]))
    for fi, f in enumerate(files):
        if progress and fi % 200 == 0:
            progress('문서 사이 연결', fi, len(files))
        root = f.get('root')
        bases, d = [], os.path.dirname(f['path'])
        while root and d.startswith(root) and d not in bases:
            bases.append(d)
            d = os.path.dirname(d)
        if not bases:
            bases = [os.path.dirname(f['path'])]
        body = f.get('check_body', f.get('body', ''))
        cands = set(m.group(1) for m in re.finditer(r'\]\(([^)\s#]+)', body))
        cands |= set(m.group(1) for m in re.finditer(r'`([^`\s]+\.md)`', body))
        cands |= set(m.group(1) for m in re.finditer(r'(?<![A-Za-z0-9_/.-])((?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+\.md)(?![A-Za-z0-9_])', body))  # 뒤에 한글 조사가 붙어도 셈
        for c in cands:
            if re.match(r'^[a-z]+:', c):
                continue
            c = os.path.expanduser(c)
            hit = None
            for b in ([''] if c.startswith('/') else bases):
                rp = real(os.path.join(b, c)) if b else real(c)
                if rp in by_real:
                    hit = rp
                    break
            if not hit and root and '/' not in c:  # 파일 이름만 쓴 경우, 그 작업 폴더에 하나뿐이면 그것
                same = by_root_name[root].get(c, [])
                if len(same) == 1:
                    hit = same[0]['real']
            if hit and hit != f['real']:
                f['out'].add(hit)
                by_real[hit]['in'].add(f['real'])
        if root:
            for g, pats in alias_pats[root]:  # 번호로 시작하는 파일만(ADR-0012 등) — 같은 작업 폴더의 모든 짝을 보지 않는다
                if g is not f and any(p.search(body) for p in pats):
                    f['out'].add(g['real'])
                    g['in'].add(f['real'])
    roots = sorted({f['root'] for f in files if f.get('root')})
    for ri, root in enumerate(roots):
        if progress:
            progress('코드에서 문서를 가리키는 곳', ri, len(roots))
        keys, ktype = {}, {}
        mine = [f for f in files if f.get('root') == root]
        names = defaultdict(int)
        for f in mine:
            names[os.path.basename(f['path'])] += 1
        for f in mine:
            keys[os.path.relpath(f['path'], root)] = f
            ktype[os.path.relpath(f['path'], root)] = '경로'
            if names[os.path.basename(f['path'])] == 1:  # 같은 이름이 여럿이면 이름만으로는 어느 파일인지 모른다
                keys.setdefault(os.path.basename(f['path']), f)
                ktype.setdefault(os.path.basename(f['path']), '이름만')
                stem = os.path.splitext(os.path.basename(f['path']))[0]
                if '-' in stem and len(stem) >= 8:
                    keys.setdefault(stem, f)
                    ktype.setdefault(stem, '이름만')
            for a in aliases(f['path']):
                keys.setdefault(a, f)
                ktype.setdefault(a, '번호')
        if not keys:
            continue
        pat = key_pattern(keys)  # 가장 긴 이름부터 맞춤, 뒤에 한글 조사가 붙어도 셈
        for dp, dn, fn in os.walk(root):
            dn[:] = [x for x in dn if x not in SKIP and not (x.startswith('.') and x not in ('.github', '.claude')) and not os.path.exists(os.path.join(dp, x, '.git'))]
            for name in fn:
                if not name.endswith(CODE_EXT):
                    continue
                p = os.path.join(dp, name)
                try:
                    if os.path.getsize(p) > 2_000_000:
                        continue
                    text = open(p, encoding='utf8', errors='ignore').read()
                except OSError:
                    continue
                for i, ln in enumerate(text.split('\n'), 1):
                    for m in pat.finditer(ln):
                        tgt = keys[m.group(0)]
                        seen = tgt.setdefault('_seen', set())
                        if (p, i) in seen:  # 같은 줄에서 여러 번 일치해도 한 곳
                            continue
                        seen.add((p, i))
                        if len(tgt['code_in']) < 400:
                            tgt['code_in'].append((short(p), i, ln.strip()[:120], ktype[m.group(0)]))
                        else:
                            tgt['code_in_over'] = tgt.get('code_in_over', 0) + 1


def badge(text, strong=False):
    return f'<span class="bd{" st" if strong else ""}">{E(str(text))}</span>'


STRUCT_CSS = '''.bd{display:inline-block;border:1px solid var(--grid);border-radius:10px;padding:0 7px;font-size:11px;margin-left:4px;color:var(--text-secondary)}
.bd.st{border-color:var(--series-1);color:var(--series-1);font-weight:600}
details{margin-left:14px} details>summary{cursor:pointer;padding:2px 0} .leaf{margin-left:30px;padding:2px 0}
.leaf a{text-decoration:none} .src{font:12px/1.5 ui-monospace,monospace;border:1px solid var(--grid);border-radius:8px;overflow:auto}
.src div{white-space:pre-wrap;padding:0 8px} .src .n{display:inline-block;width:44px;color:var(--text-secondary);user-select:none}
.src .hit{background:color-mix(in srgb,var(--series-1) 14%,transparent)} .src .why{display:block;margin-left:52px;color:var(--series-1);font-size:11px}
.legend span{margin-right:12px}'''

KIND_ORDER = {'규칙': 0, 'skill': 1, '에이전트': 2, '메모리': 3, '문서': 4}
CAT_NAME = {'unused': '쓰지 않음', 'duplicate': '중복', 'inaccurate': '정확하지 않음', 'vague': '모호함', 'unneeded': '정리 후보'}


def auto_loaded(f):
    """세션마다 자동으로 실리는 파일(구조상): 규칙 파일(CLAUDE.md·rules)과 메모리 색인"""
    return f['kind'] == '규칙' or (f['kind'] == '메모리' and os.path.basename(f['path']) == 'MEMORY.md')


def rec_badge(f):
    """자동 실림 세션 수를 판정할 수 있나: 대화 기록이 없거나, 기록에 자동 실림 정보가 없으면 숫자 대신 그 사실"""
    if not f.get('talked', True):
        return '대화 기록 없음(자동 실림·읽힘 판정 불가)'
    if not f.get('has_instr', True):
        return '기록에 자동 실림 정보 없음(옛 형식)'
    return None


def nav():
    return ('<div class="sub"><a href="../index.html">요약</a> · <a href="../tree.html">구조 보기</a> · <a href="../details/criteria.html">점검 기준</a> · 점검 종류: '
            + ' · '.join(f'<a href="../details/{c}.html">{n}</a>' for c, n in CAT_NAME.items()) + '</div>')


def render_structure(out, files, plugins, F, page, settings_files=()):
    idmap = {short(f['path']): fid(f['path']) for f in files}
    idmap.update({short(s['path']): fid(s['path']) for s in settings_files})
    os.makedirs(os.path.join(out, 'files'), exist_ok=True)
    by_file = defaultdict(list)
    for x in F:
        by_file[x['file']].append(x)
    css = f'<style>{STRUCT_CSS}</style>'
    nflag = lambda f: len(by_file.get(short(f['path']), []))

    def summ(label, fs):
        n, auto, rd, fl = len(fs), sum(1 for f in fs if f['loaded']), sum(1 for f in fs if f['reads']), sum(nflag(f) for f in fs)
        return (f'<summary><b>{E(label)}</b>{badge(f"md {n}")}' + (badge(f'자동 {auto}') if auto else '') + badge(f'읽힌 {rd}')
                + (badge(f'지적 {fl}', True) if fl else '') + '</summary>')

    def line(f):
        fl = nflag(f)
        refs = len(f['in']) + len(f['code_in']) + f.get('code_in_over', 0)
        auto = (badge(f"자동으로 실림 · 기록 {f['loaded']}세션") if f['loaded'] else badge('자동으로 실림')) if auto_loaded(f) else (badge(f"자동 {f['loaded']}세션") if f['loaded'] else '')
        readb = badge(f"읽힘 {f['reads']}") if f['reads'] else ('' if auto_loaded(f) else badge('읽힌 적 없음'))
        if rec_badge(f) and not f['loaded'] and not f['reads']:
            auto, readb = (badge('자동으로 실림') if auto_loaded(f) else ''), badge('대화 기록 없음' if not f.get('talked', True) else '자동 실림 정보 없음')
        tags = (badge(f['kind']) + auto + readb + badge(f"{f['lines']}줄") + (badge(f'참조하는 곳 {refs}') if refs else '') + (badge(f'지적 {fl}', True) if fl else ''))
        return f'<div class="leaf" data-path="{E(short(f["path"]))}" data-flag="{fl}"><a href="files/{fid(f["path"])}.html">{E(os.path.basename(f["path"]))}</a>{tags}</div>'

    def folder_tree(fs, root):
        t = {}
        for f in fs:
            node = t
            for p in os.path.relpath(f['path'], root).split(os.sep)[:-1]:
                node = node.setdefault(p, {})
            node.setdefault('__files__', []).append(f)

        def all_files(node):
            res = list(node.get('__files__', []))
            for k, v in node.items():
                if k != '__files__':
                    res += all_files(v)
            return res

        def walk(node, depth):
            h = ''.join(line(f) for f in sorted(node.get('__files__', []), key=lambda f: (KIND_ORDER.get(f['kind'], 9), f['path'])))
            for k in sorted(x for x in node if x != '__files__'):
                h += f'<details{" open" if depth < 1 else ""}>' + summ(k + '/', all_files(node[k])) + walk(node[k], depth + 1) + '</details>'
            return h
        return walk(t, 0)

    body = ('<h1>구조 보기</h1><p class="sub">계정 · 플러그인 · 프로젝트별로 md 파일이 어디에 어떻게 놓였는지. 폴더를 눌러 펼친다. 파일을 누르면 본문·연결·지적 줄이 보인다.</p>'
            '<p class="legend cap"><span>' + badge('규칙') + ' 종류</span><span>' + badge('자동 n세션') + ' 대화에 자동으로 실린 세션 수</span><span>'
            + badge('읽힘 n') + ' 대화에서 Read된 횟수</span><span>' + badge('참조하는 곳 n') + ' 이 파일을 참조하는 md·코드 줄 수</span><span>' + badge('지적 n', True) + ' 점검 지적</span></p>')
    body += ('<p><input id="q" placeholder="파일 이름·경로·프로젝트로 찾기 (예: my-app/CLAUDE.md)" style="width:380px;padding:6px 10px;border:1px solid var(--grid);border-radius:8px;background:transparent;color:inherit">'
             ' <label class="cap"><input type="checkbox" id="qf"> 지적 있는 것만</label> <span class="cap" id="qn"></span></p>'
             '<script>function qrun(){var q=document.getElementById("q").value.trim().toLowerCase(),only=document.getElementById("qf").checked,n=0;'
             'document.querySelectorAll(".leaf").forEach(function(e){var s=((e.getAttribute("data-path")||"")+" "+e.textContent).toLowerCase();'
             'var ok=(!q||s.indexOf(q)>=0)&&(!only||+(e.getAttribute("data-flag")||0)>0);e.style.display=ok?"":"none";'
             'if(ok&&(q||only)){n++;for(var p=e.parentElement;p;p=p.parentElement){if(p.tagName==="DETAILS")p.open=true}}});'
             'document.getElementById("qn").textContent=(q||only)?n+"개":"";}'
             'document.getElementById("q").addEventListener("input",qrun);document.getElementById("qf").addEventListener("change",qrun);</script>')
    acct = [f for f in files if f['scope'] == '계정']
    body += '<details open>' + summ('계정 (~/.claude)', acct)
    for grp in ('규칙', 'skill', '에이전트', '메모리'):
        fs = [f for f in acct if f['kind'] == grp]
        if not fs:
            continue
        if grp == '메모리':
            byp = defaultdict(list)
            for f in fs:
                byp[os.path.basename(os.path.dirname(os.path.dirname(f['path'])))].append(f)
            body += '<details>' + summ('메모리 (프로젝트별)', fs) + ''.join('<details>' + summ(k, v) + ''.join(line(f) for f in sorted(v, key=lambda f: f['path'])) + '</details>' for k, v in sorted(byp.items())) + '</details>'
        else:
            body += '<details>' + summ(grp, fs) + ''.join(line(f) for f in sorted(fs, key=lambda f: f['path'])) + '</details>'
    body += ''.join(f'<div class="leaf" data-path="{E(short(s["path"]))}" data-flag="{len(by_file.get(short(s["path"]), []))}"><a href="files/{fid(s["path"])}.html">{E(os.path.basename(s["path"]))}</a>{badge("설정·hook")}</div>' for s in settings_files if s['scope'] == '계정')
    body += '</details>'
    body += ('<details><summary><b>플러그인 (켜진 것)</b>' + badge(f'{len(plugins)}개') + '</summary>' + ''.join(
        f'<div class="leaf">{E(p["name"])}' + badge(f"skill {p['skills']}") + badge(f"에이전트 {p['agents']}") + badge(f"hook {p['hooks']}") + badge(f"호출 {p['used']}", p['used'] == 0) + '</div>'
        for p in sorted(plugins, key=lambda p: -p['skills'])) + '</details>')
    projs = defaultdict(list)
    for f in files:
        if f['scope'] == '프로젝트':
            projs[(f['project'], f['root'])].append(f)
    for (name, root), fs in sorted(projs.items()):
        sets = ''.join(f'<div class="leaf" data-path="{E(short(s["path"]))}" data-flag="{len(by_file.get(short(s["path"]), []))}"><a href="files/{fid(s["path"])}.html">{E(os.path.relpath(s["path"], root))}</a>{badge("설정·hook")}' + (badge(f'지적 {len(by_file.get(short(s["path"]), []))}', True) if by_file.get(short(s['path'])) else '') + '</div>' for s in settings_files if s.get('root') == root)
        body += '<details open>' + summ(f'{name}  ({short(root)})', fs) + sets + folder_tree(fs, root) + '</details>'
    open(os.path.join(out, 'tree.html'), 'w', encoding='utf8').write(page('구조 보기', css + body, 'index.html'))

    by_real = {f['real']: f for f in files}
    for f in files:
        fl = by_file.get(short(f['path']), [])
        at_line = defaultdict(list)
        for x in fl:
            at_line[int(x['line'] or 0)].append(x)
        ncode = len(f['code_in']) + f.get('code_in_over', 0)
        is_rec = lambda pth: '/docs/' in pth  # docs 아래는 기록 파일(소스의 html은 코드)
        strong = [c for c in f['code_in'] if c[3] != '이름만' and not is_rec(c[0])]
        weak = [c for c in f['code_in'] if c[3] == '이름만' and not is_rec(c[0])]
        recs = [c for c in f['code_in'] if is_rec(c[0])]
        nfiles = lambda cs: len({c[0] for c in cs})
        rb = rec_badge(f)
        nl = len({x['line'] or ('*' + x['text'][:40]) for x in fl})
        flist = ''
        if fl:
            flist = (f'<h2>지적 {len(fl)}건</h2><p class="cap">서로 다른 줄 {nl}줄. 줄 번호를 누르면 본문의 그 줄로 간다.</p><ul>'
                     + ''.join(f'<li>' + (f'<a href="#L{x["line"]}">{x["line"]}줄</a>' if x['line'] else '파일 전체') + f' <b>{E(CAT_NAME.get(x["cat"], x["cat"]))}</b>: {E(x["why"])}</li>'
                               for x in sorted(fl, key=lambda x: (int(x['line'] or 0), x['cat']))[:200]) + ('<li>… (전체는 점검 종류의 CSV)</li>' if len(fl) > 200 else '') + '</ul>')
        breaks = len(f['in']) + len(strong)
        info = (f'<h1>{E(os.path.basename(f["path"]))}</h1><div class="sub"><code>{E(short(f["path"]))}</code></div><p>'
                + badge(f['scope']) + badge(f['project']) + badge(f['kind']) + badge(f"{f['lines']}줄") + (badge('자동으로 실림(세션마다)') if auto_loaded(f) else '')
                + (badge(rb) if rb else badge(f"기록상 자동으로 실린 세션 {f['loaded']}") + badge(f"대화에서 읽힘 {f['reads']}"))
                + badge(f'지적 {len(fl)}건 / {nl}줄', bool(fl)) + '</p>'
                + flist
                + f'<h2>빼면 영향</h2><p><b>빼면 깨지는 연결 {breaks}곳</b>(md {len(f["in"])}개 + 경로·번호로 가리키는 코드 {len(strong)}곳). '
                + ('세션마다 자동으로 실리는 파일이라 빼면 그 규칙이 사라진다. ' if auto_loaded(f) or f['loaded'] else '')
                + ('빼도 깨지는 연결이 없다.' if not breaks and not (auto_loaded(f) or f['loaded']) else '빼기 전에 아래 목록을 먼저 고친다.') + '</p>'
                + f'<p class="cap">이 파일을 참조하는 곳: md <b>{len(f["in"])}</b>개 · 코드(경로·번호로 가리킴) <b>{len(strong)}</b>곳(파일 {nfiles(strong)}개) · 이름만 일치 <b>{len(weak)}</b>곳(약함) · docs 아래 기록 파일 <b>{len(recs)}</b>곳</p>')
        if f['in']:
            info += '<h2>이 파일을 가리키는 md</h2><ul>' + ''.join(f'<li><a href="{fid(r)}.html">{E(short(by_real[r]["path"]))}</a></li>' for r in sorted(f['in'])) + '</ul>'
        if f['code_in']:
            for title, cs in (('코드(경로·번호로 가리킴)', strong), ('이름만 일치(약함 — 같은 이름의 다른 것일 수 있음)', weak), ('docs 아래 기록 파일', recs)):
                if cs:
                    lst = '<ul>' + ''.join(f'<li><code>{E(c[0])}:{c[1]}</code> {E(c[2])}</li>' for c in cs[:40]) + ('<li>…</li>' if len(cs) > 40 else '') + '</ul>'
                    if title.startswith('코드'):
                        info += f'<h2>이 파일을 참조하는 {title} ({len(cs)}곳)</h2>' + lst
                    else:  # 약한 일치·기록 파일은 접어 둔다
                        info += f'<details><summary><b>이 파일을 참조하는 {title} ({len(cs)}곳)</b></summary>' + lst + '</details>'
        if f['out']:
            info += '<h2>이 파일이 가리키는 md</h2><ul>' + ''.join(f'<li><a href="{fid(r)}.html">{E(short(by_real[r]["path"]))}</a></li>' for r in sorted(f['out'])) + '</ul>'
        if at_line.get(0):
            info += '<h2>파일 전체에 대한 지적</h2><ul>' + ''.join(f'<li><b>{E(CAT_NAME.get(x["cat"], x["cat"]))}</b>: {E(x["why"])}</li>' for x in at_line[0]) + '</ul>'
        src = []
        for i, ln in enumerate(f['body'].split('\n'), 1):
            hits = at_line.get(i, [])
            dup = [x for x in hits if x['cat'] == 'duplicate']
            why = ''.join(f'<span class="why">↑ {E(CAT_NAME.get(x["cat"], x["cat"]))}: {E(x["why"])}</span>' for x in hits if x['cat'] != 'duplicate')
            if dup:
                links = []
                for x in dup:
                    m = re.match(r'(\S+):(\d+) 와', x['why'])
                    if m:
                        links.append(f'<a href="{idmap[m.group(1)]}.html#L{m.group(2)}">{E(os.path.basename(m.group(1)))}:{m.group(2)}</a>' if m.group(1) in idmap else E(m.group(1)))
                why += '<span class="why">↑ 중복: ' + (links[0] if links else '') + (f' 외 {len(links) - 1}곳 — ' + ', '.join(links[1:6]) + (' …' if len(links) > 6 else '') if len(links) > 1 else '') + '</span>'
            cls = ' class="hit"' if hits else ''
            src.append(f'<div id="L{i}"{cls}><span class="n">{i}</span>{E(ln)}{why}</div>')
        info += '<h2>본문 (지적 줄 표시)</h2><div class="src">' + ''.join(src) + '</div>'
        open(os.path.join(out, 'files', f'{fid(f["path"])}.html'), 'w', encoding='utf8').write(page(os.path.basename(f['path']), nav() + css + info))
    for s in settings_files:
        fl = by_file.get(short(s['path']), [])
        try:
            body_s = open(s['path'], encoding='utf8', errors='ignore').read()
        except OSError:
            body_s = ''
        marks = defaultdict(list)
        for x in fl:
            m = re.search(r': (\S+)$', x['text'])
            name = os.path.basename(m.group(1)) if m else ''
            for i, ln in enumerate(body_s.split('\n'), 1):
                if name and name in ln:
                    marks[i].append(x)
        src = ''.join(f'<div id="L{i}"' + (' class="hit"' if marks.get(i) else '') + f'><span class="n">{i}</span>{E(ln)}'
                      + ''.join(f'<span class="why">↑ {E(CAT_NAME.get(x["cat"], x["cat"]))}: {E(x["why"])}</span>' for x in marks.get(i, [])) + '</div>'
                      for i, ln in enumerate(body_s.split('\n'), 1))
        info = (f'<h1>{E(os.path.basename(s["path"]))}</h1><div class="sub"><code>{E(short(s["path"]))}</code></div><p>' + badge(s['scope']) + badge(s['project']) + badge('설정·hook') + badge(f'지적 {len(fl)}', bool(fl)) + '</p>'
                + ('<h2>지적</h2><ul>' + ''.join(f'<li><b>{E(CAT_NAME.get(x["cat"], x["cat"]))}</b>: {E(x["text"])} — {E(x["why"])}</li>' for x in fl) + '</ul>' if fl else '')
                + '<h2>본문 (지적 줄 표시)</h2><div class="src">' + src + '</div>')
        open(os.path.join(out, 'files', f'{fid(s["path"])}.html'), 'w', encoding='utf8').write(page(os.path.basename(s['path']), nav() + css + info))
    return idmap
