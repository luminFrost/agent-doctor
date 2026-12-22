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
# "지금 업데이트" 시험: 새 판 설치 파일(가짜 앱, 표시 "new")과 바꿀 대상(가짜 깔린 앱, 표시 "old") — 실제 응용 프로그램 폴더·이 앱은 건드리지 않는다
upd = os.path.join(WORK, 'upd')
for d, mark in ((os.path.join(upd, 'src'), 'new'), (os.path.join(upd, 'apps'), 'old')):
    os.makedirs(os.path.join(d, 'Agent Doctor.app', 'Contents'))
    open(os.path.join(d, 'Agent Doctor.app', 'Contents', 'marker'), 'w').write(mark)
subprocess.run(['hdiutil', 'create', '-quiet', '-fs', 'HFS+', '-volname', 'Agent Doctor', '-srcfolder', os.path.join(upd, 'src'), '-format', 'UDZO', os.path.join(upd, 'new.dmg')], check=True)
# 진단서의 실측·내용 분석 시험: 진짜 claude 대신 부른 횟수·프로세스 번호를 남기는 가짜(사용량이 들지 않음). 표시 파일이 있으면 오래 걸리는 척(멈추기 시험)
fake = os.path.join(WORK, 'fakeclaude')
open(fake, 'w').write(f"""#!{sys.executable}
import json, os, sys, time
open(os.environ['FAKE_CLAUDE_LOG'], 'a').write('%d %s\\n' % (os.getpid(), ' '.join(sys.argv[1:4])))
if os.path.exists(os.environ['FAKE_CLAUDE_SLOW']):
    time.sleep(60)
if 'stream-json' in sys.argv:
    print(json.dumps(dict(type='assistant', message=dict(usage=dict(input_tokens=5000)))))
else:
    sys.stdin.read()
    print(json.dumps(dict(result=json.dumps(dict(suggestions=[])))))
""")
os.chmod(fake, 0o755)
env.update(AD_CLAUDE=fake, FAKE_CLAUDE_LOG=os.path.join(WORK, 'claude-calls.log'), FAKE_CLAUDE_SLOW=os.path.join(WORK, 'claude-slow'))
env.update(CA_TEST_DMG=os.path.join(upd, 'new.dmg'), CA_UPDATE_TARGET=os.path.join(upd, 'apps', 'Agent Doctor.app'), CA_NO_RELAUNCH='1')
if packaged:
    exe = os.path.join(ROOT, 'app', 'release.noindex', 'mac-arm64', 'Agent Doctor.app', 'Contents', 'MacOS', 'Agent Doctor')
    cmd = [exe, f'--selftest={res}']
else:
    cmd = [os.path.join(ROOT, 'app', 'node_modules', '.bin', 'electron'), os.path.join(ROOT, 'app'), f'--selftest={res}']
keep_clip = subprocess.run(['pbpaste'], capture_output=True).stdout  # 사람의 클립보드(글자)를 지키고, 시험이 되돌리는지 표시 글자로 본다
MARK = '앱시험-클립보드-표시'.encode()
subprocess.run(['pbcopy'], input=MARK)
r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=900)
after_clip = subprocess.run(['pbpaste'], capture_output=True).stdout
for line in subprocess.run(['hdiutil', 'info'], capture_output=True, text=True).stdout.splitlines():  # 시험이 못 뗀 설치 파일이 남지 않게
    m = line.split('\t')[-1].strip()
    if m.startswith(os.path.realpath(WORK)) or m.startswith(WORK):
        subprocess.run(['hdiutil', 'detach', '-force', '-quiet', m])
subprocess.run(['pbcopy'], input=keep_clip)
steps = json.load(open(res)) if os.path.exists(res) else [{'id': 'A00', 'desc': '앱이 시험 결과를 남김', 'ok': False, 'note': (r.stderr or r.stdout)[-300:]}]
steps.append({'id': 'A35', 'desc': '앱 시험이 끝나면 클립보드가 시험 전 그대로(사람이 복사해 둔 것을 덮어쓰지 않음)', 'ok': after_clip == MARK, 'note': after_clip.decode('utf8', 'replace')[:60]})
for s in steps:
    print(f"{'통과' if s['ok'] else '실패'}  {s['id']}  {s['desc']}  {s['note'][:120]}")
fails = [s for s in steps if not s['ok']]
lines = ['# 앱 시험 결과' + (' (묶은 앱)' if packaged else ' (개발 중인 앱)'), '', f'통과 {len(steps) - len(fails)} / {len(steps)}', '', '| # | 단계 | 결과 | 비고 |', '|---|---|---|---|']
lines += [f"| {s['id']} | {s['desc']} | {'통과' if s['ok'] else '**실패**'} | {s['note'][:120]} |" for s in steps]
open(os.path.join(HERE, 'app-e2e-report' + ('-packaged' if packaged else '') + '.md'), 'w', encoding='utf8').write('\n'.join(lines) + '\n')
print(f'\n통과 {len(steps) - len(fails)} / {len(steps)}')
sys.exit(1 if fails or not steps else 0)
