#!/usr/bin/env python3
"""앱 시험: 가짜 홈으로 앱 창을 띄워 사람이 누르는 순서대로 눌러 본다(main.js의 selftest).
  python3 tests/app_e2e.py              → 개발 중인 앱(app/)으로
  python3 tests/app_e2e.py --packaged   → 묶은 앱(app/release.noindex/mac-arm64/Agent Doctor.app)으로
결과는 tests/app-e2e-report.md, 하나라도 실패하면 종료 코드 1"""
import json, os, shutil, subprocess, sys, time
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
env = dict(os.environ, CA_DATA_DIR=data, CA_ENGINE_HOME=H, CA_SAVE_DIR=os.path.join(WORK, 'saved'), CA_DOWNLOADS_DIR=os.path.join(WORK, 'downloads'))  # 저장 창 대신 이 폴더에, 다운로드 폴더 대신 이 폴더에(시험용 — 사람의 다운로드 폴더에 쓰지 않게)
# "지금 업데이트" 시험: 새 판 설치 파일(가짜 앱, 표시 "new")과 바꿀 대상(가짜 깔린 앱, 표시 "old") — 실제 응용 프로그램 폴더·이 앱은 건드리지 않는다
upd = os.path.join(WORK, 'upd')
for d, mark in ((os.path.join(upd, 'src'), 'new'), (os.path.join(upd, 'apps'), 'old')):
    os.makedirs(os.path.join(d, 'Agent Doctor.app', 'Contents'))
    open(os.path.join(d, 'Agent Doctor.app', 'Contents', 'marker'), 'w').write(mark)
subprocess.run(['hdiutil', 'create', '-quiet', '-fs', 'HFS+', '-volname', 'Agent Doctor', '-srcfolder', os.path.join(upd, 'src'), '-format', 'UDZO', os.path.join(upd, 'new.dmg')], check=True)
# 진단서의 실측·내용 분석 시험: 진짜 claude 대신 부른 횟수·프로세스 번호를 남기는 가짜(사용량이 들지 않음). 표시 파일이 있으면 오래 걸리는 척(멈추기 시험)
fake = os.path.join(WORK, 'fakeclaude')
open(fake, 'w').write(f"""#!{sys.executable}
import json, os, re, sys, time
open(os.environ['FAKE_CLAUDE_LOG'], 'a').write('%d %s\\n' % (os.getpid(), ' '.join(sys.argv[1:4])))
if os.path.exists(os.environ['FAKE_CLAUDE_SLOW']):
    time.sleep(60)
if os.path.exists(os.environ['FAKE_CLAUDE_FAIL']):
    sys.stderr.write('로그인이 필요합니다(가짜)\\n')
    sys.exit(1)
if 'stream-json' in sys.argv:
    print(json.dumps(dict(type='assistant', message=dict(usage=dict(input_tokens=5000)))))
else:
    prompt = sys.stdin.read()
    if '\\n말:\\n' in prompt:   # 다시 말한 것 묶기: 앞의 두 마디를 한 묶음으로
        ids = [json.loads(l)['id'] for l in prompt.split('\\n말:\\n', 1)[1].splitlines()][:2]
        print(json.dumps(dict(result=json.dumps(dict(groups=[dict(key='', title='가짜 묶음', rule='가짜 규칙 한 줄을 지킨다', scope='account', ids=ids, like=next((json.loads(l)['id'] for l in prompt.split('\\n말:\\n', 1)[0].splitlines() if '견줄 규칙' in l), ''))]), ensure_ascii=False))))
        sys.exit(0)
    if '\\n규칙:\\n' in prompt:   # 규칙 뜻 분석: 앞의 두 줄을 부딪힌다고 답함
        ids = [json.loads(l)['id'] for l in prompt.split('\\n규칙:\\n', 1)[1].splitlines()][:2]
        print(json.dumps(dict(result=json.dumps(dict(same=[], clash=[dict(ids=ids, why='가짜 까닭')]), ensure_ascii=False))))
        sys.exit(0)
    sg = []
    for m in re.finditer(r'=== 파일: (.+?) \\(종류[^\\n]*\\n(.*?)(?=\\n=== 파일: |\\Z)', prompt, re.S):   # 실제 파일의 한 줄을 인용한 제안 하나
        line = next((l.strip().lstrip('-*# ').strip() for l in m.group(2).splitlines() if len(l.strip().lstrip('-*# ').strip()) >= 12 and '<!--' not in l and '-->' not in l), None)
        if line:
            sg.append(dict(type='merge', title='가짜 제안', why='w', change='c', effect='e', lose='l', undo='u', quotes=[dict(file=m.group(1), text=line)]))
            break
    print(json.dumps(dict(result=json.dumps(dict(suggestions=sg), ensure_ascii=False))))
""")
os.chmod(fake, 0o755)
env.update(AD_CLAUDE=fake, FAKE_CLAUDE_LOG=os.path.join(WORK, 'claude-calls.log'), FAKE_CLAUDE_SLOW=os.path.join(WORK, 'claude-slow'), FAKE_CLAUDE_FAIL=os.path.join(WORK, 'claude-fail'),
           CA_CONSENT_MS='4000', CA_AGENTS_DIR=os.path.join(WORK, 'agents'))   # 동의가 사라지는 시간(시험용으로 짧게)
# 로그인 셸 흉내: claude 위치를 묻는 명령에 가짜 claude 위치를 답한다(Finder로 연 앱이 로그인 셸에 묻는 길)
lsh = os.path.join(WORK, 'loginshell')
open(lsh, 'w').write('#!/bin/sh\necho "loginshell $*" >> "%s"\nprintf "셸 설정이 줄바꿈 없이 찍은 잡음"\nprintf "\\n__AD__CLAUDE=%s\\n__AD__CONFIG=\\n__AD__PATH=/usr/bin:/bin\\n"\n' % (os.path.join(WORK, 'loginshell.log'), fake))
os.chmod(lsh, 0o755)
env.update(CA_TEST_LOGIN_SHELL=lsh)
# 느린 셸 흉내: 설정이 20초 걸리고, 출력을 쥔 배경 프로그램(40초)을 남긴다 — 8초 제한이 듣는지
slow = os.path.join(WORK, 'slowshell')
slow_flag = os.path.join(WORK, 'shell-slow')   # 이 파일이 있으면 느리게
open(slow, 'w').write('#!/bin/sh\necho "slowshell $*" >> "%s"\nif [ -f "%s" ]; then\n  perl -e \'setpgrp(0,0); sleep 40\' &\n  sleep 20\nfi\nprintf "\\n__AD__CLAUDE=%s\\n"\n' % (os.path.join(WORK, 'loginshell.log'), slow_flag, fake))  # 배경 프로그램은 묶음 밖으로 빠져나가 출력을 쥔다(실제 셸 설정처럼)  # 배경 프로그램은 묶음 밖으로 빠져나가 출력을 쥔다(실제 셸 설정처럼)
os.chmod(slow, 0o755)
mid = os.path.join(WORK, 'midshell')   # 4초 걸리는 셸(그동안 멈추기·업데이트가 듣는지)
open(mid, 'w').write('#!/bin/sh\nsleep 4\nprintf "\\n__AD__CLAUDE=%s\\n"\n' % fake)
os.chmod(mid, 0o755)
env.update(CA_TEST_SLOW_SHELL=slow, CA_TEST_MID_SHELL=mid, CA_TEST_SLOW_FLAG=slow_flag)
# 시험이 이 PC의 진짜 claude(/opt/homebrew 등)를 찾지 않게: PATH를 좁히고 엔진의 흔한 자리 찾기를 비운다
env.update(PATH='/usr/bin:/bin:/usr/sbin:/sbin', AD_CLAUDE_PLACES='')
# 실측 대상이 있는 가짜 홈(사용자 범위로 켠 플러그인 + 세션 시작 목록 기록) — 실측 실패 안내 시험(D40)
import datetime as _dt
mh = os.path.join(WORK, 'mhome')
mc = os.path.join(mh, '.claude')
mb = os.path.join(mc, 'plugins', 'cache', 'mkt', 'px', '1.0')
os.makedirs(mb)
open(os.path.join(mb, '.keep'), 'w').close()
open(os.path.join(mc, 'plugins', 'installed_plugins.json'), 'w').write(json.dumps({'version': 2, 'plugins': {'px@mkt': [{'scope': 'user', 'installPath': mb}]}}))
open(os.path.join(mc, 'settings.json'), 'w').write(json.dumps({'enabledPlugins': {'px@mkt': True}}))
os.makedirs(os.path.join(mc, 'projects', '-w'))
mrows = []
for i in range(2):
    ts = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=1, hours=i)).strftime('%Y-%m-%dT%H:%M:%SZ')
    k = dict(sessionId='m%d' % i, cwd='/w')
    mrows += [dict(type='user', timestamp=ts, uuid='m%du' % i, message=dict(role='user', content='안녕 %d' % i), **k),
              dict(type='attachment', timestamp=ts, uuid='m%da' % i, attachment=dict(type='skill_listing', content='- px:alpha: 아주 긴 설명 ' * 20 + '\n- px:beta: 설명'), **k),
              dict(type='assistant', timestamp=ts, uuid='m%db' % i, message=dict(role='assistant', content=[dict(type='text', text='네')], usage=dict(input_tokens=3, cache_creation_input_tokens=5000, cache_read_input_tokens=0)), **k)]
open(os.path.join(mc, 'projects', '-w', 'x.jsonl'), 'w').write('\n'.join(json.dumps(x, ensure_ascii=False) for x in mrows))
env.update(CA_TEST_MEASURE_HOME=mh)
# 앱이 시작될 때 지난번 반쯤 만든 진단서 폴더(meta.json 없음)를 지우는지
os.makedirs(os.path.join(data, 'diagnoses', '2000-01-01-00-00-00-000-partial'))
open(os.path.join(data, 'diagnoses', '2000-01-01-00-00-00-000-partial', 'result.json'), 'w').write('{}')
# 앱을 끌 때 돌던 진단(claude -p)까지 끄는지: 시험 끝에 느린 내용 분석을 걸어 두고 앱을 끈다
quit_pid = os.path.join(WORK, 'quit-pid')
env.update(CA_QUIT_TEST=quit_pid)
env.update(CA_TEST_DMG=os.path.join(upd, 'new.dmg'), CA_UPDATE_TARGET=os.path.join(upd, 'apps', 'Agent Doctor.app'), CA_NO_RELAUNCH='1')
if packaged:
    exe = os.path.join(ROOT, 'app', 'release.noindex', 'mac-arm64', 'Agent Doctor.app', 'Contents', 'MacOS', 'Agent Doctor')
    cmd = [exe, f'--selftest={res}']
else:
    # node로 도는 .bin/electron 실행기 대신 Electron 본체를 바로 띄운다(PATH를 좁혀도 뜨게)
    cmd = [os.path.join(ROOT, 'app', 'node_modules', 'electron', 'dist', 'Electron.app', 'Contents', 'MacOS', 'Electron'), os.path.join(ROOT, 'app'), f'--selftest={res}']
keep_clip = subprocess.run(['pbpaste'], capture_output=True).stdout  # 사람의 클립보드(글자)를 지키고, 시험이 되돌리는지 표시 글자로 본다
MARK = '앱시험-클립보드-표시'.encode()
subprocess.run(['pbcopy'], input=MARK)
r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=900)
after_clip = subprocess.run(['pbpaste'], capture_output=True).stdout
for line in subprocess.run(['hdiutil', 'info'], capture_output=True, text=True).stdout.splitlines():  # 시험이 못 뗀 설치 파일이 남지 않게
    m = line.split('\t')[-1].strip()
    if m.startswith(os.path.realpath(WORK)) or m.startswith(WORK):
        subprocess.run(['hdiutil', 'detach', '-force', '-quiet', m])
person_copied = after_clip != MARK   # 앱은 끝날 때 시험 표시로 되돌린다 — 표시가 아니면 시험 중에 사람이 복사한 것일 수 있어 덮어쓰지 않는다(그대로 두고 A35로 알림)
if not person_copied:
    subprocess.run(['pbcopy'], input=keep_clip)
else:
    print('알림: 시험 중에 클립보드가 바뀌어(사람이 복사한 것으로 보임) 시험 전 내용으로 되돌리지 않고 그대로 두었습니다.')
def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False
qp = int(open(quit_pid).read().strip() or 0) if os.path.exists(quit_pid) else 0
t0 = time.time()
while qp and alive(qp) and time.time() - t0 < 10:
    time.sleep(0.2)
ddir = os.path.join(data, 'diagnoses')
partial = [d for d in (os.listdir(ddir) if os.path.isdir(ddir) else []) if not os.path.exists(os.path.join(ddir, d, 'meta.json'))]
if os.path.exists(os.path.join(WORK, 'claude-slow')):
    os.unlink(os.path.join(WORK, 'claude-slow'))
steps = json.load(open(res)) if os.path.exists(res) else [{'id': 'A00', 'desc': '앱이 시험 결과를 남김', 'ok': False, 'note': (r.stderr or r.stdout)[-300:]}]
# 강제 종료(kill -9): 앱이 정리할 틈 없이 사라져도 엔진이 연결이 끊긴 것을 보고 claude까지 끄는지
kt = os.path.join(WORK, 'kill-pids')
open(os.path.join(WORK, 'claude-slow'), 'w').write('1')
kcmd = [c for c in cmd if not c.startswith('--selftest=')] + [f'--killtest={kt}']
kp = subprocess.Popen(kcmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
t0 = time.time()
while not (os.path.exists(kt) and open(kt).read().strip()) and time.time() - t0 < 90:
    time.sleep(0.3)
kc, ka = (int(x) for x in (open(kt).read().split() if os.path.exists(kt) else ['0', '0']))
stop_txt = open(kt + '.stop', encoding='utf8').read() if os.path.exists(kt + '.stop') else ''
steps.append({'id': 'E13', 'desc': '분석 도중에 앱을 평소처럼 꺼도(강제 종료가 아니어도) 다시 열면 홈이 끝나지 않은 분석을 알림', 'ok': '내용 분석' in stop_txt and '끝나지 않았습니다' in stop_txt, 'note': stop_txt[:120]})
# 자동 확인: 다른 앱 창이 떠 있어도 창 없이 세고, 지켜지다 다시 어긴 규칙을 알린 뒤 스스로 닫힌다
def keep_check():
    import datetime
    d2, nf = os.path.join(WORK, 'keepdata'), os.path.join(WORK, 'notify.json')
    os.makedirs(d2, exist_ok=True)
    md, pj = os.path.join(H, '.claude', 'CLAUDE.md'), os.path.join(H, '.claude', 'projects', '-keep-check')
    was = open(md, encoding='utf8').read() if os.path.exists(md) else None
    os.makedirs(pj, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc)
    row = lambda i, t, c: json.dumps(dict(type=t, uuid='kc%d%s' % (i, t), cwd=H, timestamp=(now - datetime.timedelta(hours=2, seconds=60 - i)).strftime('%Y-%m-%dT%H:%M:%SZ'), message=dict(role=t, content=c)), ensure_ascii=False)
    open(os.path.join(pj, 'a.jsonl'), 'w', encoding='utf8').write('\n'.join(x for i in range(12) for x in (row(i, 'assistant', [dict(type='tool_use', id='kc%d' % i, name='Bash', input=dict(command='npm test | tail -3 && git commit -m a'))]), row(i, 'user', [dict(type='tool_result', tool_use_id='kc%d' % i, content='ok')]))) + '\n')
    open(md, 'w', encoding='utf8').write((was or '') + '\n- 확인 명령 출력을 파이프로 자른 채 `&& git commit`을 잇지 않는다.\n')
    e2 = {k: v for k, v in env.items() if k != 'CA_UNTIL'}
    e2.update(CA_DATA_DIR=d2, CA_NOTIFY_FILE=nf)
    st = os.path.join(d2, 'keep.json')
    subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'keep.py'), '--config', os.path.join(H, '.claude'), '--store', st, '--guard', os.path.join(d2, 'guard')], env=dict(e2, HOME=H), capture_output=True, text=True)
    s = json.load(open(st, encoding='utf8')) if os.path.exists(st) else dict(rules=[])
    for r_ in s['rules']:
        r_['told'] = 'good'
    json.dump(s, open(st, 'w', encoding='utf8'), ensure_ascii=False)
    if was is None:
        os.unlink(md)
    else:
        open(md, 'w', encoding='utf8').write(was)
    t = time.time()
    try:
        rc = subprocess.run([c for c in cmd if not c.startswith('--selftest=')] + ['--keep-check'], env=e2, capture_output=True, timeout=60).returncode
    except subprocess.TimeoutExpired:
        rc = '닫히지 않음'
    got = json.load(open(nf)) if os.path.exists(nf) else None
    shutil.rmtree(pj)
    steps.append({'id': 'E24', 'desc': '자동 확인: 앱이 떠 있어도 창 없이 세고, 지켜지다 다시 어긴 규칙을 알린 뒤 스스로 닫힘', 'ok': rc == 0 and bool(got) and any(x.startswith('cut') for x in got) and bool(ka) and alive(ka), 'note': f'{rc} {got} {len(s["rules"])} {time.time() - t:.1f}초'})
keep_check()
# 앱은 하나만: 첫 앱이 떠 있는 동안 같은 데이터 폴더로 둘째를 열면 곧바로 닫히고 시험을 돌리지 않는다
res2 = os.path.join(WORK, 'second.json')
t2 = time.time()
first_alive_before = bool(ka) and alive(ka)
sp2 = subprocess.Popen([c for c in cmd if not c.startswith('--selftest=')] + [f'--selftest={res2}'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    sp2.wait(20)
    second_ok = not os.path.exists(res2) and first_alive_before and alive(ka)   # 첫 앱이 떠 있는 동안 둘째만 닫힘
except subprocess.TimeoutExpired:   # 둘째가 닫히지 않음 = 실패(끄고 넘어간다)
    sp2.kill()
    sp2.wait()
    second_ok = False
if ka:
    os.kill(ka, 9)
try:
    kp.wait(20)
except subprocess.TimeoutExpired:
    kp.kill()
t0 = time.time()
while kc and alive(kc) and time.time() - t0 < 15:
    time.sleep(0.3)
os.unlink(os.path.join(WORK, 'claude-slow'))
steps.append({'id': 'D28', 'desc': '진단(claude -p) 중에 앱이 강제로 죽어도(kill -9, 충돌) 엔진이 연결이 끊긴 것을 보고 claude까지 끔', 'ok': bool(kc) and not alive(kc), 'note': f'claude {kc} 살아 있음 {alive(kc) if kc else "-"} · 앱 {ka}'})
# 셸을 기다리는 중에 앱을 끄면 셸도 꺼짐
sqf = os.path.join(WORK, 'shellquit-pid')
open(slow_flag, 'w').write('1')
sqp = subprocess.Popen([c for c in cmd if not c.startswith('--selftest=')] + [f'--shellquit={sqf}'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    sqp.wait(30)
except subprocess.TimeoutExpired:
    sqp.kill()
sq_pid = int(open(sqf).read().strip() or 0) if os.path.exists(sqf) else 0
t0 = time.time()
while sq_pid and alive(sq_pid) and time.time() - t0 < 5:
    time.sleep(0.2)
if os.path.exists(slow_flag):
    os.unlink(slow_flag)
steps.append({'id': 'D39', 'desc': '로그인 셸을 기다리는 중에 앱을 끄면 그 셸도 꺼짐(남아 돌지 않음)', 'ok': bool(sq_pid) and not alive(sq_pid), 'note': f'셸 {sq_pid} 살아 있음 {alive(sq_pid) if sq_pid else "-"}'})
steps.append({'id': 'D36', 'desc': '앱은 하나만 뜸: 첫 앱이 떠 있는 동안 둘째를 열면 곧바로 닫힘(두 앱이 같은 진단서 폴더를 지우거나 claude를 함께 돌리지 않게)', 'ok': second_ok, 'note': f'{time.time() - t2:.1f}초 · 결과 파일 {os.path.exists(res2)}'})
steps.append({'id': 'D26', 'desc': '진단(claude -p) 중에 앱을 끄면 그 claude까지 꺼지고, 반쯤 만든 진단서 폴더가 남지 않음', 'ok': bool(qp) and not alive(qp) and not partial, 'note': f'pid {qp} 살아 있음 {alive(qp) if qp else "-"} 남은 반쪽 {partial}'})
if packaged:
    eng = os.path.join(ROOT, 'app', 'release.noindex', 'mac-arm64', 'Agent Doctor.app', 'Contents', 'Resources', 'engine')
    steps.append({'id': 'D27', 'desc': '묶은 앱으로 검사·진단해도 앱 묶음 안(engine)에 캐시 파일(__pycache__)을 쓰지 않음(서명이 깨지지 않게)', 'ok': not os.path.exists(os.path.join(eng, '__pycache__')), 'note': str(os.listdir(eng))})
steps.append({'id': 'A35', 'desc': '앱 시험이 끝나면 클립보드가 시험 전 그대로(사람이 복사해 둔 것을 덮어쓰지 않음)', 'ok': after_clip == MARK, 'note': after_clip.decode('utf8', 'replace')[:60]})
for s in steps:
    print(f"{'통과' if s['ok'] else '실패'}  {s['id']}  {s['desc']}  {s['note'][:120]}")
fails = [s for s in steps if not s['ok']]
lines = ['# 앱 시험 결과' + (' (묶은 앱)' if packaged else ' (개발 중인 앱)'), '', f'통과 {len(steps) - len(fails)} / {len(steps)}', '', '| # | 단계 | 결과 | 비고 |', '|---|---|---|---|']
lines += [f"| {s['id']} | {s['desc']} | {'통과' if s['ok'] else '**실패**'} | {s['note'][:120]} |" for s in steps]
open(os.path.join(HERE, 'app-e2e-report' + ('-packaged' if packaged else '') + '.md'), 'w', encoding='utf8').write('\n'.join(lines) + '\n')
print(f'\n통과 {len(steps) - len(fails)} / {len(steps)}')
sys.exit(1 if fails or not steps else 0)
