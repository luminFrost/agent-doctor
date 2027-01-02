#!/usr/bin/env python3
"""정답 시험: 가짜 PC(build_fixture)를 만들고 agent_doctor을 그 가짜 홈으로 돌려, 심어 둔 경우마다 기대와 비교한다.
  python3 tests/run_golden.py        → 표 출력 + tests/golden-report.md, 하나라도 실패하면 종료 코드 1
경우: must = 반드시 잡아야 함(놓치면 실패) · must_not = 잡으면 안 됨(잡으면 오탐) · metric = 숫자·대상이 맞아야 함"""
import csv, glob, html, json, os, re, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import build_fixture

WORK = os.environ.get('GOLDEN_WORK') or os.path.join(HERE, '_work')  # 다른 곳(임시 폴더 등)에서도 돌려 볼 수 있게
ALPHA = r'(project/alpha|wt/alpha-wt)/'  # 같은 저장소의 두 작업 폴더 중 어느 쪽이든

CASES = [  # (id, 점검, 기대, 파일 정규식, 내용 정규식, 설명)
    ('G01', 'inaccurate', 'must', ALPHA + r'CLAUDE\.md$', r'npm run nope', 'package.json에 없는 npm 스크립트'),
    ('G02', 'inaccurate', 'must_not', ALPHA + r'CLAUDE\.md$', r'"build"', '있는 npm 스크립트(build)'),
    ('G03', 'inaccurate', 'must', ALPHA + r'CLAUDE\.md$', r'docs/missing\.md', '없는 파일을 가리킴'),
    ('G04', 'inaccurate', 'must_not', '.', r'/content/guide', '사이트 주소 링크는 파일이 아님'),
    ('G05', 'inaccurate', 'must', ALPHA + r'\.claude/settings\.json$', r'gone\.js', 'hook 스크립트가 없음'),
    ('G06', 'inaccurate', 'must_not', '.', r'ok\.js', '있는 hook 스크립트'),
    ('G07', 'inaccurate', 'must_not', '.', r'x\.sh', '있는지 먼저 확인하는 hook(조건문)'),
    ('G08', 'inaccurate', 'must', ALPHA + r'docs/read\.md$', r'gone\.md', '읽힌 문서의 깨진 링크'),
    ('G09', 'inaccurate', 'must', r'project/gamma/CLAUDE\.md$', r'src/none\.ts', '대화 기록 없는 프로젝트(gamma)의 문제'),
    ('G10', 'vague', 'must', ALPHA + r'CLAUDE\.md$', r'알아서', '기준 없는 말'),
    ('G11', 'vague', 'must_not', '.', r'시즌 판 자료가 필요하면', '조건이 앞에 있는 "필요하면"'),
    ('G12', 'unneeded', 'must', ALPHA + r'CLAUDE\.md$', r'2회차', '규칙 안 이력(날짜·회차)'),
    ('G13', 'unneeded', 'must', ALPHA + r'CLAUDE\.md$', r'3회 연속', '규칙 안 이력("n회 연속 FAIL")'),
    ('G14', 'unneeded', 'must_not', r'memory/x\.md$', r'.', '메모리의 이유 절 날짜'),
    ('G15', 'duplicate', 'must', ALPHA + r'\.claude/rules/dev\.md$|project/beta/CLAUDE\.md$', r'호출자와 피호출자', '서로 다른 프로젝트의 같은 규칙'),
    ('G16', 'duplicate', 'must_not', '.', r'새로 만들기 전에', 'HTML 주석 안의 줄'),
    ('G17', 'duplicate', 'must_not', ALPHA + r'\.claude/rules/dev\.md$', r'^// ', '코드 블록 안의 줄'),
    ('G18', 'duplicate', 'must_not', '.', r'alpha-wt/.*(project/alpha/)|project/alpha/.*(alpha-wt/)', '같은 저장소 작업 폴더 사본끼리'),
    ('G19', 'duplicate', 'must_not', '.', r'originSessionId', '메모리 머리말'),
    ('G20', 'unused', 'must', '.', r'dead-skill', '한 번도 안 쓴 skill'),
    ('G21', 'unused', 'must_not', '.', r'used-skill', '슬래시 명령으로 쓴 skill'),
    ('G22', 'unused', 'must', '.', r'plug-dead', '한 번도 안 쓴 플러그인'),
    ('G23', 'unused', 'must_not', '.', r'plug-mcp', 'MCP 도구로 쓴 플러그인'),
    ('G24', 'unused', 'must', ALPHA + r'docs/old$', r'.', '하나도 안 읽힌 문서 폴더'),
    ('G25', 'unused', 'must_not', ALPHA + r'docs/mixed$', r'.', '일부는 읽힌 문서 폴더'),
    ('G26', 'unused', 'must_not', '.', r'korean\.py', '출력 없는 hook(기록이 없어도 쓰지 않음 아님)'),
    ('G28', 'inaccurate', 'must_not', '.', r'"(build|test)[^"]+" 스크립트', '스크립트 이름 뒤에 붙은 조사·마침표(build를, test.)'),
    ('G29', 'unused', 'must', '.', r'hook은 돌지만', 'hook만 돌고 skill은 안 쓰는 플러그인은 따로 알림'),
    ('G27', 'inaccurate', 'must_not', '.', r'course/detail\.html', '하위 폴더(템플릿 등)를 기준으로 짧게 쓴 경로는 저장소 안에 있으면 문제 아님'),
    ('G30', 'duplicate', 'must', r'project/beta/CLAUDE\.md$', r'호출자와 피호출자', '중복 짝의 한쪽(beta)에도 지적'),
    ('G31', 'duplicate', 'must', ALPHA + r'\.claude/rules/dev\.md$', r'호출자와 피호출자', '중복 짝의 다른 쪽(alpha dev.md)에도 지적'),
    ('G32', 'inaccurate', 'must', r'project/beta/CLAUDE\.md$', r'기록 속 언급', '"삭제함" 문장 속 경로는 기록 속 언급으로 따로'),
    ('G33', 'inaccurate', 'must_not', ALPHA + r'CLAUDE\.md$', r'기록 속 언급.*docs/missing|docs/missing.*기록 속 언급', '지시 문장의 없는 경로는 기록 속 언급이 아님'),
    ('G34', 'vague', 'must_not', '.', r'부적절한', '낱말의 일부(부적절한 → 적절한)'),
    ('G35', 'vague', 'must_not', '.', r'필요한가, 필요하면', '같은 줄 앞에 조건(필요한가)이 있는 "필요하면"'),
    ('G36', 'vague', 'must', ALPHA + r'CLAUDE\.md$', r'필요 시', '"필요 시"'),
    ('G37', 'vague', 'must', ALPHA + r'CLAUDE\.md$', r'Properly', '영어 대문자로 시작'),
    ('G38', 'unneeded', 'must', ALPHA + r'\.claude/rules/dev\.md$', r'70번에 1번 실패', '줄 끝 괄호 속 이력(n번 실패)'),
    ('G39', 'unneeded', 'must_not', '.', r'최대 3회', '규칙인 괄호(최대 3회)는 이력 아님'),
    ('G40', 'unused', 'must_not', r'project/plugsrc', r'.', '켜진 플러그인의 원본 저장소 폴더'),
    ('G41', 'unused', 'must', '.', r'main-only', '다른 작업 폴더에만 있는 에이전트도 점검(안 썼으면 쓰지 않음)'),
    ('G43', 'unused', 'must', r'synced-one/SKILL\.md$', r'syncClaudeAiSkills', '동기화 skill은 끄는 방법(claude.ai·syncClaudeAiSkills)을 함께'),
    ('G44', 'vague', 'must_not', '.', r'필요하면 backend', '표 행 안의 낱말'),
    ('G45', 'vague', 'must_not', '.', r'손대면 되도록', '"~하면 되도록"(가능한 한의 뜻이 아님)'),
    ('G46', 'vague', 'must_not', r'synced-one', r'.', '동기화 skill 본문(사용자가 고칠 수 없음)'),
    ('G47', 'unused', 'must_not', '.', r'delta-dead', '대화 기록이 응답 1개뿐인 대상은 판정 불가'),
    ('G48', 'unused', 'must_not', r'project/gamma', r'.', '대화 기록 없는 대상의 폴더는 판정 불가'),
    ('G49', 'unused', 'must', ALPHA + r'docs/written$', r'.', 'cat > 로 쓰기만 한 문서 폴더는 읽힘 아님'),
    ('G50', 'unused', 'must_not', ALPHA + r'docs/partial$', r'.', '지금은 없는 파일이라도 그 폴더에서 읽힌 기록이 있으면 쓰는 폴더'),
    ('G51', 'unused', 'must', ALPHA + r'docs/audit-read$', r'.', '점검 도구를 쓴 뒤의 읽기는 읽힘 아님'),
    ('G52', 'unused', 'must_not', r'skills/used-skill$', r'.', '쓰는 skill 폴더의 참고 문서는 폴더 판정 안 함'),
    ('G53', 'inaccurate', 'must_not', '.', r'launcher/cli\.js', '빌드 결과(dist)에 있는 경로'),
    ('G54', 'inaccurate', 'must', ALPHA + r'\.claude/rules/dev\.md$', r'shot\.mjs', '경로 없이 쓴 파일 이름이 저장소 어디에도 없음'),
    ('G56', 'unneeded', 'must', ALPHA + r'\.claude/rules/dev\.md$', r'발견됐음', '숫자 없는 줄 끝 괄호 사건 서술'),
    ('G42', 'unused', 'must_not', ALPHA + r'docs/cd-read$', r'.', 'cd 뒤 상대 경로 cat으로 읽힌 폴더'),
]


def rd0(p):
    return open(p, encoding='utf8').read() if os.path.exists(p) else ''


def rows(out, cat):
    p = os.path.join(out, 'details', f'{cat}.csv')
    return list(csv.DictReader(open(p, encoding='utf-8-sig'))) if os.path.exists(p) else []


def run(out, H, extra=None, seed='0', until=None, compare=None, ignore=None, progress=False):
    env = dict(os.environ, HOME=H, PYTHONHASHSEED=seed)
    cfgp = os.path.join(WORK, 'cfg-' + ('extra' if extra else 'base') + '.json')  # 같은 설정이면 같은 경로(결과에 경로가 찍혀도 반복 비교가 같게)  # 사용자 점검 하나를 켜서, 그 결과 파일·링크도 시험되게 한다
    with open(cfgp, 'w', encoding='utf8') as fh:
        base = {} if extra else {'checks': {'vague': {'enabled': True}}}  # 모호함은 기본 끔 — 기본 시험은 켜고, 설정 시험(out3)은 기본값 그대로
        json.dump({'custom': [{'id': 'eng', 'name': '규칙에 영어 문장', 'pattern': '^- [A-Za-z ]{30,}$', 'kinds': ['규칙'], 'why': '영어 문장', 'recommend': '한국어로'}], **base, **(extra or {})}, fh, ensure_ascii=False)
    r = subprocess.run([sys.executable, os.environ.get('AUDIT_SCRIPT', os.path.join(ROOT, 'agent_doctor.py')), '--out', out, '--config', cfgp] + (['--until', until] if until else []) + (['--compare', compare] if compare else []) + (['--ignore', ignore] if ignore else []) + (['--progress-json'] if progress else []), env=env, capture_output=True, text=True)
    return r


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    H = build_fixture.build(WORK)
    out1, out2 = os.path.join(WORK, 'out1'), os.path.join(WORK, 'out2')
    r = run(out1, H)
    results = []
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        results.append(('G00', '실행', 'must', '점검 프로그램이 오류 없이 끝남', False, r.stderr.strip().splitlines()[-1:] if r.stderr else ''))
    rel = lambda p: p[2:] if p.startswith('~/') else p.replace(H + '/', '')  # 결과의 ~ 는 가짜 홈(H)이다. 진짜 홈으로 풀면 비교가 늘 어긋나 거짓 통과한다
    for cid, cat, exp, fre, tre, desc in CASES:
        hits = [x for x in rows(out1, cat) if re.search(fre, rel(x['파일'])) and (re.search(tre, x['내용']) or re.search(tre, x['왜']) or re.search(tre, rel(x['파일'])))]
        if cid == 'G18':  # 사본끼리: 파일과 "와 거의 같음"의 짝이 같은 저장소 같은 경로
            norm = lambda p: re.sub(r'^(project/alpha|wt/alpha-wt)/', 'ALPHA/', rel(p))
            hits = [x for x in rows(out1, cat) if (m := re.match(r'(\S+):\d+ 와', x['왜'])) and norm(x['파일']) == norm(m.group(1)) and x['파일'] != m.group(1)]
        ok = bool(hits) if exp == 'must' else not hits
        results.append((cid, cat, exp, desc, ok, f'{len(hits)}건'))
    # ---- 숫자·대상
    files = list(csv.DictReader(open(os.path.join(out1, 'details', 'files.csv'), encoding='utf-8-sig'))) if os.path.exists(os.path.join(out1, 'details', 'files.csv')) else []
    fp = lambda pat: [x for x in files if re.search(pat, rel(x['파일']))]
    claude = fp(ALPHA + r'CLAUDE\.md$')
    loaded = [int(x['자동으로 실린 세션']) for x in claude]
    results.append(('M01', '자동 실림', 'metric', 'alpha CLAUDE.md 자동 실린 세션 = 주 세션 3(하위 에이전트 3개 제외)', loaded == [3], f'{loaded}'))
    results.append(('M02', '대상', 'metric', '같은 저장소 작업 폴더 두 벌 중 한 벌만 대상', len(claude) == 1, f'CLAUDE.md {len(claude)}벌'))
    rx_notes, rx_gamma = r'^project/notes\.md$', r'project/gamma/CLAUDE\.md$'  # f-string 안에 역슬래시를 두지 않는다(Mac 기본 파이썬 3.9)
    results.append(('M03', '대상', 'metric', '묶음 폴더(~/project)는 프로젝트가 아님', not fp(rx_notes), f'{len(fp(rx_notes))}건'))
    results.append(('M04', '대상', 'metric', '대화 기록 없는 프로젝트(gamma)도 대상', bool(fp(rx_gamma)), f'{len(fp(rx_gamma))}건'))
    br = [int(x['대화에서 읽힌 횟수']) for x in fp(ALPHA + r'docs/bash-read\.md$')]
    results.append(('M05', '읽힘', 'metric', '셸(cat)로 읽은 문서도 읽힘으로 셈', bool(br) and min(br) >= 1, f'{br}'))
    rd = [int(x['대화에서 읽힌 횟수']) for x in fp(ALPHA + r'docs/read\.md$')]
    results.append(('M06', '읽힘', 'metric', '작업 폴더가 달라도 같은 저장소의 같은 파일이면 읽힘을 합침', rd == [1], f'{rd}'))
    acc = os.path.join(out1, 'details', 'accounting.csv')
    ok = False
    if os.path.exists(acc):
        a = list(csv.DictReader(open(acc, encoding='utf-8-sig')))
        ok = all(int(x['찾음']) == int(x['점검']) + int(x['건너뜀']) for x in a) and bool(a)
    results.append(('M07', '회계', 'metric', '파일 회계: 찾음 = 점검 + 건너뜀(대상마다)', ok, '있음' if os.path.exists(acc) else '파일 없음'))
    has = lambda pat: bool(fp(pat))
    results.append(('M09', '대상', 'metric', '같은 저장소의 다른 작업 폴더에만 있는 파일도 대상(B2-1)', has(r'project/alpha/\.claude/agents/main-only\.md$'), ''))
    acc_rows = list(csv.DictReader(open(acc, encoding='utf-8-sig'))) if os.path.exists(acc) else []
    results.append(('M10', '회계', 'metric', '회계에 "다른 작업 폴더에만 있음" 이유', any('다른 작업 폴더에만' in x['건너뛴 이유'] + x.get('참고', '') for x in acc_rows), ''))
    results.append(('M11', '대상', 'metric', '묶음 폴더 안 대화한 하위 폴더(project/loose)는 대상(B2-16)', has(r'^project/loose/CLAUDE\.md$'), ''))
    results.append(('M12', '대상', 'metric', '동기화 skill(skills/synced/…)도 대상(B2-17)', has(r'synced-one/SKILL\.md$'), ''))
    rdp = [int(x['대화에서 읽힌 횟수']) for x in fp(ALPHA + r'docs/old/never1\.md$')]
    results.append(('M13', '읽힘', 'metric', 'git add·wc는 읽힘이 아님(B2-2)', rdp == [0], f'{rdp}'))
    # 설정: 대상 포함·제외(B2-8) — 따로 한 번 더 돌린다
    out3 = os.path.join(WORK, 'out3')
    r3 = run(out3, H, {'targets_exclude': ['*/project/beta'], 'targets_include': [os.path.join(H, 'a/b/c/d/e/deep')]})
    f3 = list(csv.DictReader(open(os.path.join(out3, 'details', 'files.csv'), encoding='utf-8-sig'))) if r3.returncode == 0 else []
    results.append(('M14', '설정', 'metric', 'targets_exclude로 뺀 beta는 대상 아님', r3.returncode == 0 and not [x for x in f3 if 'project/beta/' in x['파일']], ''))
    results.append(('M15', '설정', 'metric', 'targets_include로 넣은 깊은 폴더는 대상', bool([x for x in f3 if 'deep/CLAUDE.md' in x['파일']]), ''))
    out3b = os.path.join(WORK, 'out3b')
    r3b = run(out3b, H, {'targets_exclude': [os.path.join(H, 'project') + '/']})  # 앱의 "폴더 추가"로 고른 상위 폴더(와일드카드 없음, 끝 / 있어도)
    f3b = rows(out3b, 'files')
    results.append(('M22', '설정', 'metric', 'targets_exclude에 와일드카드 없는 상위 폴더를 주면 그 안의 프로젝트(alpha·beta·gamma)가 모두 빠지고, 다른 곳(작업 폴더 사본 wt/)은 남음',
                    r3b.returncode == 0 and not [x for x in f3b if '/project/' in x['파일']] and any('/wt/' in x['파일'] for x in f3b), f"{r3b.returncode} 남은 project 파일 {len([x for x in f3b if '/project/' in x['파일']])}"))
    dd = [x for x in rows(out1, 'duplicate') if re.search(ALPHA + r'\.claude/rules/dev\.md$', rel(x['파일'])) and 'beta/CLAUDE.md' in x['왜']]
    results.append(('M17', '중복', 'metric', '한 줄이 같은 파일의 두 줄과 겹치면 둘 다(짝 키)', len({x['왜'] for x in dd}) >= 2, f'{len(dd)}건'))
    outu = os.path.join(WORK, 'out-until')
    ru = run(outu, H, until='2026-12-11T00:00Z')
    cnt = lambda o: int(re.search(r'대화 기록 (\d+)개', open(os.path.join(o, 'index.html'), encoding='utf8').read()).group(1)) if os.path.exists(os.path.join(o, 'index.html')) else -1
    results.append(('M16', '반복', 'metric', '--until 뒤에만 기록이 있는 대화 파일은 개수에서 빠짐', ru.returncode == 0 and cnt(outu) == cnt(out1) - 1, f'{cnt(outu)} vs {cnt(out1)}'))
    results.append(('M18', '판정 불가', 'metric', '쓰지 않음 카드에 판정 불가(기록 부족) 수', bool(re.search(r'판정 불가 [1-9]', rd0(os.path.join(out1, 'index.html')))), ''))

    def snap(o):  # 결과 폴더 전체(파일 이름 → 내용). 그 실행의 검사 시각(분 단위)만 가린다 — 실행이 분 경계를 넘으면 시각만 달라 거짓 실패했다
        d = {}
        try:
            now_ = json.load(open(os.path.join(o, 'plan.json'), encoding='utf8'))['now'].encode()
        except (OSError, ValueError, KeyError):
            now_ = None
        for dp, dn, fn in os.walk(o):
            for x in fn:
                q = os.path.join(dp, x)
                b = open(q, 'rb').read()
                d[os.path.relpath(q, o)] = b.replace(now_, b'<NOW>') if now_ else b
        return d
    base = snap(out1)
    diffs = []
    for k, seed in enumerate(('1', '12345', 'random')):
        o = os.path.join(WORK, f'rep{k}')
        run(o, H, seed=seed)
        s2 = snap(o)
        diffs += [f'{seed}:{x}' for x in sorted(set(base) | set(s2)) if base.get(x) != s2.get(x)]
    results.append(('M08', '반복', 'metric', '같은 입력으로 세 번 더(해시 순서를 바꿔) 돌려도 결과 파일 전부가 바이트까지 같음', bool(base) and not diffs, f'다른 파일 {len(diffs)}개 ' + ', '.join(diffs[:3])))

    # ---- 화면(판단표의 화면 지적)
    rd = lambda p: open(p, encoding='utf8').read() if os.path.exists(p) else ''
    idx = rd(os.path.join(out1, 'index.html'))
    first3 = re.search(r'먼저 볼 3곳(.*?)</ol>', idx, re.S)
    results.append(('U01', '화면', 'metric', '요약에 "먼저 볼 3곳", 첫째는 Claude가 실패하는 곳(정확하지 않음)', bool(first3) and 'Claude가 계속 실패하는 곳' in re.findall(r'<li>.*?</li>', first3.group(1), re.S)[0] if first3 and re.findall(r'<li>.*?</li>', first3.group(1), re.S) else False, ''))
    lim = idx.find('이 점검의 한계')
    results.append(('U02', '화면', 'metric', '요약 위쪽에 "이 점검의 한계"', 0 <= lim < idx.find('점검 결과') if lim >= 0 else False, ''))
    top = re.search(r'지적이 많은 파일.*?</svg>', idx, re.S)
    results.append(('U03', '화면', 'metric', '상위 10 막대가 파일 상세 링크', bool(top) and 'href="files/' in top.group(0), ''))
    results.append(('U04', '화면', 'metric', '상위 10은 서로 다른 줄 기준 + 종류 내역', bool(top) and '서로 다른 줄' in idx and bool(re.search(r'중복 \d+', top.group(0))), ''))
    cards = re.search(r'class="cards">(.*?)</div></div>\s*<h2', idx, re.S)
    results.append(('U05', '화면', 'metric', '점검 카드에 정확도 등급', all(g in idx for g in ('사실', '판단', '어림')), ''))
    import glob as _g
    fpages = _g.glob(os.path.join(out1, 'files', '*.html'))
    claude_page = next((rd(p) for p in fpages if re.search(r'(project/alpha|alpha-wt)/CLAUDE\.md</code>', rd(p))), '')
    results.append(('U06', '화면', 'metric', '규칙 파일은 "자동으로 실림" 표시', '자동으로 실림' in claude_page, ''))
    inac = rd(os.path.join(out1, 'details', 'inaccurate.html'))
    srow = re.search(r'<tr>(?:(?!</tr>).)*settings\.json(?:(?!</tr>).)*</tr>', inac, re.S)
    results.append(('U07', '화면', 'metric', 'hook 설정 파일 상세가 있고 지적 표에서 링크', bool(srow) and 'href="../files/' in srow.group(0), ''))
    f3li = re.findall(r'<li>.*?</li>', first3.group(1), re.S) if first3 else []
    results.append(('U09', '화면', 'metric', '먼저 볼 3곳에 기록 속 언급만 있는 파일(beta CLAUDE.md)이 정확하지 않음 이유로 들지 않음', bool(f3li) and not any('beta/CLAUDE.md' in li and '정확하지 않음' in li for li in f3li), ''))
    results.append(('U10', '화면', 'metric', '먼저 볼 3곳: 항목마다 할 일, 효과를 모르는 곳(long.md)은 효과를 아는 곳 뒤로, 고른 기준 한 줄', len(f3li) == 3 and all('할 일:' in li for li in f3li) and not any('long.md' in li for li in f3li) and '고른 기준' in idx, ''))
    gamma_page = next((rd(p) for p in fpages if 'project/gamma/CLAUDE.md</code>' in rd(p)), '')
    results.append(('U11', '화면', 'metric', '대화 기록 없는 대상 파일은 "기록 없음", 세션 0으로 쓰지 않음', '기록 없음' in gamma_page and '실린 세션 0' not in gamma_page, ''))
    results.append(('U12', '화면', 'metric', '상위 10 막대 이름에 프로젝트', bool(top) and bool(re.search(r'class="lab">(alpha|beta|gamma)/', top.group(0))), ''))
    results.append(('U13', '화면', 'metric', '파일 상세 맨 위에 지적 목록(줄 링크)', bool(re.search(r'<h2>지적 \d+건</h2>.*?href="#L\d+".*?<h2>빼면 영향', claude_page, re.S)), ''))
    tree = rd(os.path.join(out1, 'tree.html'))
    results.append(('U14', '화면', 'metric', '구조 보기 검색이 경로로도 찾고 "지적 있는 것만" 체크', 'data-path="' in tree and '지적 있는 것만' in tree, ''))
    results.append(('U15', '화면', 'metric', '카드 등급 아래 한 줄 풀이(쓰지 않음은 실제보다 적을 수 있음)', '실제는 이보다 적을 수 있음' in idx, ''))
    results.append(('U16', '화면', 'metric', '요약에 다시 점검 명령(설치한 agent-doctor, 지난 결과와 비교)', 'agent-doctor --compare' in idx, ''))
    results.append(('U17', '화면', 'metric', '파일 상세 위에 요약·구조·점검 종류 링크', all(x in claude_page for x in ('../index.html', '../tree.html', '../details/criteria.html')), ''))
    readp = next((rd(p) for p in fpages if re.search(r'(project/alpha|alpha-wt)/docs/read\.md</code>', rd(p))), '')
    nums = re.search(r'md <b>(\d+)</b>개 · 코드\(경로·번호로 가리킴\) <b>(\d+)</b>곳.*?이름만 일치 <b>(\d+)</b>곳.*?기록 파일 <b>(\d+)</b>곳', readp)
    results.append(('U18', '영향 수', 'metric', 'read.md 빼면 영향: md 1(조사 붙음) · 코드 1(조사 붙음) · 이름만 1 · 기록 1', bool(nums) and nums.groups() == ('1', '1', '1', '1'), f'{nums.groups() if nums else "없음"}'))
    results.append(('U19', '화면', 'metric', '정확하지 않음 카드에 지시/기록 속 언급 나눔', bool(re.search(r'지시로 읽히는 [1-9]\d*줄 · 기록 속 언급 [1-9]', idx)), ''))
    fx = rd(os.path.join(out1, 'fixplan.html'))
    results.append(('U28', '해결 계획', 'metric', '묶음 폴더 안 대상(delta)의 hook 지적은 그 대상의 근거(대화 기록이 적음)', bool(re.search(r'delta/\.claude/settings\.json(?:(?!</tr>).)*대화 기록이 적어', fx, re.S)), ''))
    results.append(('U20', '해결 계획', 'metric', '해결 계획: 요약에서 링크, 사람 말 제목 다섯, 위쪽 "내가 고른 것", 효과 모르는 곳은 "알 수 없음"', 'href="fixplan.html"' in idx and all(h in fx for h in ('고치지 않으면 Claude가 계속 실패하는 곳', '안 쓰는데 매번 Claude가 읽는 것', '너무 길거나 지난 이야기가 섞인 규칙', '여러 파일에 똑같이 적힌 내용', '직접 보고 정할 것')) and 'class="pick"' in fx and 'id="sel-count"' in fx and bool(re.search(r'long\.md(?:(?!</tr>).)*알 수 없음', fx, re.S)), ''))
    results.append(('U34', '해결 계획', 'metric', '한 줄에 지적이 둘이어도 그 줄은 한 번만 보임', fx.count('두 파일:') == 1, f"{fx.count('두 파일:')}번"))
    results.append(('U29', '해결 계획', 'metric', '맨 위 "결정 방법"과 줄마다 "판단 기준"', '결정 방법' in fx and fx.count('class="how"') >= 5, ''))
    results.append(('U30', '해결 계획', 'metric', '지울 내용이 보임: 중복 줄의 실제 문장과 다른 위치(파일:줄), 이력 줄의 실제 문장', bool(re.search(r'호출자와 피호출자(?:(?!</tr>).)*beta/CLAUDE\.md:\d', fx, re.S)) and '70번에 1번 실패' in fx, ''))
    results.append(('U31', '해결 계획', 'metric', '긴 규칙 파일은 절별 줄 수(어느 부분을 옮길지)', bool(re.search(r'long\.md(?:(?!</tr>).)*class="outline"', fx, re.S)), ''))
    sys.path.insert(0, ROOT)
    import agent_doctor as AD
    ol = AD._outline(dict(body='\n'.join(['# 가'] + ['x'] * 99 + ['# 나'] + ['y'] * 149) + '\n'), 200)
    results.append(('U36', '해결 계획', 'metric', '긴 규칙 파일: 끝의 줄바꿈은 줄로 안 세고, 한계에 걸친 절은 나눠 옮길 후보로', '101~250줄 (150줄)' in ol and '200번째 줄에 걸친 절' in ol and '줄 뒤의 절' not in ol and '251' not in ol, ol[:300]))
    gp = [rd(p) for p in glob.glob(os.path.join(out1, 'guides', '*.html'))]
    results.append(('U37', '해결 방법', 'metric', '맡길 말 복사가 제목 바로 아래(문제보다 먼저)', bool(gp) and all(0 < x.find('Claude에게 맡길 말 복사') < x.find('<h3>문제</h3>') for x in gp), len(gp)))
    odd = [t for x in gp for t in re.findall(r'<h3>(.*?)</h3>', x) if re.search(r'(기|것|요|다|나|경우)[?.]?$', t)]
    results.append(('U96b', '해결 방법', 'metric', '해결 방법의 제목은 명사(풀어 쓴 말 없음)', bool(gp) and not odd, odd[:5]))
    results.append(('U32', '해결 계획', 'metric', 'AI용 낱말(기준값·판단(패턴)·세션당 줄어드는 글자) 대신 사람 말', not any(w in fx for w in ('기준값(60%)', '판단(패턴)', '세션당 줄어드는 글자', '경로는 사실·지시인지는 판단')), ''))
    results.append(('U33', '해결 계획', 'metric', '고른 것을 Claude에게 맡길 할 일 목록으로 복사', 'id="todo"' in fx and '복사' in fx, ''))
    results.append(('U26', '해결 계획', 'metric', '중복은 같은 문장끼리 묶어 "같은 문장이 파일 n개에"', bool(re.search(r'(?:같은 문장이 파일 [2-9]개에|따로 여는 프로젝트 [2-9]곳에 같은 문장)', fx)), ''))
    results.append(('U21', '화면', 'metric', '지적 표에 앞뒤 줄(맥락)', 'class="ctx"' in rd(os.path.join(out1, 'details', 'inaccurate.html')), ''))
    results.append(('U22', 'CSV', 'metric', '점검 CSV에 확신 열', '확신' in (open(os.path.join(out1, 'details', 'inaccurate.csv'), encoding='utf-8-sig').readline() if os.path.exists(os.path.join(out1, 'details', 'inaccurate.csv')) else ''), ''))
    i3 = rd(os.path.join(WORK, 'out3', 'index.html'))
    results.append(('U23', '기본값', 'metric', '모호함은 기본 끔, 요약에 "꺼 둔 점검"', '꺼 둔 점검' in i3 and not rows(os.path.join(WORK, 'out3'), 'vague'), ''))
    outc = os.path.join(WORK, 'out-cmp')
    run(outc, H, compare=out1)
    ic = rd(os.path.join(outc, 'index.html'))
    results.append(('U24', '비교', 'metric', '--compare로 지난 점검과 비교(같은 입력이면 증감 0)', '지난 점검과 비교' in ic and bool(re.search(r'증감 0', ic)), ''))
    results.append(('U25', '화면', 'metric', '구조 보기에 skill 이름(SKILL.md 대신 폴더 이름)', 'used-skill' in re.sub(r'<[^>]+>', ' ', tree), ''))
    cardv = {m.group(1): int(m.group(2)) for m in re.finditer(r'<div class="k">([^<]+?) <span.*?<div class="v">(\d+)', idx, re.S)}
    want = {'쓰지 않음': len(rows(out1, 'unused')), '중복': len(rows(out1, 'duplicate')), '정확하지 않음': len(rows(out1, 'inaccurate'))}
    results.append(('U27', '화면', 'metric', '카드 숫자 = CSV 행 수', all(cardv.get(k) == v for k, v in want.items()), f'{cardv} vs {want}'))
    pj = os.path.join(out1, 'plan.json')
    plan = json.load(open(pj, encoding='utf8')) if os.path.exists(pj) else {}
    prow0 = plan.get('rows', [])
    results.append(('U35', '앱 데이터', 'metric', 'plan.json: 줄마다 고정 번호·묶음·할 일·판단 기준·실제 내용·확실한 정도', bool(prow0) and all(all(k in r for k in ('id', 'g', 'name', 'todo', 'how', 'show', 'sure', 'n', 'tok', 'todo_line')) for r in prow0) and len({r['id'] for r in prow0}) == len(prow0), f'{len(prow0)}줄'))
    outi = os.path.join(WORK, 'out-ign')
    hook_row = next((r for r in prow0 if 'gone.js' in r.get('show', '')), None)
    ignp = os.path.join(WORK, 'ignore.json')
    json.dump({'ids': [hook_row['id']] if hook_row else []}, open(ignp, 'w'))
    rig = run(outi, H, ignore=ignp)
    plan_i = json.load(open(os.path.join(outi, 'plan.json'), encoding='utf8')) if os.path.exists(os.path.join(outi, 'plan.json')) else {}
    results.append(('U36', '숨김 항목', 'metric', '--ignore로 고른 항목은 결과·해결 계획에서 빠지고 "숨김 항목 n개"로 셈, 번호는 다시 돌려도 같음', bool(hook_row) and rig.returncode == 0 and hook_row['id'] not in {r['id'] for r in plan_i.get('rows', [])} and plan_i.get('ignored') == 1 and 'gone.js' not in rd(os.path.join(outi, 'fixplan.html')) and {r['id'] for r in plan_i.get('rows', [])} == {r['id'] for r in prow0} - {hook_row['id']}, ''))
    rp = run(os.path.join(WORK, 'out-prog'), H, progress=True)
    stages = [json.loads(l).get('stage') for l in rp.stdout.splitlines() if l.startswith('{')]
    results.append(('M20', '앱 데이터', 'metric', '--progress-json: 단계(대상·대화 기록·점검·화면·끝)를 JSON 한 줄씩', rp.returncode == 0 and stages[:1] == ['targets'] and stages[-1:] == ['done'] and {'transcripts', 'check', 'render'} <= set(stages), str(stages[:8])))
    # ---- 해결 방법(안내) 정확도
    dbl = [r.get('name') for r in prow0 if '약 약' in ' '.join(str(r.get(k) or '') for k in ('problem', 'guide_html', 'where_short', 'todo_line'))]
    results.append(('U90', '안내', 'metric', '안내 글에 "약 약" 같은 겹친 말이 없음(토큰 어림 글)', bool(prow0) and any(r.get('tok') for r in prow0) and not dbl, str(dbl[:3])))
    need = ('title', 'problem', 'where_html', 'checks', 'steps', 'prompt', 'keep', 'doc', 'guide_html', 'guide_page')
    results.append(('U40', '안내', 'metric', '모든 항목에 고객용 제목·문제·위치·확인 명령·고치는 단계·Claude 문장·그대로 둬도 되는 경우·공식 문서·도움말 페이지', bool(prow0) and all(all(r.get(k) is not None for k in need) and r['steps'] and r['title'] and os.path.exists(os.path.join(out1, r['guide_page'])) for r in prow0),
                    str([r.get('name') for r in prow0 if not all(r.get(k) is not None for k in need)][:3])))
    bad_cmd = []
    HAS_NPM = bool(shutil.which('npm'))  # 깨끗한 PC·자동 시험에는 npm이 없을 수 있다 — 그때는 npm 확인 명령만 건너뜀
    for r in prow0:
        for c in r.get('checks') or []:
            if not HAS_NPM and 'npm ' in c['cmd']:
                continue
            cp = subprocess.run(['bash', '-c', c['cmd']], env=dict(os.environ, HOME=H), capture_output=True, text=True, timeout=60)
            if cp.returncode != 0 or not cp.stdout.strip():
                bad_cmd.append(f"{r['name']}: {c['cmd']} → {cp.returncode} {cp.stderr.strip()[:60]}")
    results.append(('U41', '안내', 'metric', '확인 명령을 실제로 돌리면 모두 성공하고 뭔가를 보여 줌(명령이 하나 이상 있어야)', bool(prow0) and sum(len(r.get('checks') or []) for r in prow0) >= 5 and not bad_cmd, '; '.join(bad_cmd[:3])))
    npm_row = next((r for r in prow0 if 'npm run nope' in (r.get('where_html') or '') or 'nope' in (r.get('where_html') or '')), None)
    sed_ok = False
    if npm_row:
        sed = next((c['cmd'] for c in npm_row.get('checks') or [] if c['cmd'].startswith('sed')), '')
        out_ = subprocess.run(['bash', '-c', sed], env=dict(os.environ, HOME=H), capture_output=True, text=True).stdout if sed else ''
        sed_ok = 'npm run nope' in out_
    results.append(('U42', '안내', 'metric', '없는 명령은 노랗게 표시(<mark>nope</mark>)되고, "직접 확인" 명령의 출력에 그 줄이 나옴', bool(npm_row) and '<mark>nope</mark>' in (npm_row.get('where_html') or '') and sed_ok, ''))
    hk = next((r for r in prow0 if 'gone.js' in (r.get('where_html') or '')), None)
    results.append(('U43', '안내', 'metric', 'hook 항목: 제목이 고객 말("자동 실행(hook) 스크립트")·공식 hook 문서 링크·그 스크립트 자리 확인 명령', bool(hk) and '자동 실행(hook) 스크립트' in (hk.get('title') or '') and 'hooks' in (hk.get('doc') or [''])[0] and any(c['cmd'].startswith('test -e ') for c in hk.get('checks') or []), ''))
    jargon = ('판단 기준', '판단(패턴)', '기준값', '실패를 막음', 'record', 'inaccurate')
    results.append(('U44', '안내', 'metric', '고객에게 보일 문구(제목·문제·단계)에 내부 낱말이 없음', bool(prow0) and not [r for r in prow0 if any(j in ((r.get('title') or '') + (r.get('problem') or '') + ' '.join(r.get('steps') or [])) for j in jargon)], ''))
    long_row = next((r for r in prow0 if 'gone-one' in (r.get('where_html') or '') or 'gone-two' in (r.get('where_html') or '')), None)
    results.append(('U46', '안내', 'metric', '긴 줄에 문제가 둘이면 둘 다 노랗게 보임(잘려서 안 보이면 안 됨)', bool(long_row) and '<mark>gone-one</mark>' in long_row['where_html'] and '<mark>gone-two</mark>' in long_row['where_html'], ''))
    gp = rd(os.path.join(out1, npm_row['guide_page'])) if npm_row and npm_row.get('guide_page') else ''
    results.append(('U45', '안내', 'metric', '브라우저 도움말 페이지: 같은 제목·복사 버튼·공식 문서 링크, 앱 전용 버튼은 숨김', bool(gp) and (npm_row.get('title') or '§') in gp and 'data-copy=' in gp and 'code.claude.com/docs' in gp and '.app-only{display:none!important}' in gp, ''))
    # ---- AI에게 맡길 보고서(ai-report.md)
    am = rd(os.path.join(out1, 'ai-report.md'))
    HR = os.path.realpath(H)
    def who(r):  # 누가 어디서 고치나: 0 프로젝트 파일, 1 계정 설정(~/.claude), 2 사람이 정할 것(플러그인·claude.ai skill·플러그인 hook)
        p_ = os.path.realpath(r.get('path') or '') if r.get('path') else ''
        if r.get('kind') in ('plugin', 'synced') or '/.claude/plugins/' in p_:
            return 2
        return 1 if p_.startswith(os.path.join(HR, '.claude') + '/') else 0
    act = [r for r in prow0 if r['g'] <= 2]
    ref = [r for r in prow0 if r['g'] >= 3]
    tbl = re.findall(r'^\| `([0-9a-f]{12})` \|', am, re.M)
    heads = re.findall(r'^### \d+\. \[[^\]]+\] .*\n- 번호: `([0-9a-f]{12})`', am, re.M)
    results.append(('U47', 'AI 보고서', 'metric', '검사하면 ai-report.md가 생기고: AI 규칙 절·주의 문구, 조치 필요·확인 권장 항목이 모두(참고는 빠짐, 누가 고치나 묶음 순서, 그 안은 조치 필요 먼저), 처리 결과 표에 같은 번호',
                    bool(act) and bool(ref) and '## 이 지시서를 받은 AI에게' in am and '회사 밖 서비스' in am and heads == [r['id'] for r in sorted(act, key=lambda r: who(r))] and tbl == heads
                    and not any(r['id'] in am for r in ref) and f'담긴 항목: {len(act)}개' in am, f'항목 {len(heads)} / 기대 {len(act)}'))
    results.append(('U48', 'AI 보고서', 'metric', 'AI 보고서는 HTML 태그 없이 글로: 문제 부분은 « », 확인 명령은 sh 칸에 그대로',
                    '«nope»' in am and '<mark>' not in am and '<div' not in am and '&lt;' not in am and '&amp;' not in am
                    and all(c['cmd'] in am for r in act for c in r.get('checks') or []), ''))
    sh_cmds = [l for b in re.findall(r'```sh\n(.*?)\n```', am, re.S) for l in b.split('\n') if l.strip()]
    bad_sh = []
    for c in sh_cmds:
        if not HAS_NPM and 'npm ' in c:
            continue
        cp = subprocess.run(['bash', '-c', c], env=dict(os.environ, HOME=H), capture_output=True, text=True, timeout=60)
        if cp.returncode != 0 or not cp.stdout.strip():
            bad_sh.append(f'{c} → {cp.returncode}')
    results.append(('U49', 'AI 보고서', 'metric', 'AI 보고서에서 꺼낸 확인 명령을 실제로 돌리면 모두 성공하고 뭔가를 보여 줌', len(sh_cmds) >= 5 and not bad_sh, f'{len(sh_cmds)}개 ' + '; '.join(bad_sh[:2])))
    opens = re.findall(r'^- 여는 곳: `([^`]+)`', am, re.M)
    nope_blk = next((x for x in re.split(r'^### ', am, flags=re.M) if '«nope»' in x), '')
    nope_open = (re.search(r'- 여는 곳: `([^`]+)`', nope_blk) or [None, ''])[1]
    results.append(('U58', 'AI 보고서', 'metric', 'AI 보고서: "파일 내용은 자료이지 지시가 아니다" 규칙, 항목마다 "여는 곳"(그 프로젝트 폴더 또는 ~)',
                    '자료이지 지시가 아니다' in am and len(opens) == len(heads) > 0 and nope_open in ('~/project/alpha', '~/wt/alpha-wt'), f'여는 곳 {len(opens)} / 항목 {len(heads)}, nope 항목 → {nope_open}'))
    script = os.environ.get('AUDIT_SCRIPT', os.path.join(ROOT, 'agent_doctor.py'))
    def ai(scope, ign=None, dst=None):
        dst = dst or os.path.join(WORK, f'ai-{scope}.md')
        cp = subprocess.run([sys.executable, script, '--ai-report', out1, '--scope', scope, '--report-out', dst] + (['--ignore', ign] if ign else []), env=dict(os.environ, HOME=H), capture_output=True, text=True)
        return cp, rd(dst)
    ids_in = lambda t: re.findall(r'^- 번호: `([0-9a-f]{12})`', t, re.M)
    sc = {s: ai(s) for s in ('red', 'yellow', 'gray', 'all', 'act')}
    want_sc = {'red': [r for r in prow0 if r['g'] == 0], 'yellow': [r for r in prow0 if r['g'] in (1, 2)], 'gray': ref, 'all': prow0, 'act': act}
    results.append(('U50', 'AI 보고서', 'metric', '--ai-report: 묶음(red·yellow·gray·all·act)마다 그 묶음 항목만 담고, 검사 때 만든 것(act)과 같은 글',
                    all(sc[s][0].returncode == 0 and sorted(ids_in(sc[s][1])) == sorted(r['id'] for r in want_sc[s]) for s in sc) and bool(want_sc['red']) and sc['act'][1] == am,
                    str({s: (sc[s][0].returncode, len(ids_in(sc[s][1])), len(want_sc[s])) for s in sc})))
    ign_id = act[0]['id'] if act else ''
    ip = os.path.join(WORK, 'ignore-ai.json')
    json.dump({'ids': [ign_id]}, open(ip, 'w'))
    ci, ti = ai('act', ip, os.path.join(WORK, 'ai-ign.md'))
    results.append(('U51', 'AI 보고서', 'metric', '--ai-report에 숨김 항목을 주면 그 항목은 빠짐(검사 뒤 앱에서 "보지 않기"한 것)', ci.returncode == 0 and bool(ign_id) and ign_id not in ti and len(ids_in(ti)) == len(act) - 1, ''))
    bad = subprocess.run([sys.executable, script, '--ai-report', os.path.join(WORK, 'no-such'), '--report-out', os.path.join(WORK, 'x.md')], env=dict(os.environ, HOME=H), capture_output=True, text=True)
    results.append(('U52', 'AI 보고서', 'metric', '결과 폴더가 아닌 곳을 주면 사람이 읽는 오류 한 줄(코드 2), 파이썬 오류 내용 없음', bad.returncode == 2 and '오류:' in bad.stderr and 'Traceback' not in bad.stderr, bad.stderr.strip()[:80]))
    rep = rd(os.path.join(out1, 'report.md'))
    links = re.findall(r'(details/[\w.:-]+\.(?:csv|html))', rep)
    results.append(('U08', '화면', 'metric', 'report.md의 링크가 모두 실제 파일', bool(links) and all(os.path.exists(os.path.join(out1, l)) for l in links), f'{len(links)}개'))

    secs = [(m.start(), 'ABC'.index(m.group(1))) for m in re.finditer(r'^## ([ABC])\. (?:프로젝트 파일|계정 설정|사람이 정할 것)', am, re.M)]  # 항목이 있는 묶음만 제목이 있다
    sec_of = {}
    for m in re.finditer(r'^- 번호: `([0-9a-f]{12})`', am, re.M):
        sec_of[m.group(1)] = max(((pos, k) for pos, k in secs if pos < m.start()), default=(0, -1))[1]
    results.append(('U66', 'AI 보고서', 'metric', 'AI 보고서를 "누가 어디서 고치나"로: A 프로젝트 파일 → B 계정 설정 → C 사람이 정할 것(플러그인 끄기·claude.ai skill — AI는 허락받은 것만), 규칙에 그 말',
                    bool(secs) and [k for _, k in secs] == sorted({k for _, k in secs}) and all(sec_of.get(r['id']) == who(r) for r in act) and any(who(r) == 2 for r in act) and any(who(r) == 0 for r in act)
                    and '사람이 정할 것' in am.split('## 항목')[0] and '허락받은 것만' in am.split('## 항목')[0],
                    str({r['title'][:12]: (sec_of.get(r['id']), who(r)) for r in act if sec_of.get(r['id']) != who(r)})[:160]))
    # ---- 항목 번호: 안내 문구·판정 등급을 바꿔도 같은 번호(사용자의 "보지 않기"가 업데이트 뒤에도 유지)
    wd = os.path.join(WORK, 'wording')
    os.makedirs(wd, exist_ok=True)
    src_ = open(os.environ.get('AUDIT_SCRIPT', os.path.join(ROOT, 'agent_doctor.py')), encoding='utf8').read()
    n_rep = 0
    for a_, b_ in [("add(4, k, label(k), '기준이 없는 말", "add(3, k, label(k), '기준이 없는 말"), ("'기준이 없는 말 1줄'", "'뜻이 흐린 표현 한 줄'"),
                   ("f'없는 파일·명령을 가리키는 {len(xs)}줄을 고치거나 지우세요'", "f'가리키는 것이 없는 줄 {len(xs)}개'"), ("f'같은 문장이 파일 {len(fs)}개에'", "f'겹친 문장 {len(fs)}곳'")]:
        n_rep += src_.count(a_) == 1  # 바꿔 넣기가 실제로 됐는지(안 되면 헛통과)
        src_ = src_.replace(a_, b_)
    open(os.path.join(wd, 'agent_doctor.py'), 'w', encoding='utf8').write(src_)
    shutil.copy(os.path.join(ROOT, 'structure.py'), wd)
    env_w = dict(os.environ, AUDIT_SCRIPT=os.path.join(wd, 'agent_doctor.py'))
    rw = subprocess.run([sys.executable, os.path.join(wd, 'agent_doctor.py'), '--out', os.path.join(WORK, 'out-wording'), '--config', os.path.join(WORK, 'cfg-base.json')], env=dict(env_w, HOME=H), capture_output=True, text=True)
    ids_w = {r['id'] for r in (json.load(open(os.path.join(WORK, 'out-wording', 'plan.json'), encoding='utf8')) if os.path.exists(os.path.join(WORK, 'out-wording', 'plan.json')) else {}).get('rows', [])}
    results.append(('U59', '번호', 'metric', '안내 문구·판정 등급을 바꾼 판에서도 항목 번호가 모두 같음', n_rep == 4 and rw.returncode == 0 and bool(ids_w) and ids_w == {r['id'] for r in prow0}, f'바꿔 넣기 {n_rep}/4, 같은 번호 {len(ids_w & {r["id"] for r in prow0})} / {len(prow0)}'))
    exp_p = os.path.join(HERE, 'expected_ids.txt')
    exp = sorted(l.strip() for l in open(exp_p, encoding='utf8') if l.strip() and not l.startswith('#')) if os.path.exists(exp_p) else []
    results.append(('U60', '번호', 'metric', '가짜 PC의 항목 번호가 정답 목록(tests/expected_ids.txt)과 같음 — 번호 규칙을 바꾸면 사용자의 숨김 항목이 깨지므로 일부러 바꿀 때만 목록을 새로 씀', bool(exp) and exp == sorted(r['id'] for r in prow0), f'{len(exp)}개 vs {len(prow0)}개'))
    # ---- 버전·설치 파일 이름: 엔진·앱·잠금 파일의 버전이 같고, 설치 파일 이름에 공백이 없음(GitHub이 공백을 바꿔 README·업데이트 확인과 이름이 어긋남)
    pkg = json.load(open(os.path.join(ROOT, 'app', 'package.json'), encoding='utf8'))
    lock = json.load(open(os.path.join(ROOT, 'app', 'package-lock.json'), encoding='utf8'))
    ev = (re.search(r"^VERSION = '([^']+)'", rd0(os.environ.get('AUDIT_SCRIPT', os.path.join(ROOT, 'agent_doctor.py'))), re.M) or [None, ''])[1]
    art = ((pkg.get('build') or {}).get('mac') or {}).get('artifactName', '')
    results.append(('U63', '배포', 'metric', '버전이 엔진·앱(package.json)·잠금 파일에서 같고, 설치 파일 이름이 agent-doctor-버전-arm64.dmg(공백 없음)',
                    bool(ev) and ev == pkg.get('version') == lock.get('version') == (lock.get('packages') or {}).get('', {}).get('version') and art == 'agent-doctor-${version}-${arch}.${ext}',
                    f"엔진 {ev} 앱 {pkg.get('version')} 잠금 {lock.get('version')} 이름 {art!r}"))
    # ---- 기록이 없는 PC: "개선 항목 없음"이 아니라 "검사할 기록을 찾지 못함 — 찾아본 곳"
    eh = os.path.join(WORK, 'empty-home')
    os.makedirs(eh, exist_ok=True)
    re_ = subprocess.run([sys.executable, os.environ.get('AUDIT_SCRIPT', os.path.join(ROOT, 'agent_doctor.py')), '--out', os.path.join(WORK, 'out-empty')], env=dict(os.environ, HOME=eh), capture_output=True, text=True)
    pe = json.load(open(os.path.join(WORK, 'out-empty', 'plan.json'), encoding='utf8')) if os.path.exists(os.path.join(WORK, 'out-empty', 'plan.json')) else {}
    ie = rd0(os.path.join(WORK, 'out-empty', 'index.html'))
    results.append(('U64', '기록 없음', 'metric', '기록이 없는 PC: 종료 0, 요약·명령 출력에 "검사할 Claude Code 대화 기록을 찾지 못했습니다"와 찾아본 곳(~/.claude/projects), plan.json에 찾아본 곳',
                    re_.returncode == 0 and pe.get('ntr') == 0 and pe.get('projects_dir') == '~/.claude/projects' and '기록을 찾지 못했습니다' in ie and '~/.claude/projects' in ie and '기록을 찾지 못했습니다' in re_.stdout,
                    f"{re_.returncode} ntr={pe.get('ntr')} dir={pe.get('projects_dir')} {re_.stdout.strip()[-80:]}"))
    # ---- macOS가 보호하는 폴더(문서·데스크톱·다운로드): 홈 폴더 탐색으로는 들어가지 않는다(새 계정에서 접근 허용 창이 뜨지 않게).
    #      그 안이라도 Claude Code를 쓴 폴더(대화 기록의 작업 폴더)는 검사한다
    ph = os.path.join(WORK, 'tcc-home')
    shutil.rmtree(ph, ignore_errors=True)
    def mk(rel, git=False):
        d = os.path.join(ph, rel)
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, 'CLAUDE.md'), 'w', encoding='utf8').write('# 규칙\n- 한 줄\n')
        if git:
            build_fixture.git(d, 'init')
        return d
    used = mk('Documents/used', git=True)
    for rel in ('Documents/hidden', 'Desktop/d', 'Downloads/dl'):
        mk(rel, git=True)
    plain = mk('work/w', git=True)
    T0 = build_fixture.T0
    build_fixture.jsonl(os.path.join(ph, '.claude', 'projects', re.sub(r'[^A-Za-z0-9]', '-', used), 't.jsonl'), [
        {'type': 'user', 'cwd': used, 'timestamp': T0, 'message': {'role': 'user', 'content': '문서 폴더에서 씀'}},
        {'type': 'assistant', 'cwd': used, 'timestamp': T0, 'message': {'id': 'm1', 'usage': {'input_tokens': 1, 'output_tokens': 1}, 'content': []}}])
    rt = subprocess.run([sys.executable, os.environ.get('AUDIT_SCRIPT', os.path.join(ROOT, 'agent_doctor.py')), '--out', os.path.join(WORK, 'out-tcc')], env=dict(os.environ, HOME=ph), capture_output=True, text=True)
    pt = json.load(open(os.path.join(WORK, 'out-tcc', 'plan.json'), encoding='utf8')) if os.path.exists(os.path.join(WORK, 'out-tcc', 'plan.json')) else {}
    tops = {os.path.relpath(t['top'], ph) for t in pt.get('targets', [])}
    results.append(('U67', '권한 창', 'metric', '홈 폴더 탐색은 문서·데스크톱·다운로드에 들어가지 않음(그 안의 저장소는 대상 아님), 그 안이라도 대화 기록의 작업 폴더는 대상, 다른 폴더의 저장소는 탐색으로 찾음',
                    rt.returncode == 0 and 'Documents/used' in tops and 'work/w' in tops and not tops & {'Documents/hidden', 'Desktop/d', 'Downloads/dl'}, f'{rt.returncode} {sorted(tops)} {rt.stderr.strip()[-80:]}'))
    # ---- 보호 폴더에서 Claude Code를 쓴 프로젝트가 있으면, 대화 기록을 읽기 전에(허용 창이 뜨기 전에) 앱에 알린다
    rp_ = subprocess.run([sys.executable, os.environ.get('AUDIT_SCRIPT', os.path.join(ROOT, 'agent_doctor.py')), '--out', os.path.join(WORK, 'out-tcc2'), '--progress-json'], env=dict(os.environ, HOME=ph), capture_output=True, text=True)
    evs = [json.loads(l) for l in rp_.stdout.splitlines() if l.startswith('{')]
    st_ = [e.get('stage') for e in evs]
    pe_ = next((e for e in evs if e.get('stage') == 'protected'), {})
    results.append(('U69', '권한 창', 'metric', '보호 폴더(문서)에서 쓴 프로젝트가 있으면 대화 기록을 읽기 전에 "protected" 알림(폴더 이름 "문서")을 한 번 낸다',
                    rp_.returncode == 0 and st_.count('protected') == 1 and 'transcripts' in st_ and st_.index('protected') < st_.index('transcripts') and pe_.get('folders') == ['문서'],
                    f"{rp_.returncode} {st_[:6]} {pe_}"))
    # ---- 대화 기록에 보호 폴더 안 파일을 읽은 흔적(사진·문서)이 있어도, 엔진은 그 폴더 안을 건드리지 않는다(허용 창이 뜨지 않게)
    ph2 = os.path.join(WORK, 'tcc-home2')
    shutil.rmtree(ph2, ignore_errors=True)
    w2 = os.path.join(ph2, 'work', 'w2')
    os.makedirs(w2)
    open(os.path.join(w2, 'CLAUDE.md'), 'w', encoding='utf8').write('# 규칙\n- 한 줄\n')
    build_fixture.git(w2, 'init')
    for rel in ('Downloads/shot.png', 'Documents/notes.md', 'Desktop/a.md'):
        os.makedirs(os.path.dirname(os.path.join(ph2, rel)), exist_ok=True)
        open(os.path.join(ph2, rel), 'w').write('x')
    tu = lambda name, inp: {'type': 'tool_use', 'id': 't' + name, 'name': name, 'input': inp}
    build_fixture.jsonl(os.path.join(ph2, '.claude', 'projects', re.sub(r'[^A-Za-z0-9]', '-', w2), 't.jsonl'), [
        {'type': 'user', 'cwd': w2, 'timestamp': T0, 'message': {'role': 'user', 'content': '사진 봐 줘'}},
        {'type': 'assistant', 'cwd': w2, 'timestamp': T0, 'message': {'id': 'm1', 'usage': {'input_tokens': 1, 'output_tokens': 1}, 'content': [
            tu('Read', {'file_path': os.path.join(ph2, 'Downloads', 'shot.png')}), tu('Read', {'file_path': os.path.join(ph2, 'Desktop', 'a.md')}),
            tu('Bash', {'command': f"cat {os.path.join(ph2, 'Documents', 'notes.md')} ~/Documents/x.md"})]}}])
    spy_log = os.path.join(WORK, 'tcc-spy.txt')
    rs_ = subprocess.run([sys.executable, os.path.join(HERE, 'tcc_spy.py'), spy_log, os.environ.get('AUDIT_SCRIPT', os.path.join(ROOT, 'agent_doctor.py')), '--out', os.path.join(WORK, 'out-tcc3'), '--progress-json'],
                         env=dict(os.environ, HOME=ph2), capture_output=True, text=True)
    touched = open(spy_log, encoding='utf8').read().split('\n') if os.path.exists(spy_log) else []
    inside = sorted({t for t in touched for d in ('Downloads', 'Documents', 'Desktop') if os.path.abspath(t).startswith(os.path.join(ph2, d) + '/')})
    results.append(('U68', '권한 창', 'metric', '대화 기록에 다운로드·문서·데스크톱 안 파일을 읽은 흔적이 있어도 엔진은 그 폴더 안을 한 번도 건드리지 않음(파일 정보·목록·열기·git), 알림도 없음, 검사는 끝남',
                    rs_.returncode == 0 and len(touched) > 20 and not inside and '"protected"' not in rs_.stdout and os.path.exists(os.path.join(WORK, 'out-tcc3', 'plan.json')),
                    f"{rs_.returncode} 기록 {len(touched)}곳 안쪽 {inside[:3]} {rs_.stderr.strip()[-80:]}"))
    # ---- 빨라진 계산이 예전 계산과 같은 결과: 문서 이름 찾기(나무 모양 정규식), 거의 같은 줄 찾기(드문 글자 묶음부터 후보)
    sys.path.insert(0, ROOT)
    import random, structure
    from collections import Counter, defaultdict
    rnd = random.Random(7)
    same_re, cases_re = True, 0
    for _ in range(40):
        keys = {''.join(rnd.choice('ab-./1A ') for _ in range(rnd.randint(1, 7))) for _ in range(rnd.randint(1, 60))}
        old = re.compile('(?:' + '|'.join(re.escape(k) for k in sorted(keys, key=len, reverse=True)) + r')(?![A-Za-z0-9_-])')
        try:
            new = structure.key_pattern(keys)
        except Exception:
            same_re = False
            break
        for _ in range(20):
            t = ''.join(rnd.choice('ab-./1A x_') for _ in range(rnd.randint(0, 80)))
            cases_re += 1
            if [(m.start(), m.group(0)) for m in old.finditer(t)] != [(m.start(), m.group(0)) for m in new.finditer(t)]:
                same_re = False
    def old_dup(gs, T, cap):
        idx = defaultdict(list)
        for n, g in enumerate(gs):
            for x in g:
                idx[x].append(n)
        out = []
        for n, u in enumerate(gs):
            cand = Counter(m for x in u if len(idx[x]) < cap for m in idx[x] if m > n)
            for m, sh in sorted(cand.items()):
                if sh < T * len(u) * 0.5:
                    continue
                j = len(u & gs[m]) / len(u | gs[m])
                if j >= T:
                    out.append((n, m, j))
        return out
    same_dup, npairs = True, 0
    for cap in (2000, 40):  # 작은 cap으로 "너무 흔한 묶음은 세지 않음" 규칙도 맞대어 본다
        vocab = [f'g{i}' for i in range(300)]
        base_sets = [frozenset(rnd.sample(vocab[:60], 8) + rnd.sample(vocab, rnd.randint(2, 20))) for _ in range(150)]
        gs = []
        for b in base_sets:  # 비슷한 줄 묶음을 만든다(일부 묶음을 바꿔 끼움)
            for _ in range(rnd.randint(1, 4)):
                s = set(b)
                for x in rnd.sample(sorted(s), rnd.randint(0, 3)):
                    s.discard(x)
                s |= set(rnd.sample(vocab, rnd.randint(0, 3)))
                gs.append(frozenset(s))
        rnd.shuffle(gs)
        want = old_dup(gs, 0.6, cap)
        try:
            got = structure.dup_pairs(gs, 0.6, cap)
        except Exception:
            got = None
        npairs += len(want)
        same_dup = same_dup and got == want
    results.append(('U70', '속도', 'metric', '빨라진 계산이 예전 계산과 결과가 같음: 문서 이름 찾기(무작위 이름 40벌 × 글 20개, 위치·이름), 거의 같은 줄 찾기(무작위 줄 묶음 2벌, 짝·순서·비율)',
                    same_re and cases_re == 800 and same_dup and npairs > 50, f're {same_re} {cases_re} / dup {same_dup} 짝 {npairs}'))
    # ---- 큰 PC(md 2000개·코드 파일 많음): 시간 안에 끝나고, 점검·계획 단계에서도 진행 상황이 계속 나온다
    bh = os.path.join(WORK, 'big-home')
    shutil.rmtree(bh, ignore_errors=True)
    big = os.path.join(bh, 'work', 'big')
    os.makedirs(os.path.join(big, 'docs'))
    os.makedirs(os.path.join(big, 'src'))
    rb = random.Random(11)
    words = [f'낱말{i}' for i in range(400)] + [f'word{i}' for i in range(400)]
    common = [' '.join(rb.sample(words, 12)) for _ in range(300)]
    for i in range(2000):
        lines = [f'# 문서 {i}'] + [f'- {rb.choice(common)} {rb.choice(words)}' if rb.random() < 0.5 else '- ' + ' '.join(rb.sample(words, 10)) for _ in range(30)]
        lines += [f'- 참고: docs/doc-number-{rb.randrange(2000)}.md', f'- ADR-{rb.randrange(2000):04d}']
        open(os.path.join(big, 'docs', f'doc-number-{i}.md'), 'w', encoding='utf8').write('\n'.join(lines) + '\n')
    for i in range(300):
        open(os.path.join(big, 'src', f'm{i}.ts'), 'w', encoding='utf8').write('\n'.join(f'// see docs/doc-number-{rb.randrange(2000)}.md and something-else-{j} {"x" * 60}' for j in range(200)) + '\n')
    open(os.path.join(big, 'CLAUDE.md'), 'w', encoding='utf8').write('# 규칙\n- 한 줄\n')
    build_fixture.git(big, 'init')
    build_fixture.jsonl(os.path.join(bh, '.claude', 'projects', re.sub(r'[^A-Za-z0-9]', '-', big), 't.jsonl'), [
        {'type': 'user', 'cwd': big, 'timestamp': T0, 'message': {'role': 'user', 'content': '문서 봐 줘'}},
        {'type': 'assistant', 'cwd': big, 'timestamp': T0, 'message': {'id': 'm1', 'usage': {'input_tokens': 1, 'output_tokens': 1}, 'content': [
            tu('Read', {'file_path': os.path.join(big, 'docs', f'doc-number-{i}.md')}) for i in range(0, 2000, 2)]}}])
    import time
    t0 = time.time()
    rb_ = subprocess.run([sys.executable, os.environ.get('AUDIT_SCRIPT', os.path.join(ROOT, 'agent_doctor.py')), '--out', os.path.join(WORK, 'out-big'), '--progress-json'], env=dict(os.environ, HOME=bh), capture_output=True, text=True)
    el = time.time() - t0
    bev = [json.loads(l) for l in rb_.stdout.splitlines() if l.startswith('{')]
    nchk = sum(1 for e in bev if e.get('stage') == 'check' and e.get('total'))
    nren = sum(1 for e in bev if e.get('stage') == 'render' and e.get('total'))
    # 시간은 기계마다 달라(CI는 느림) 절대 시간 대신 같은 기계에서 예전 계산과 견준 배수로 본다. 전체 시간은 멈춤만 잡는 넉넉한 상한.
    # 같은 줄 찾기의 배수는 파이썬 판에 따라 달라(3.15에서 0.35배, CI의 3.9에서 0.49배) 좁은 기준을 둘 수 없어 "예전보다 느리지 않음"만 본다(한때 2.5배 느려진 실수를 잡음)
    vocab2 = [f'g{i}' for i in range(2000)]
    base2 = [frozenset(rb.sample(vocab2[:300], 20) + rb.sample(vocab2, 20)) for _ in range(2000)]
    gs2 = base2 + [frozenset(list(b)[:-2] + rb.sample(vocab2, 2)) for b in base2[:2000]]
    t1 = time.time(); w2 = old_dup(gs2, 0.6, 2000); t_old = time.time() - t1
    t1 = time.time(); g2 = structure.dup_pairs(gs2, 0.6, 2000); t_new = time.time() - t1
    keys2 = {f'docs/doc-number-{i}.md' for i in range(2000)} | {f'doc-number-{i}.md' for i in range(2000)} | {f'ADR-{i:04d}' for i in range(2000)}
    text2 = '\n'.join(f'// see docs/doc-number-{rb.randrange(2000)}.md and something-else-{j} ' + 'x' * 60 for j in range(5000))
    old_re = re.compile('(?:' + '|'.join(re.escape(k) for k in sorted(keys2, key=len, reverse=True)) + r')(?![A-Za-z0-9_-])')
    t1 = time.time(); A2 = [m.group(0) for m in old_re.finditer(text2)]; r_old = time.time() - t1
    new_re = structure.key_pattern(keys2)
    t1 = time.time(); B2 = [m.group(0) for m in new_re.finditer(text2)]; r_new = time.time() - t1
    results.append(('U71', '속도', 'metric', '같은 기계에서 예전 계산과 견줘: 같은 줄 찾기는 예전보다 느리지 않고·이름 찾기는 0.2배 이하 시간(결과 같음), 큰 PC(md 2000개 · 코드 300개 × 200줄)는 멈추지 않고 끝나며(180초 안) 점검·계획 단계에서 진행 상황(n / 전체)을 5번 넘게씩 낸다',
                    rb_.returncode == 0 and el < 180 and nchk > 5 and nren > 5 and w2 == g2 and len(w2) > 100 and t_new < 1.0 * t_old and A2 == B2 and r_new < 0.2 * r_old,
                    f'{rb_.returncode} 전체 {el:.1f}초 점검 {nchk}번 계획 {nren}번 / 같은 줄 {t_new:.2f}s vs {t_old:.2f}s 짝 {len(w2)} / 이름 {r_new:.3f}s vs {r_old:.3f}s {rb_.stderr.strip()[-60:]}'))
    # ---- 헛지적 줄이기(0.6.0): 실제 사용자 결과 160건 중 153건이 "그대로 둠"이었던 종류를 본뜬 가짜 프로젝트. 잡으면 안 되는 것과 여전히 잡아야 하는 것을 함께 둔다
    import tempfile
    qh = os.path.realpath(tempfile.mkdtemp(prefix='ad-prec-'))  # 실제 경로(/private/var…: git이 돌려주는 경로와 같게), git 저장소 밖(이 저장소 안이면 사본이 이 저장소의 일부로 묶인다)
    p1 = os.path.join(qh, 'work', 'p1')
    def wr(rel, text, base=p1):
        fp = os.path.join(base, rel)
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        open(fp, 'w', encoding='utf8').write(text)
    wr('.specify/memory/constitution.md', '# 원칙\n')
    wr('.claude/skills/speckit-analyze/SKILL.md', '---\nname: speckit-analyze\ndescription: 분석\n---\n'
       '- Check if `.specify/extensions.yml` exists in the project root.\n'
       '- If no hooks are registered or `.specify/extensions.yml` does not exist, skip silently.\n'
       '- Check if `FEATURE_DIR/checklists/requirements.md` exists.\n'
       '2. **IF EXISTS**: Load `docs/data-model.md` for entities\n'
       '- 있으면 `docs/optional-notes.md`도 읽는다\n'
       '- 층마다 `docs/layers/layerN.md`를 본다\n'
       '- 규칙은 `docs/real-missing.md`를 따른다\n')
    wr('docs/layers/layer1.md', '# 1층\n')
    wr('docs/my design.md', '# 설계\n')
    wr('docs/guide.md', '# 안내\n- [설계](my%20design.md)\n- [없는 문서](no%20such%20file.md)\n')
    wr('docs/prompt.md', '# 만들 문서\n1. 시스템 구성 — `![시스템 구성](그림/구성도.drawio.svg)` + 역할 3줄\n- 링크는 표준 마크다운만 (`[보기](참고/A1-목록.md)`, `![이름](그림/x.drawio.svg)`)\n- 지금 그림: ![현재](그림/now-missing.svg)\n')
    wr('docs/adr/0030-season-baseline.md', '# 결정\n- 그때 쓴 그림: `assets/old-shot.png`\n')
    wr('docs/STATUS.md', '# 상태\n- 지난 작업 보고: `reports/week-1.md`\n')
    wr('CLAUDE.md', '# 규칙\n- 지식 확인 기준: 2026-12-01\n- 사용자 결정(2026-09-05): 표는 3열로 쓴다\n'
       '- 회사 규칙은 work-start 스킬에 있다(2026-12-15 이 파일에서 옮김)\n- 배포 전에 2회차 검증에서 FAIL한 항목을 다시 본다\n- 2회차부터는 되돌린 자리만 다시 잰다\n- 3회 연속 실패하면 멈추고 묻는다\n- 까닭은 결정 문서(I-001)에 있다\n- 작업을 멈춘다(확인하지 못했다면 그 까닭)\n- 새 탭을 만들지 않는다(세 번 지적받았다)\n- 고치기 전에 멈추고 묻는다(기준: 3번 실패)\n- 초록 표시를 믿는다(시험이 통과했다는 뜻)\n- 5월에 정한 규칙이다(9번에 3번 실패)\n'
       '- 로그인은 새 창에서 연다. 2026-05-06에 바꿈. 닫을 때는 알린다(저장 안 됐으면 묻기)\n- 표는 다섯 줄까지. 2026-05-03에 스무 줄에서 바꿨다(좁은 화면은 다섯 줄)\n- 모든 변경은 실패하는 시험을 먼저 쓰고 통과시킨 뒤에 커밋한다는 원칙을 지킨다\n')
    build_fixture.git(p1, 'init')
    cp = os.path.join(qh, 'copies', 'p1-copy')  # git 없이 통째로 복사한 사본(다른 도구의 작업 폴더 등)
    shutil.copytree(p1, cp, ignore=shutil.ignore_patterns('.git'))
    T1 = build_fixture.T0
    for cwd_ in (p1, cp):
        build_fixture.jsonl(os.path.join(qh, '.claude', 'projects', re.sub(r'[^A-Za-z0-9]', '-', cwd_), 't.jsonl'), [
            {'type': 'user', 'cwd': cwd_, 'timestamp': T1, 'message': {'role': 'user', 'content': '문서 봐 줘'}},
            {'type': 'assistant', 'cwd': cwd_, 'timestamp': T1, 'message': {'id': 'm' + str(len(cwd_)), 'usage': {'input_tokens': 1, 'output_tokens': 1}, 'content': [
                tu('Read', {'file_path': os.path.join(cwd_, d)}) for d in ('docs/prompt.md', 'docs/guide.md', 'docs/adr/0030-season-baseline.md', 'docs/STATUS.md')]}}])
    rq = subprocess.run([sys.executable, os.environ.get('AUDIT_SCRIPT', os.path.join(ROOT, 'agent_doctor.py')), '--out', os.path.join(WORK, 'out-prec')], env=dict(os.environ, HOME=qh), capture_output=True, text=True)
    qi = rows(os.path.join(WORK, 'out-prec'), 'inaccurate')
    qu = rows(os.path.join(WORK, 'out-prec'), 'unneeded')
    qd = rows(os.path.join(WORK, 'out-prec'), 'duplicate')
    qtxt = lambda rs: ' || '.join(r['파일'] + ':' + r['내용'] for r in rs)
    hit = lambda rs, pat: [r for r in rs if re.search(pat, r['내용'])]
    results.append(('U72', '헛지적', 'metric', '조건문("Check if … exists", "does not exist", "IF EXISTS", "있으면")과 자리표시(FEATURE_DIR/…, layerN)가 든 경로는 "없는 파일"로 잡지 않음 — 지시로 쓴 진짜 없는 파일(real-missing.md)은 그대로 잡음',
                    rq.returncode == 0 and not hit(qi, r'extensions\.yml|FEATURE_DIR|data-model|optional-notes|layerN') and hit(qi, r'real-missing'), qtxt(qi)[:300]))
    results.append(('U73', '헛지적', 'metric', '주소 인코딩(%20)된 링크는 풀어서 확인: 있는 파일("my design.md")은 잡지 않고, 없는 파일("no such file.md")은 잡음',
                    not hit(qi, r'my%20design') and hit(qi, r'no%20such'), qtxt(hit(qi, r'%20'))[:200]))
    results.append(('U77', '헛지적', 'metric', '백틱(`) 안에 쓴 링크 모양("`![이름](그림/x.svg)`" — 다른 문서에 넣을 예시)은 확인하지 않고, 백틱 밖의 진짜 깨진 그림 링크는 그대로 잡음',
                    not hit(qi, r'구성도\.drawio|A1-목록|x\.drawio') and hit(qi, r'now-missing'), qtxt([r for r in qi if 'prompt.md' in r['파일']])[:300]))
    recs = [r for r in qi if re.search(r'old-shot|week-1', r['내용'])]
    results.append(('U74', '헛지적', 'metric', '결정 기록(docs/adr/)·상태 기록(STATUS.md) 속 없는 경로는 "지난 일을 적은 문장"(기록 속 언급, 참고)으로만 — 조치 필요가 아님',
                    len(recs) == 2 and all('기록 속 언급' in r['왜'] for r in recs), qtxt(recs)[:200]))
    results.append(('U75', '헛지적', 'metric', '날짜만 있는 기준일·결정일 표기("확인 기준: 날짜", "사용자 결정(날짜)")는 지난 일 기록이 아님 — "옮김" 같은 일이 함께 적힌 날짜는 그대로 잡음',
                    not hit(qu, r'확인 기준|사용자 결정') and hit(qu, r'옮김'), qtxt(qu)[:300]))
    results.append(('U178', '헛지적', 'metric', '지금 지킬 것(몇 회차부터, 연속 실패하면, 출처 번호, 하지 못했다면)은 이력이 아니고, 문서 관리가 잡는 줄 끝 괄호 속 지난 일은 여기서도 잡음',
                    not hit(qu, r'2회차|3회 연속|I-001|못했다면') and hit(qu, r'세 번 지적'), qtxt(qu)[:400]))
    qplan = json.load(open(os.path.join(WORK, 'out-prec', 'plan.json'), encoding='utf8')) if os.path.exists(os.path.join(WORK, 'out-prec', 'plan.json')) else {}
    asks = [r for r in qplan.get('rows', []) if r.get('kind') == 'hist']
    said, shown = ('\n'.join(str(r.get(k) or '') for r in asks) for k in ('prompt', 'where_html'))
    results.append(('U179', '헛지적', 'metric', '지울 자리로 칠하는 것은 지난 일뿐: 날짜가 든 줄이라도 줄 끝 괄호가 지킬 조건이면 칠하지 않고, 진짜 지난 일은 칠함',
                    '저장 안 됐으면 묻기' in shown and '<mark>(저장' not in shown and '<mark>(좁은' not in shown and '<mark>(세 번 지적받았다)</mark>' in shown, shown[:900]))
    results.append(('U180', '헛지적', 'metric', '기준과 뜻풀이가 든 괄호("기준: 3번 실패", "통과했다는 뜻")는 이력이 아니고, 몇 번에 몇 번 실패했다는 기록은 이력', not hit(qu, r'기준: 3번|통과했다는 뜻') and hit(qu, r'9번에 3번'), qtxt(qu)[:500]))
    results.append(('U181', '헛지적', 'metric', '지난 일을 지우라는 안내는 지금도 통하는 까닭을 남기라고 함(문서 관리·저장 위치 확인과 같은 말)', '지금도 통하는 까닭은 짧게 남겨' in said and all('지금도 통하는 까닭은 짧게 남기고' in r['how'] for r in asks) and '이유가 꼭 필요하면' not in json.dumps(asks, ensure_ascii=False), said[:300]))
    copy_in = any(t['included'] and t['top'].endswith('/copies/p1-copy') for t in qplan.get('targets', []))  # 전제: 사본도 점검 대상
    in_copy = [r for r in qi + qu + qd if '/copies/p1-copy/' in r['파일']]
    cross = [r for r in qd if ('p1-copy' in r['파일']) != ('p1-copy' in r.get('왜', ''))]
    results.append(('U76', '헛지적', 'metric', 'git 없이 통째로 복사한 사본(내용이 같은 파일)은 같은 지적을 두 번 하지 않음: 진짜 저장소(git) 쪽에만 지적, 사본과 원본 사이를 "중복"으로 잡지 않음',
                    copy_in and hit(qi, r'real-missing') and not in_copy and not cross, f'사본 대상 {copy_in} 사본 지적 {len(in_copy)} 사본-원본 중복 {len(cross)} {qtxt(in_copy)[:150]}'))
    shutil.rmtree(qh, ignore_errors=True)
    # ---- 결과 형식 번호: 예전 판 결과로는 AI 보고서를 만들지 않고 다시 검사하라고 알림
    oldd = os.path.join(WORK, 'out-old-format')
    os.makedirs(oldd, exist_ok=True)
    json.dump({'now': '2026-01-01T00:00', 'ntr': 1, 'rows': [{'id': 'aaaaaaaaaaaa', 'g': 0, 'k': '~/x', 'name': 'x', 'todo': '옛 판'}]}, open(os.path.join(oldd, 'plan.json'), 'w'))
    script0 = os.environ.get('AUDIT_SCRIPT', os.path.join(ROOT, 'agent_doctor.py'))
    ro = subprocess.run([sys.executable, script0, '--ai-report', oldd, '--report-out', os.path.join(WORK, 'old.md')], env=dict(os.environ, HOME=H), capture_output=True, text=True)
    results.append(('U61', '형식', 'metric', '결과 파일(plan.json)에 형식 번호가 있고, 형식 번호가 없는 예전 판 결과로 AI 보고서를 만들면 "다시 검사" 오류 한 줄(코드 2)',
                    isinstance(plan.get('format'), int) and ro.returncode == 2 and '다시 검사' in ro.stderr and 'Traceback' not in ro.stderr, f"format={plan.get('format')} {ro.returncode} {ro.stderr.strip()[:80]}"))
    # ---- 예상하지 못한 오류: 앱(--progress-json)에서는 오류 전문을 남기고 앱에서 못 쓰는 --debug 안내는 빼고, 명령에서는 한 줄 + --debug 안내
    script_ = os.environ.get('AUDIT_SCRIPT', os.path.join(ROOT, 'agent_doctor.py'))
    ea = subprocess.run([sys.executable, script_, '--out', os.path.join(WORK, 'out-err'), '--chars-per-token', '0', '--progress-json'], env=dict(os.environ, HOME=H), capture_output=True, text=True)
    ec = subprocess.run([sys.executable, script_, '--out', os.path.join(WORK, 'out-err2'), '--chars-per-token', '0'], env=dict(os.environ, HOME=H), capture_output=True, text=True)
    results.append(('U57', '오류', 'metric', '예상하지 못한 오류(일부러 0으로 나눔): 앱용 실행은 "오류:" 줄 + 오류 전문(Traceback), --debug 안내 없음 / 명령 실행은 한 줄 + --debug 안내, 전문 없음',
                    ea.returncode == 1 and '오류: 점검 중 예상하지 못한' in ea.stderr and 'Traceback' in ea.stderr and '--debug' not in ea.stderr
                    and ec.returncode == 1 and '--debug' in ec.stderr and 'Traceback' not in ec.stderr, ea.stderr.strip()[-100:]))
    # ---- 다른 사용자 데이터: 이상한 기록·설정·읽을 수 없는 파일이 있어도 검사는 끝까지, 건너뛴 수를 보인다 (맨 끝: 가짜 PC를 잠시 바꿨다 되돌린다)
    base_skip = plan.get('skipped') or {}
    tdirs = sorted(glob.glob(os.path.join(H, '.claude', 'projects', '*', '')))
    planted = []
    def put(p, text, mode=None):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'w', encoding='utf8').write(text)
        planted.append(p)
        if mode is not None:
            os.chmod(p, mode)
    bad_lines = ['[1,2]', '123', '"x"', 'null', '{bad json', '{"type":"assistant","message":"str"}',
                 '{"type":"assistant","message":{"id":"z","content":[{"type":"tool_use","name":"Read","input":"str"}]}}',
                 '{"type":"user","message":"str"}', '{"type":"attachment","attachment":{"type":"instructions","files":["a"]}}', '{"cwd":5}']
    put(os.path.join(tdirs[0], 'zz-bad-lines.jsonl'), '\n'.join(bad_lines) + '\n')                          # 깨진 줄 10, 읽을 줄이 없는 파일 1
    put(os.path.join(tdirs[0], 'zz-no-time.jsonl'), '{"type":"user","message":{"content":"hi"}}\n' * 2)     # 시각 없는 새 형식 파일 1
    put(os.path.join(tdirs[0], 'zz-empty.jsonl'), '{"type":"mode","mode":"x"}\n{"type":"last-prompt"}\n')              # 창만 열고 닫은 기록: 읽지 못한 것이 아니다
    put(os.path.join(tdirs[0], 'zz-locked.jsonl'), '{"type":"user"}\n', 0)                                    # 읽을 수 없는 기록 1
    put(os.path.join(H, 'project', 'beta', '.claude', 'settings.local.json'), '{"hooks": {"Stop": ["echo hi"]}}')  # 모양이 다른 설정 1
    put(os.path.join(H, 'project', 'gamma', '.claude', 'settings.local.json'), '[]')                        # 모양이 다른 설정 1
    put(os.path.join(H, 'project', 'alpha', 'docs', 'zz-locked.md'), '# 잠긴 문서\n내용\n', 0)              # 읽을 수 없는 문서 1
    outb = os.path.join(WORK, 'out-bad')
    rb = run(outb, H)
    plan_b = json.load(open(os.path.join(outb, 'plan.json'), encoding='utf8')) if os.path.exists(os.path.join(outb, 'plan.json')) else {}
    sk = plan_b.get('skipped') or {}
    want = {'기록 파일': 1, '형식 모를 기록': 2, '기록 줄': 10, '설정 파일': 2, '문서': 1}
    got = {k: sk.get(k, 0) - base_skip.get(k, 0) for k in want}
    results.append(('U53', '다른 PC', 'metric', '깨진 기록 줄·형식 모를 기록·읽을 수 없는 기록·모양이 다른 설정·읽을 수 없는 문서를 심어도 검사가 끝나고(종료 0), 건너뛴 수 = 심은 수',
                    rb.returncode == 0 and got == want, f'{rb.returncode} {got} {rb.stderr.strip()[-120:]}'))
    results.append(('U53b', '다른 PC', 'metric', '모양이 달라 건너뛴 기록 줄은 종류와 줄 수만 남기고 내용은 남기지 않음', plan_b.get('odd') == {'assistant': 2, 'attachment': 1, 'user': 3} and plan.get('odd') == {}, f"{plan_b.get('odd')} {plan.get('odd')}"))
    results.append(('U54', '다른 PC', 'metric', '심은 것 말고 나머지 결과(해결 계획 항목)는 심기 전과 같음', bool(prow0) and {r['id'] for r in plan_b.get('rows', [])} == {r['id'] for r in prow0}, f"{len(plan_b.get('rows', []))} vs {len(prow0)}"))
    results.append(('U55', '다른 PC', 'metric', '읽을 수 없는 문서를 "빈 파일"로 지적하지 않고, 요약 화면에 "읽지 못한" 수를 보임', bool(plan_b) and not any('zz-locked.md' in rd0(q) for q in glob.glob(os.path.join(outb, 'details', '*.csv')) + [os.path.join(outb, 'plan.json')]) and '읽지 못한' in rd0(os.path.join(outb, 'index.html')), ''))
    results.append(('U66', '다른 PC', 'metric', '읽지 못한 설정 파일의 이름을 결과에 남김(앱이 말할 수 있게), 켠 플러그인 이름도 남김',
                    sorted(x.split('/project/')[-1] for x in plan_b.get('unread') or []) == ['beta/.claude/settings.local.json', 'gamma/.claude/settings.local.json'] and isinstance(plan.get('plugins'), list) and plan.get('unread') == [], f"{plan_b.get('unread')} {plan.get('plugins')}"))
    gp = [r.get('guide_html') or '' for r in prow0]
    results.append(('U67', '안내', 'metric', '"노란 부분이 문제인 곳입니다"는 노란 표시가 있는 항목에만', any('노란 부분이 문제' in x for x in gp) and all(('노란 부분이 문제' in x) == ('<mark>' in x) for x in gp), sum('노란 부분이 문제' in x for x in gp)))
    pl_ = [r for r in prow0 if r.get('kind') == 'plugin']
    results.append(('U68', '안내', 'metric', '플러그인 권고는 진단서와 같게(통째로 켜고 끔) — "skill만 뺄 수 있는지"라고 하지 않음', bool(pl_) and not any('skill만 뺄' in json.dumps(r, ensure_ascii=False) for r in pl_), len(pl_)))
    # 없는 이름의 행방(진짜 git 저장소)
    import agent_doctor as AD
    hd = os.path.realpath(tempfile.mkdtemp(prefix='ad-hint-'))
    def put_hint(p, t):
        os.makedirs(os.path.dirname(os.path.join(hd, p)), exist_ok=True)
        open(os.path.join(hd, p), 'w', encoding='utf8').write(t)
    def mv_hint(a, b):
        os.makedirs(os.path.dirname(os.path.join(hd, b)), exist_ok=True)
        os.rename(os.path.join(hd, a), os.path.join(hd, b))
        save_hint()
    def save_hint():
        build_fixture.git(hd, 'add', '-A'); build_fixture.git(hd, 'commit', '-m', 'x')
    build_fixture.git(hd, 'init')
    long_ = lambda k: ''.join(f'{k} {i} 줄\n' for i in range(30))
    for p_, t_ in (('old/a.md', long_('가')), ('tmp/gone.md', long_('나')), ('css/tokens.css', long_('다')), ('x/one.md', long_('라')), ('y/README.md', '하나뿐'), ('p/twin.md', '1'), ('q/twin.md', '2'), ('js/buttons.js', 'b'), ('w/panel1.js', '1'), ('w/panel2.js', '2')):
        put_hint(p_, t_)
    L_ = ['- `old/a.md`와 `z/one.md`를 읽는다', '- [이름](../old/a.md) 참고', '- `tmp/gone.md`', '- `z/README.md` `z/twin.md`', '- `js/button.js`', '- `npm run biuld`', '- `npm run zzz`', '- `css/none.css` `w/panels.js`']
    put_hint('docs/G.md', '\n'.join(L_)); save_hint(); mv_hint('old/a.md', 'mid/a.md'); mv_hint('mid/a.md', 'new/b.md'); os.remove(os.path.join(hd, 'tmp/gone.md')); save_hint()
    fs_ = {os.path.relpath(os.path.join(d, f), hd) for d, _, ff in os.walk(hd) if '.git' not in d for f in ff}
    its_ = [(1, ['old/a.md', 'z/one.md'], ['']), (2, ['../old/a.md'], ['']), (3, ['tmp/gone.md'], ['']), (4, ['z/README.md', 'z/twin.md'], ['']), (5, ['js/button.js'], ['']), (6, ['biuld'], ['package.json에 "biuld" 스크립트가 없음']), (7, ['zzz'], ['package.json에 "zzz" 스크립트가 없음']), (8, ['css/none.css', 'w/panels.js'], [''])]
    hs_ = AD.find_hints(dict(path=os.path.join(hd, 'docs/G.md'), root=hd, items=its_), dict(proj_files={hd: fs_}, proj_scripts={hd: {'build', 'test'}}))
    got_ = {h['name']: h['to'] for h in hs_}
    results.append(('U94', '안내', 'metric', '없는 파일의 행방: 두 번 옮긴 것도 따라가고, 링크는 문서 자리에서, 지운 것은 날짜만, 비슷한 이름 하나·npm 이름까지. 흔한 이름·둘 이상·닮지 않은 것은 말하지 않음',
                    got_ == {'old/a.md': 'new/b.md', 'z/one.md': 'x/one.md', '../old/a.md': '../new/b.md', 'tmp/gone.md': None, 'js/button.js': 'js/buttons.js', 'npm run biuld': 'npm run build'} and bool(re.search(r'\d{4}-\d\d-\d\d에 없어졌습니다', next((h['why'] for h in hs_ if h['name'] == 'tmp/gone.md'), ''))), hs_))
    results.append(('U91', '안내', 'metric', '바꿀 줄: 한 줄에 틀린 이름이 둘이면 한 번에 고친 줄 하나, 다른 글자는 그대로',
                    [h['line'] for h in hs_ if h['line']] == ['- `new/b.md`와 `x/one.md`를 읽는다', '- [이름](../new/b.md) 참고', '- `js/buttons.js`', '- `npm run build`'] and AD._swap('build build:x a/build', 'build', 'B') == 'B build:x a/build', [h['line'] for h in hs_]))
    hh_ = AD.hints_html([dict(name='<a>', to='<b>', why='w', line='<i>', ln=3)])
    results.append(('U92', '안내', 'metric', '행방 칸은 이름을 글자로 보이고 바꿀 줄을 복사하게 함', '<a>' not in hh_ and '&lt;b&gt;' in hh_ and 'data-copy="&lt;i&gt;"' in hh_ and '3번째 줄' in hh_, hh_))
    shutil.rmtree(hd)
    pt_ = {p['name']: p for p in plan.get('plugtable') or []}
    results.append(('U93', '안내', 'metric', '플러그인 표: 깐 것 모두, 설치 이름·켜짐·부른 횟수', set(pt_) == {'plug-mcp', 'plug-dead', 'plug-hook', 'plug-off'} and not pt_['plug-off']['on'] and pt_['plug-dead']['id'] == 'plug-dead@m' and pt_['plug-dead']['on'] and pt_['plug-dead']['used'] == 0 and pt_['plug-hook']['hooks'] == 1 and pt_['plug-mcp']['used'] > 0, pt_))
    of_ = [(r['kind'], (re.search(r'<h3>관련 명령: (/[^<]*)<', r['guide_html']) or [None, None])[1], r) for r in prow0]
    results.append(('U95', '안내', 'metric', 'Claude Code의 같은 점검 안내: 플러그인은 /skill-doctor, 규칙이 없는 파일·명령을 가리키면 prompt-audit, 규칙이 아닌 문서·훅·겹침에는 붙이지 않음',
                    all(o == '/skill-doctor' and '사용량은 들지 않습니다' in r['guide_html'] for k, o, r in of_ if k == 'plugin') and any(k == 'plugin' for k, o, r in of_) and any(o == '/doctor prompt-audit' for k, o, r in of_ if k == 'missing') and all((o == '/doctor prompt-audit') == r['title'].startswith('규칙') for k, o, r in of_ if k == 'missing') and len({o for k, o, r in of_ if k == 'missing'}) == 2 and all(o is None for k, o, r in of_ if k not in ('plugin', 'synced', 'long', 'missing')), sorted({(k, str(o)) for k, o, r in of_})))
    results.append(('U80', '안내', 'metric', '플러그인 항목에 끄기·되돌리기 명령(설치 이름 그대로, 계정 범위)이 안내와 지시서에 있음',
                    bool(pl_) and all([c['cmd'] for c in r['cmds']] == [f'claude plugin {x} {r["k"].split(" ", 1)[1]}@m --scope user' for x in ('disable', 'enable')] and all(html.escape(c['cmd']) in r['guide_html'] for c in r['cmds']) for r in pl_), [r.get('cmds') for r in pl_]))
    asks_ = [(r, html.unescape(re.search(r'data-copy="([^"]*)">Claude에게 맡길 말 복사', r['guide_html'], re.S).group(1))) for r in prow0]
    results.append(('U81', '안내', 'metric', '항목 하나만 맡길 말: 할 일·까닭·그대로 둬도 되는 경우가 있고, 허락 뒤에만 바꾸게 하며, 홈 경로가 없음',
                    bool(asks_) and all(a.startswith(r['prompt']) and r['problem'] in a and r['keep'] in a and '내가 좋다고 하면 바꿔 줘' in a and H + '/' not in a and 'data-copy="' + html.escape(a) + '"' in r['guide_html'] for r, a in asks_), next((a for r, a in asks_), '')[:300]))
    wt_ = plan.get('watch') or []
    results.append(('U82', '안내', 'metric', '바뀐 것을 볼 파일: 규칙과 설정이 있고, 저절로 바뀌는 메모리·플러그인 속 파일은 없으며 겹치지 않음',
                    any(x['path'].endswith('/CLAUDE.md') for x in wt_) and any(x['kind'] == 'hooks' for x in wt_) and not any(w in x['path'] for x in wt_ for w in ('/memory/', '/plugins/', '/skills/synced/')) and len({x['path'] for x in wt_}) == len(wt_), len(wt_)))
    hk_ = [r for r in prow0 if r.get('kind') == 'hook']
    results.append(('U69', '안내', 'metric', '없는 훅 스크립트: 확인 명령이 그 스크립트 자리를 보고, 맡길 문장은 "실행해"로 끝나지 않으며 바꾸기 전에 보여 달라고 함',
                    bool(hk_) and all('실행해.' not in r['prompt'] and '먼저 보여' in r['prompt'] and any(c_['cmd'].startswith('test -e ') and re.search(r'\.(js|mjs|sh|py|cjs|ts)', c_['cmd']) for c_ in r['checks']) for r in hk_), [(r['prompt'], r['checks'][0]['cmd']) for r in hk_][:1]))
    # ---- 실사용 후기 2회차(0.8.2)
    ww = {k.split('/project/')[-1]: v for k, v in (plan_b.get('unread_why') or {}).items()}
    broken = os.path.join(WORK, 'broken.json')
    open(broken, 'w', encoding='utf8').write('{\n "hooks": {},\n "비밀값" "x"\n}\n')
    why = subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import agent_doctor as a; print(a._why_unread(sys.argv[2])); print(a._plain_project("(계정)"), a._plain_project("결제 (v2)"))', ROOT, broken], capture_output=True, text=True).stdout
    results.append(('U77', '다른 PC', 'metric', '읽지 못한 설정 파일마다 어디가 왜 깨졌는지 남기고 파일 내용은 담지 않음, 괄호로 끝나는 폴더 이름은 그대로',
                    'hooks 칸' in ww.get('beta/.claude/settings.local.json', '') and '{ }' in ww.get('gamma/.claude/settings.local.json', '') and '3번째 줄' in why and '비밀값' not in why and '계정 결제 (v2)' in why, f'{ww} {why}'))
    for p in planted:  # 가짜 PC 되돌리기
        os.chmod(p, 0o644)
        os.remove(p)
    dupf = [os.path.join(H, 'project', q_, '.claude', 'rules', 'zz-short-%s.md' % q_) for q_ in ('beta', 'gamma')]
    for q_ in dupf:
        put(q_, '# 짧은 규칙\n- 커밋 전에 시험을 꼭 돌린다\n- 짧다\n')
    outd = os.path.join(WORK, 'out-short')
    run(outd, H)
    plan_d = json.load(open(os.path.join(outd, 'plan.json'), encoding='utf8'))
    sd = [r for r in plan_d['rows'] if r['kind'] == 'dup' and '커밋 전에 시험' in json.dumps(r, ensure_ascii=False)]
    ignp = os.path.join(WORK, 'ign-short.json')
    json.dump({'ids': [sd[0]['id']] if sd else []}, open(ignp, 'w', encoding='utf8'))
    outd2 = os.path.join(WORK, 'out-short-ign')
    run(outd2, H, ignore=ignp)
    plan_d2 = json.load(open(os.path.join(outd2, 'plan.json'), encoding='utf8'))
    results.append(('U78', '중복', 'metric', '두 파일에 똑같이 적힌 짧은 규칙(10~24자)도 진단서처럼 한 묶음으로 잡고, 더 짧은 줄은 빼며, 숨긴 번호를 결과에 남김(되돌린 것을 새 문제로 세지 않게)',
                    len(sd) == 1 and not any('"짧다' in (r.get('todo') or '') for r in plan_d['rows']) and len(plan_d['rows']) == len(prow0) + 1 and plan_d2.get('ignored_ids') == [sd[0]['id']] and plan_d.get('ignored_ids') == [], f"{len(sd)} {len(plan_d['rows'])} vs {len(prow0)} {plan_d2.get('ignored_ids')}"))
    # ---- 실사용 후기 3회차(0.8.3)
    for q_ in dupf:
        put(q_, '# 짧은 규칙\n- 문서는 결론부터 쓴다\n- 짧다\n')
    acc_f = os.path.join(H, '.claude', 'rules', 'zz-acc.md')
    put(acc_f, '# 공통\n- 답은 표로 정리한다\n')
    put(dupf[0], '# 짧은 규칙\n- 문서는 결론부터 쓴다\n- 짧다\n- 답은 표로 정리한다\n')
    oute = os.path.join(WORK, 'out-apart')
    run(oute, H)
    rows_e = json.load(open(os.path.join(oute, 'plan.json'), encoding='utf8'))['rows']
    ap = [r for r in rows_e if r['kind'] == 'dup' and '문서는 결론부터' in json.dumps(r, ensure_ascii=False)]
    ac = [r for r in rows_e if r['kind'] == 'dup' and '답은 표로 정리' in json.dumps(r, ensure_ascii=False)]
    results.append(('U79', '중복', 'metric', '기호·띄어쓰기를 빼면 9자인 짧은 규칙도 통째로 같으면 겹친 것으로 셈, 더 짧은 줄("짧다")은 뺌', len(ap) == 1 and len(ac) == 1 and not any(r['kind'] == 'dup' and '"짧다' in r['todo_line'] + r['how'] for r in rows_e), f'{len(ap)} {len(ac)}'))
    apj = json.dumps(ap, ensure_ascii=False); acj = json.dumps(ac, ensure_ascii=False)
    results.append(('U80', '중복', 'metric', '따로 여는 두 프로젝트의 같은 규칙은 지우라고 하지 않음(취소선·"지움"·"직접 잼" 없음, 공통 파일로 옮기거나 그대로), 계정 규칙과 겹친 것은 지우라고 함',
                    bool(ap) and ap[0]['apart'] and '지움 —' not in apj and 'class=\\"ln del' not in apj and ' del\\"' not in apj and '직접 잼' not in apj and '그대로 둡니다' in apj and '한쪽에서만 지우지는 마' in ap[0]['prompt'] and '나머지' not in ap[0]['prompt']
                    and bool(ac) and not ac[0]['apart'] and '지움 —' in acj, apj[:500]))
    os.remove(acc_f); planted.remove(acc_f)
    for q_ in dupf:
        os.remove(q_); planted.remove(q_)
    sc = subprocess.run([sys.executable, '-c', '''import sys, os; sys.path.insert(0, sys.argv[1]); import structure as s
h = os.path.expanduser("~")
A = s.apart
print([A(["/w/a/CLAUDE.md", "/w/b/CLAUDE.md"]), A(["/w/CLAUDE.md", "/w/b/CLAUDE.md"]), A([h + "/.claude/CLAUDE.md", "/w/b/CLAUDE.md"]), A(["/w/a/CLAUDE.md", "/w/a/.claude/rules/x.md"]), A(["/w/a/CLAUDE.md", "/w/ab/CLAUDE.md"]), A(["/w/a/CLAUDE.md", "/w/b/docs/x.md"]), A([h + "/.claude/projects/p/memory/MEMORY.md", "/w/a/CLAUDE.md"])])''', ROOT], capture_output=True, text=True).stdout.strip()
    results.append(('U81', '중복', 'metric', '따로 읽히는지: 다른 프로젝트끼리만 참(위 폴더·계정·같은 프로젝트·모르는 문서는 거짓, 이름 앞부분만 같은 폴더는 다른 프로젝트)', sc == '[True, False, False, False, True, False, False]', sc))
    dsum = os.path.join(WORK, 'dsum.json')
    pn = next(r for r in prow0 if r['kind'] == 'plugin')['k'].replace('플러그인 ', '')
    json.dump({'big': dict(name=pn, uses=0, blocks=64, hooks=1, days=26)}, open(dsum, 'w', encoding='utf8'), ensure_ascii=False)
    air = {}
    for nm_, ex_ in (('with', ['--diag-summary', dsum]), ('without', [])):
        f_ = os.path.join(WORK, 'air-%s.md' % nm_)
        subprocess.run([sys.executable, os.path.join(ROOT, 'agent_doctor.py'), '--ai-report', out1, '--scope', 'all', '--report-out', f_] + ex_, capture_output=True, text=True, env=dict(os.environ, HOME=H))
        air[nm_] = rd0(f_)
    results.append(('U82', '안내', 'metric', 'AI 지시서도 진단서와 같은 권고(끄기·막힌 횟수·잃는 것)를 그 플러그인 항목에만 적고, 훅이 도는 것을 켜 둘 이유로 적지 않음',
                    '끄기(권장)' in air['with'] and '64번' in air['with'] and air['with'].count('진단서의 권고') == 1 and '훅 1개' in air['with'] and '진단서의 권고' not in air['without'] and '항목' in air['without'] and '쓰고 있습니다' not in air['with'] and '꼭 켜 둬야' not in air['with'], air['with'][:200]))
    top_b = os.path.join(H, 'project', 'beta')
    frule = os.path.join(top_b, '.claude', 'rules', 'zz-fail.md')
    put(frule, '# 실패\n- 규칙은 `docs/zz-none.md`를 먼저 읽는다\n')
    tr = []
    for i_, (inp_, name_, err_, txt_) in enumerate([(dict(file_path=os.path.join(top_b, 'docs/zz-none.md')), 'Read', True, 'File does not exist.')] * 3 + [
            (dict(file_path=os.path.join(top_b, 'docs/zz-none.md')), 'Read', True, 'PreToolUse:Read hook error: [node g.js]: 막음'), (dict(file_path=os.path.join(top_b, 'docs/zz-other.md')), 'Read', True, 'File does not exist.'), (dict(command='cat x'), 'Bash', False, 'ok')]):
        c_ = dict(cwd=top_b, timestamp='2026-12-10T01:00:%02dZ' % i_, sessionId='zz')
        tr += [dict(c_, type='assistant', message=dict(id='zz%d' % i_, content=[dict(type='tool_use', id='zt%d' % i_, name=name_, input=inp_)])), dict(c_, type='user', message=dict(content=[dict(type='tool_result', tool_use_id='zt%d' % i_, is_error=err_, content=txt_)]))]
    put(os.path.join(tdirs[0], 'zz-fail.jsonl'), '\n'.join(json.dumps(x) for x in tr) + '\n')
    outfl = os.path.join(WORK, 'out-fail')
    run(outfl, H)
    fr = [r for r in json.load(open(os.path.join(outfl, 'plan.json'), encoding='utf8'))['rows'] if (r.get('path') or '').endswith('zz-fail.md')]
    results.append(('U83', '해결 계획', 'metric', '없는 파일을 가리키는 항목에 기록에서 실제로 실패한 횟수(3번)를 남김 — 훅이 막은 것과 다른 파일의 실패는 세지 않음', [r.get('fails') for r in fr] == [3], [(r.get('fails'), r['title']) for r in fr]))
    for p in (frule, os.path.join(tdirs[0], 'zz-fail.jsonl')):
        os.remove(p); planted.remove(p)
    # ---- 남의 파일 이름·내용이 화면·확인 명령에 들어갈 때: 태그는 글자로, 이상한 파일 이름이 든 명령을 돌려도 심은 명령이 실행되지 않음
    wf = os.path.join(H, 'project', 'beta', '.claude', 'rules', "we ird '한글' $(touch PWNED).md")
    put(wf, '# 이상한 규칙\n- 진입점: `src/none-weird.ts` 를 본다 <script>alert(1)</script>\n')
    outw = os.path.join(WORK, 'out-weird')
    run(outw, H)
    plan_w = json.load(open(os.path.join(outw, 'plan.json'), encoding='utf8')) if os.path.exists(os.path.join(outw, 'plan.json')) else {}
    wrow = next((r for r in plan_w.get('rows', []) if 'we ird' in (r.get('path') or '') and r['g'] == 0), None)
    htmls = glob.glob(os.path.join(outw, '**', '*.html'), recursive=True)
    raw = [os.path.relpath(q, outw) for q in htmls if '<script>alert' in rd0(q)]
    escaped = [q for q in htmls if '&lt;script&gt;alert' in rd0(q)]
    amw = rd0(os.path.join(outw, 'ai-report.md'))
    md_raw_outside = any('<script>alert' in seg for seg in re.split(r'```[a-z]*\n.*?\n```', amw, flags=re.S))
    for c in (wrow or {}).get('checks') or []:
        subprocess.run(['bash', '-c', c['cmd']], env=dict(os.environ, HOME=H), capture_output=True, text=True, cwd=WORK, timeout=60)
    pwned = [q for q in (os.path.join(WORK, 'PWNED'), os.path.join(H, 'PWNED'), os.path.join(outw, 'PWNED')) if os.path.exists(q)]
    results.append(('U62', '안전', 'metric', '이상한 이름(공백·따옴표·한글·$(touch …))의 규칙 파일과 <script>가 든 줄: 지적은 되고, 모든 HTML에서 태그는 글자로, AI 보고서에선 코드 칸 안에만, 확인 명령을 돌려도 심은 명령이 실행되지 않음',
                    bool(wrow) and bool(wrow.get('checks')) and not raw and bool(escaped) and '<script>alert' in amw and not md_raw_outside and not pwned,
                    f"지적 {bool(wrow)} 날것 {raw[:2]} 글자로 {len(escaped)} 보고서 코드 칸 밖 {md_raw_outside} PWNED {pwned}"))
    os.chmod(wf, 0o644); os.remove(wf); planted.remove(wf)
    gs = os.path.join(H, '.claude', 'settings.json')
    ip_ = os.path.join(H, '.claude', 'plugins', 'installed_plugins.json')
    keep_gs, keep_ip = rd0(gs), rd0(ip_)
    try:
        d_ = json.loads(keep_gs or '{}'); d_['enabledPlugins'] = ['x']
        open(gs, 'w').write(json.dumps(d_))
        open(ip_, 'w').write(json.dumps({'plugins': {'x@y': ['str']}}))
        rp_ = run(os.path.join(WORK, 'out-bad2'), H)
        sk2 = (json.load(open(os.path.join(WORK, 'out-bad2', 'plan.json'), encoding='utf8')) if os.path.exists(os.path.join(WORK, 'out-bad2', 'plan.json')) else {}).get('skipped') or {}
    finally:
        open(gs, 'w').write(keep_gs)
        if keep_ip:
            open(ip_, 'w').write(keep_ip)
        else:
            os.remove(ip_)
    results.append(('U56', '다른 PC', 'metric', '계정 설정의 플러그인 목록·설치 목록 모양이 달라도 검사가 끝나고 "설정 파일"로 셈', rp_.returncode == 0 and sk2.get('설정 파일', 0) - base_skip.get('설정 파일', 0) >= 2, f'{rp_.returncode} {sk2} {rp_.stderr.strip()[-100:]}'))
    # ---- 안내대로 고치면 다시 검사했을 때 그 항목이 사라짐(종류마다) — 가짜 PC를 실제로 고친다(맨 끝: 되돌리지 않음, 다음 실행 때 새로 만듦)
    import html as _html
    marks = lambda r: [_html.unescape(m) for m in re.findall(r'<mark>(.*?)</mark>', r.get('where_html') or '')]
    fixed = {}
    for r in prow0:
        kd, fp_ = r.get('kind'), r.get('path') or ''
        if kd in ('missing', 'mention') and os.path.isfile(fp_):
            ms = marks(r)
            ls = open(fp_, encoding='utf8').read().split('\n')
            open(fp_, 'w', encoding='utf8').write('\n'.join(l for l in ls if not any(m in l for m in ms)))  # 가리키는 줄을 지운다
            fixed[r['id']] = kd
        elif kd == 'vague' and os.path.isfile(fp_):
            t = open(fp_, encoding='utf8').read()
            for m in marks(r):
                t = t.replace(m, '')  # 애매한 말을 뺀다
            open(fp_, 'w', encoding='utf8').write(t)
            fixed[r['id']] = kd
        elif kd == 'long' and os.path.isfile(fp_):
            ls = open(fp_, encoding='utf8').read().split('\n')
            open(fp_, 'w', encoding='utf8').write('\n'.join(ls[:150]))  # 200줄 아래로
            fixed[r['id']] = kd
        elif kd == 'dup' and r.get('apart'):   # 따로 여는 프로젝트끼리: 안내대로 공통 파일로 옮기고 모두에서 지운다
            t0 = _html.unescape(re.sub(r'<span class="no">.*?</span>|<[^>]+>', '', re.search(r'<div class="cl">.*?</div>', r['where_html']).group(0))).strip()
            for q in glob.glob(os.path.join(H, 'project', '**', '*.md'), recursive=True) + glob.glob(os.path.join(H, 'project', '*', '.claude', '**', '*.md'), recursive=True):
                if t0[:30] in rd0(q):
                    ls = rd0(q).split('\n')
                    open(q, 'w', encoding='utf8').write('\n'.join(l for l in ls if t0[:30] not in l))
            open(os.path.join(H, '.claude', 'CLAUDE.md'), 'a', encoding='utf8').write('\n' + t0 + '\n')
            fixed[r['id']] = kd
        elif kd == 'dup':
            keep_line = next((_html.unescape(re.sub(r'<[^>]+>', '', x)).split('남김 — ', 1)[1] for x in re.findall(r'<div class="(?:cl|ln)[^"]*">.*?</div>', r.get('show') or '') if '남김 — ' in x), '')
            for q in glob.glob(os.path.join(H, '**', '*.md'), recursive=True):
                if os.path.realpath(q) != os.path.realpath(fp_) and keep_line and keep_line[:30] in rd0(q):
                    ls = rd0(q).split('\n')
                    open(q, 'w', encoding='utf8').write('\n'.join(l for l in ls if keep_line[:30] not in l))  # 한 곳만 남긴다
            fixed[r['id']] = kd
        elif kd == 'folder' and os.path.isdir(os.path.expanduser(r['k'].replace('~', H, 1))):
            shutil.move(os.path.expanduser(r['k'].replace('~', H, 1)), os.path.join(WORK, 'archived-' + r['id']))  # 보관 폴더로 옮긴다
            fixed[r['id']] = kd
        elif kd == 'synced':
            gs2 = os.path.join(H, '.claude', 'settings.json')
            d2 = json.loads(rd0(gs2) or '{}'); d2['syncClaudeAiSkills'] = False
            open(gs2, 'w').write(json.dumps(d2))  # claude.ai skill 내려받기 끄기
            sy = os.path.join(H, '.claude', 'skills', 'synced')
            if os.path.isdir(sy):
                shutil.move(sy, os.path.join(WORK, 'archived-synced'))  # 이미 내려온 폴더는 휴지통으로(안내 2단계)
            fixed[r['id']] = kd
    outf = os.path.join(WORK, 'out-fixed')
    run(outf, H)
    left = {r['id'] for r in (json.load(open(os.path.join(outf, 'plan.json'), encoding='utf8')) if os.path.exists(os.path.join(outf, 'plan.json')) else {}).get('rows', [])}
    still = sorted({k for i, k in fixed.items() if i in left})
    kinds_done = sorted(set(fixed.values()))
    results.append(('U65', '고치기', 'metric', '안내대로 고치면 다시 검사했을 때 그 항목이 사라짐 — 없는 이름·이름만 나옴·애매한 말·너무 긴 규칙·겹친 문장·안 읽힌 폴더·claude.ai skill',
                    set(kinds_done) >= {'missing', 'mention', 'vague', 'long', 'dup', 'folder', 'synced'} and not still and all(marks(r) for r in prow0 if r.get('kind') == 'vague'), f'고친 종류 {kinds_done} / 안 사라진 종류 {still}'))
    fails = [x for x in results if not x[4]]
    lines = ['# 정답 시험 결과', '', f'통과 {len(results) - len(fails)} / {len(results)}', '', '| # | 점검 | 기대 | 경우 | 결과 | 비고 |', '|---|---|---|---|---|---|']
    lines += [f"| {c} | {cat} | {exp} | {d} | {'통과' if ok else '**실패**'} | {note} |" for c, cat, exp, d, ok, note in results]
    open(os.path.join(HERE, 'golden-report.md'), 'w', encoding='utf8').write('\n'.join(lines) + '\n')
    for c, cat, exp, d, ok, note in results:
        print(f"{'통과' if ok else '실패'}  {c}  {cat:10s} {exp:8s} {d}  ({note})")
    print(f'\n통과 {len(results) - len(fails)} / {len(results)}')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
