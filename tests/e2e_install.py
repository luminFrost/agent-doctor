#!/usr/bin/env python3
"""사용 시험(E2E): 처음 쓰는 사람처럼 설치 → 실행 → 결과 열기 → 해결 계획대로 고치기 → 다시 점검.
가짜 홈(tests/_e2e/home)에서만 하므로 실제 PC 설정은 바뀌지 않는다.
  python3 tests/e2e_install.py            → 표 출력 + tests/e2e-report.md, 하나라도 실패하면 종료 코드 1
  ELECTRON_DIR=<electron이 설치된 폴더> 를 주면 그 폴더의 npx electron으로 화면 클릭 시험을 한다. 없으면 그 단계는 "건너뜀"."""
import glob, json, os, re, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import build_fixture

WORK = os.environ.get('E2E_WORK') or os.path.join(HERE, '_e2e')
ELECTRON_DIR = os.environ.get('ELECTRON_DIR', os.path.join(ROOT, 'app'))
results = []


def step(sid, desc, ok, note=''):
    results.append((sid, desc, bool(ok), note))
    print(f"{'통과' if ok else '실패'}  {sid}  {desc}  {note}")


def run(cmd, home, cwd=None):
    env = dict(os.environ, HOME=home, PATH=os.path.join(home, '.local', 'bin') + os.pathsep + os.environ.get('PATH', ''))
    env.pop('PYTHONPATH', None)
    return subprocess.run(cmd, cwd=cwd or home, env=env, capture_output=True, text=True)


def last(r):
    return ((r.stderr or r.stdout).strip().splitlines() or [''])[-1][:140]


def links_ok(out):
    bad = []
    for p in glob.glob(os.path.join(out, '**', '*.html'), recursive=True):
        h = open(p, encoding='utf8').read()
        for href in re.findall(r'href="([^"#]+)(?:#[^"]*)?"', h):
            if re.match(r'^[a-z]+:', href):
                continue
            if not os.path.exists(os.path.normpath(os.path.join(os.path.dirname(p), href))):
                bad.append(f'{os.path.relpath(p, out)} → {href}')
    return bad


def ui_click(fixplan):
    if not os.path.isdir(os.path.join(ELECTRON_DIR, 'node_modules', 'electron')) or not shutil.which('npx'):
        return None, 'Electron·npx 없음(깨끗한 PC·자동 시험) — 건너뜀'
    r = subprocess.run(['npx', 'electron', os.path.join(HERE, 'ui_check.cjs'), fixplan], cwd=ELECTRON_DIR, capture_output=True, text=True, timeout=120)
    return r.returncode == 0, (r.stdout.strip().splitlines() or [''])[-1][:120]


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    H = build_fixture.build(WORK)
    # 1. 만들기·설치
    b = subprocess.run(['bash', os.path.join(ROOT, 'tools', 'build.sh')], cwd=ROOT, capture_output=True, text=True)
    exe = os.path.join(ROOT, 'dist', 'agent-doctor')
    step('E01', '실행 파일 만들기(tools/build.sh → dist/agent-doctor, 파일 하나)', b.returncode == 0 and os.path.isfile(exe), last(b))
    i = run(['bash', os.path.join(ROOT, 'install.sh')], H)
    inst = os.path.join(H, '.local', 'bin', 'agent-doctor')
    step('E02', '설치(install.sh → ~/.local/bin/agent-doctor, 실행 권한)', i.returncode == 0 and os.access(inst, os.X_OK), last(i))
    v = run(['agent-doctor', '--version'], H)
    step('E03', '설치한 명령으로 --version', v.returncode == 0 and re.search(r'\d+\.\d+\.\d+', v.stdout), v.stdout.strip()[:60] or last(v))
    hp = run(['agent-doctor', '--help'], H)
    step('E04', '--help가 한국어 안내와 주요 옵션(--out --compare --until --config --open)', hp.returncode == 0 and all(o in hp.stdout for o in ('--out', '--compare', '--until', '--config', '--open')) and '점검' in hp.stdout, last(hp))
    # 2. 옵션 없이 실행
    r1 = run(['agent-doctor'], H)
    outs = sorted(glob.glob(os.path.join(H, 'agent-doctor-reports', '*', 'index.html')))
    out1 = os.path.dirname(outs[-1]) if outs else ''
    step('E05', '옵션 없이 실행 → ~/agent-doctor-reports/<날짜>/ 에 결과, 경로를 알려 줌', r1.returncode == 0 and out1 and out1 in r1.stdout, last(r1))
    step('E06', '실행 중 파이썬 오류 내용(Traceback)이 보이지 않음', 'Traceback' not in r1.stderr + r1.stdout, '')
    # 3. 결과 열기
    bad = links_ok(out1) if out1 else ['결과 없음']
    step('E07', '결과의 모든 링크가 실제 파일', not bad, f'깨진 링크 {len(bad)}개 ' + '; '.join(bad[:3]))
    ok, note = ui_click(os.path.join(out1, 'fixplan.html')) if out1 else (False, '결과 없음')
    step('E08', '해결 계획 화면을 띄워 체크하면 고른 것·바뀌는 줄·아끼는 양·할 일 목록이 바뀜', ok if ok is not None else True, note if ok is not None else '건너뜀: ' + note)
    fx = open(os.path.join(out1, 'fixplan.html'), encoding='utf8').read() if out1 else ''
    step('E09', '해결 계획에 이번에 고칠 세 가지가 보임(없는 hook gone.js, 안 쓰는 플러그인 plug-dead, 이력 줄)', all(w in fx for w in ('gone.js', '플러그인 plug-dead', '70번에 1번 실패')), '')
    # 4. 사람처럼 고치기(해결 계획의 할 일대로)
    WT = os.path.join(H, 'wt', 'alpha-wt')
    os.makedirs(os.path.join(WT, 'hooks'), exist_ok=True)
    open(os.path.join(WT, 'hooks', 'gone.js'), 'w').write('// 만든 hook\n')  # ① 없는 hook 스크립트를 만듦
    sp = os.path.join(H, '.claude', 'settings.json')
    s = json.load(open(sp))
    s['enabledPlugins']['plug-dead@m'] = False  # ② 안 쓰는 플러그인을 끔
    json.dump(s, open(sp, 'w'), indent=1)
    dv = os.path.join(WT, '.claude', 'rules', 'dev.md')
    body = open(dv, encoding='utf8').read()
    open(dv, 'w', encoding='utf8').write(body.replace('(혼자 40번 통과, 부하 중 70번에 1번 실패)', ''))  # ③ 이력 괄호를 지움
    # 5. 다시 점검 + 비교
    out2 = os.path.join(H, 'agent-doctor-reports', 'after')
    r2 = run(['agent-doctor', '--out', out2, '--compare', out1], H)
    idx2 = open(os.path.join(out2, 'index.html'), encoding='utf8').read() if r2.returncode == 0 else ''
    cmp_rows = dict(re.findall(r'<tr><td>([^<]+)</td><td>\d+</td><td>\d+</td><td>(증감 [^<]+)</td></tr>', idx2))
    step('E10', '다시 점검(--compare)이 지난 결과와 비교표를 보임', r2.returncode == 0 and '지난 점검과 비교' in idx2, last(r2))
    step('E11', '고친 만큼 줄어듦: 정확하지 않음·쓰지 않음·정리 후보가 각각 감소', all(cmp_rows.get(k, '').startswith('증감 -') for k in ('정확하지 않음', '쓰지 않음', '정리 후보')), str(cmp_rows))
    fx2 = open(os.path.join(out2, 'fixplan.html'), encoding='utf8').read() if r2.returncode == 0 else ''
    step('E12', '고친 항목은 해결 계획에서 사라짐', fx2 and not any(w in fx2 for w in ('gone.js', '플러그인 plug-dead', '70번에 1번 실패')), '')
    # 6. 예외 경우
    H2 = os.path.join(WORK, 'fresh-home')
    os.makedirs(H2)
    r3 = run(['python3', exe], H2)
    o3 = sorted(glob.glob(os.path.join(H2, 'agent-doctor-reports', '*', 'index.html')))
    step('E13', 'Claude를 처음 설치해 기록이 없는 사람: 오류 없이 끝나고 "개선할 점 없음"이 아니라 "검사할 기록을 찾지 못함 — 찾아본 곳"(요약·명령 출력)', r3.returncode == 0 and o3 and '기록을 찾지 못했습니다' in open(o3[-1], encoding='utf8').read() and '찾아본 곳' in open(o3[-1], encoding='utf8').read() and '기록을 찾지 못했습니다' in r3.stdout and 'Traceback' not in r3.stderr, last(r3))
    badc = os.path.join(WORK, 'bad.json')
    open(badc, 'w').write('{ "checks": { 이건 JSON이 아님 ')
    r4 = run(['agent-doctor', '--config', badc, '--out', os.path.join(WORK, 'o4')], H)
    step('E14', '깨진 설정 파일: 사람이 읽는 안내, Traceback 없음, 종료 코드 2', r4.returncode == 2 and '설정 파일' in r4.stderr and 'Traceback' not in r4.stderr, last(r4))
    r5 = run(['agent-doctor', '--out', '/dev/null/x'], H)
    step('E15', '결과 폴더를 만들 수 없음: 사람이 읽는 안내, Traceback 없음, 종료 코드 2', r5.returncode == 2 and '결과 폴더' in r5.stderr and 'Traceback' not in r5.stderr, last(r5))
    r6 = run(['agent-doctor', '--until', '어제'], H)
    step('E16', '잘못된 --until 값: 사람이 읽는 안내와 예시, Traceback 없음, 종료 코드 2', r6.returncode == 2 and '--until' in r6.stderr and 'Traceback' not in r6.stderr, last(r6))
    if os.path.exists('/usr/bin/python3'):  # Mac에 기본으로 깔린 파이썬(3.9)으로도 돌아야 다른 사람 PC에서 쓸 수 있다
        ver = subprocess.run(['/usr/bin/python3', '--version'], capture_output=True, text=True).stdout.strip()
        r7 = run(['/usr/bin/python3', inst, '--out', os.path.join(WORK, 'o7')], H)
        step('E17', f'Mac 기본 파이썬({ver})으로 설치한 명령 실행', r7.returncode == 0 and os.path.exists(os.path.join(WORK, 'o7', 'fixplan.html')), last(r7))
    else:
        step('E17', 'Mac 기본 파이썬으로 실행', True, '건너뜀: /usr/bin/python3 없음')
    fails = [x for x in results if not x[2]]
    lines = ['# 사용 시험(E2E) 결과', '', f'통과 {len(results) - len(fails)} / {len(results)}', '', '| # | 단계 | 결과 | 비고 |', '|---|---|---|---|']
    lines += [f"| {a} | {b} | {'통과' if c else '**실패**'} | {d} |" for a, b, c, d in results]
    open(os.path.join(HERE, 'e2e-report.md'), 'w', encoding='utf8').write('\n'.join(lines) + '\n')
    print(f'\n통과 {len(results) - len(fails)} / {len(results)}')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
