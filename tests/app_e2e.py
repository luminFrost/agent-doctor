#!/usr/bin/env python3
"""앱 시험: 가짜 홈으로 앱 창을 띄워 사람이 누르는 순서대로 눌러 본다(main.js의 selftest).
  python3 tests/app_e2e.py              → 개발 중인 앱(app/)으로
  python3 tests/app_e2e.py --packaged   → 묶은 앱(app/release.noindex/mac-arm64/Agent Doctor.app)으로
결과는 tests/app-e2e-report.md, 하나라도 실패하면 종료 코드 1"""
import json, os, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import build_fixture

WORK = os.path.join(HERE, '_app.noindex')  # .noindex: 시험용 가짜 홈 안의 캐시가 Spotlight에 앱처럼 잡히지 않게
packaged = '--packaged' in sys.argv
shutil.rmtree(WORK, ignore_errors=True)
os.makedirs(WORK)
H = build_fixture.build(WORK)
data = os.path.join(WORK, 'appdata')
res = os.path.join(WORK, 'selftest.json')
env = dict(os.environ, CA_DATA_DIR=data, CA_ENGINE_HOME=H, CA_SAVE_DIR=os.path.join(WORK, 'saved'))  # 저장 창 대신 이 폴더에(시험용)
if packaged:
    exe = os.path.join(ROOT, 'app', 'release.noindex', 'mac-arm64', 'Agent Doctor.app', 'Contents', 'MacOS', 'Agent Doctor')
    cmd = [exe, f'--selftest={res}']
else:
    cmd = [os.path.join(ROOT, 'app', 'node_modules', '.bin', 'electron'), os.path.join(ROOT, 'app'), f'--selftest={res}']
r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=900)
steps = json.load(open(res)) if os.path.exists(res) else [{'id': 'A00', 'desc': '앱이 시험 결과를 남김', 'ok': False, 'note': (r.stderr or r.stdout)[-300:]}]
for s in steps:
    print(f"{'통과' if s['ok'] else '실패'}  {s['id']}  {s['desc']}  {s['note'][:120]}")
fails = [s for s in steps if not s['ok']]
lines = ['# 앱 시험 결과' + (' (묶은 앱)' if packaged else ' (개발 중인 앱)'), '', f'통과 {len(steps) - len(fails)} / {len(steps)}', '', '| # | 단계 | 결과 | 비고 |', '|---|---|---|---|']
lines += [f"| {s['id']} | {s['desc']} | {'통과' if s['ok'] else '**실패**'} | {s['note'][:120]} |" for s in steps]
open(os.path.join(HERE, 'app-e2e-report' + ('-packaged' if packaged else '') + '.md'), 'w', encoding='utf8').write('\n'.join(lines) + '\n')
print(f'\n통과 {len(steps) - len(fails)} / {len(steps)}')
sys.exit(1 if fails or not steps else 0)
