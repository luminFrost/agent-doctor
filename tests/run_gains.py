#!/usr/bin/env python3
"""잃은 시간(gains.py) 정답 시험: 손으로 셈한 초와 견준다. 막힘·훅·답 다시 쓰기, 겹침, 자리 비움, 복사본, 바꾼 날 앞뒤.
  python3 tests/run_gains.py   → 하나라도 틀리면 종료 코드 1"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
os.environ['TZ'] = 'UTC'
time.tzset()
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import gains as G

res = []


def ok(i, desc, cond, note=''):
    res.append(bool(cond))
    print('%s %s %s%s' % ('✓' if cond else '✗', i, desc, '' if cond else ' | %s' % (note,)))


class Log:
    """한 세션 기록. at(초)은 그날 10시부터"""
    def __init__(self, path, day, hour=10, **base):
        self.path, self.base, self.rows, self.n = path, base, [], 0
        self.t0 = datetime(2026, 12, 1, hour, tzinfo=timezone.utc) + timedelta(days=day - 1)

    def add(self, at, **e):
        self.n += 1
        d = dict(self.base, uuid='%s-%d' % (os.path.basename(self.path), self.n), timestamp=(self.t0 + timedelta(seconds=at)).isoformat().replace('+00:00', 'Z'), cwd='/w/secret-app')
        d.update(e)
        self.rows.append(d)

    def human(self, at, text='해 줘'):
        self.add(at, type='user', origin=dict(kind='human'), message=dict(role='user', content=text))

    def call(self, at, tid, name='Bash', **inp):
        self.add(at, type='assistant', message=dict(role='assistant', usage=dict(input_tokens=1000), content=[dict(type='tool_use', id=tid, name=name, input=inp)]))

    def say(self, at, tokens=1000):
        self.add(at, type='assistant', message=dict(role='assistant', usage=dict(input_tokens=tokens), content=[dict(type='text', text='답')]))

    def result(self, at, tid, block=None, tool='Bash'):
        self.add(at, type='user', message=dict(role='user', content=[dict(type='tool_result', tool_use_id=tid, is_error=bool(block), content='PreToolUse:%s hook error: [%s] /Users/' % (tool, block) + 'kim/secret.md 자세한 글' if block else '됨')]))

    def hook(self, at, cmd, ms, ev='PreToolUse'):
        self.add(at, type='attachment', attachment=dict(type='hook_success', hookEvent=ev, command=cmd, durationMs=ms))

    def listing(self, at, *names):
        self.add(at, type='attachment', attachment=dict(type='skill_listing', content='\n'.join('- %s:x: 설명' % n for n in names)))

    def tick(self, a, b, step=100):
        for x in range(a, b + 1, step):
            self.say(x)

    def write(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        open(self.path, 'w', encoding='utf8').write('깨진 줄\n[1]\n' + ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in self.rows))


def main():
    root = os.path.realpath(tempfile.mkdtemp(prefix='ad-gains-'))
    n = [0]

    def run_one(fill, day=5, owner=lambda ev, c: c, **base):
        """기록 하나만 든 폴더에서 재기 → (days, 그날)"""
        n[0] += 1
        pd = os.path.join(root, 'one%d' % n[0])
        L = Log(os.path.join(pd, '-p', 's%d.jsonl' % n[0]), day, **base)
        fill(L)
        L.write()
        days, info = G.collect(pd, L.t0.timestamp() - 86400, L.t0.timestamp() + 5 * 86400, owner)
        return days, days.get(L.t0.strftime('%Y-%m-%d')) or dict(act=0, lost=0, causes={}), info
    B = lambda x, t='막음': x['causes'].get('block|' + t) or {}

    def f(L):
        L.human(0); L.call(10, 'a', 'Write', file_path='/w/a.md'); L.result(12, 'a', '막음', 'Write'); L.call(20, 'b', 'Read', file_path='/w/b.md'); L.result(22, 'b'); L.call(42, 'c', 'Write', file_path='/w/a.md'); L.result(43, 'c'); L.say(100)
    _, x, info = run_one(f)
    ok('G01', '막힘은 같은 일을 다시 부를 때까지 센다(사이에 다른 일을 해도): 30초, 일한 시간 100초', B(x) == dict(s=30.0, x=30.0, n=1, w=1) and x['act'] == 100 and x['lost'] == 30, x)

    def f(L):
        L.human(0); L.call(10, 'a', command='x'); L.result(12, 'a', '막음'); L.call(19, 'b', command='y'); L.result(20, 'b'); L.say(90)
    ok('G02', '같은 일을 다시 부르지 않으면 바로 다음 호출까지: 7초', B(run_one(f)[1]).get('s') == 7, '')

    def f(L):
        L.human(0); L.call(10, 'a', command='x'); L.result(12, 'a', '막음'); L.human(60, '그만'); L.call(70, 'b', command='x'); L.result(71, 'b')
    x = run_one(f)[1]
    ok('G03', '사람이 끼어들면 그 뒤는 세지 않고 횟수만 셈', B(x) == dict(s=0.0, x=0.0, n=1, w=0), x)

    def f(L):
        L.human(0); L.call(10, 'a', command='x'); L.result(12, 'a', '막음'); L.call(5000, 'b', command='x'); L.result(5001, 'b')
    x = run_one(f)[1]
    ok('G04', '5분 넘게 기록이 없던 때는 자리를 비운 것으로 보고 뺀다(일한 시간에서도)', B(x).get('s') == 0 and x['act'] == 13, x)

    def f(L):
        L.human(0); L.call(10, 'a', command='x'); L.result(12, 'a', '막음'); L.call(22, 'b', command='y'); L.tick(100, 1000); L.call(1010, 'c', command='x')
    ok('G05', '다시 부르기까지 10분이 넘으면 그사이 다른 일을 한 것: 바로 다음 호출까지 10초만', B(run_one(f)[1]).get('s') == 10, '')

    def f(L):
        L.human(0); L.call(10, 'a', command='x'); L.call(10, 'b', command='y'); L.result(12, 'a', '막음'); L.result(14, 'b', '막음'); L.call(22, 'c', command='x'); L.call(24, 'd', command='y'); L.say(60)
    x = run_one(f)[1]
    ok('G06', '함께 막힌 둘은 겹친 시간을 한 번만: 12초, 2번', B(x) == dict(s=12.0, x=12.0, n=2, w=2), x)

    def f(L):
        L.human(0); L.say(50); L.hook(100, '가', 14000); L.hook(100, '나', 10000); L.say(150)
    x = run_one(f)[1]
    ok('G07', '함께 돈 훅은 한 번만(14초), 하나를 없애면 줄어드는 시간은 겹치지 않은 몫(4초·0초)', x['lost'] == 14 and x['causes']['hook|가'] == dict(s=14.0, x=4.0, n=1) and x['causes']['hook|나'] == dict(s=10.0, x=0.0, n=1), x)

    def f(L):
        L.human(0); L.say(50); L.hook(80, '끝훅', 9000, 'Stop'); L.add(80, type='system', subtype='stop_hook_summary', hookInfos=[dict(command='끝훅', durationMs=9000)]); L.say(100)
    x = run_one(f)[1]
    ok('G08', '답이 끝날 때 도는 훅은 요약 줄로만 센다(두 번 적힌 것을 두 번 세지 않음)', x['causes']['hook|끝훅'] == dict(s=9.0, x=9.0, n=1), x)

    def f(L):
        L.human(0); L.say(50); L.add(52, type='attachment', attachment=dict(type='hook_blocking_error', hookEvent='Stop', blockingError=dict(command='sh /Users/' + 'kim/check.sh', blockingError='다시'))); L.say(60); L.say(70); L.human(90); L.say(95)
    x = run_one(f)[1]
    ok('G09', '답을 다시 쓴 시간은 그 답이 끝날 때까지(18초, 사람이 말한 뒤는 빼고), 이름에 경로를 남기지 않음', x['causes'].get('rewrite|check.sh') == dict(s=18.0, x=18.0, n=1), x)

    def g(L):
        L.human(0); L.call(10, 'a', command='x'); L.result(12, 'a', '막음'); L.call(19, 'b', command='x')
    ok('G10', '프로그램이 띄운 세션과 하위 에이전트 줄은 세지 않음', not run_one(g, entrypoint='sdk-py')[0] and not run_one(g, isSidechain=True)[0], '')
    pd = os.path.join(root, 'copy')
    L = Log(os.path.join(pd, '-p', 'z.jsonl'), 5); g(L); L.write()
    shutil.copy(L.path, os.path.join(pd, '-p', 'a.jsonl'))
    days, _ = G.collect(pd, 0, 4e9, lambda *a: '?')
    _, d31, _ = run_one(lambda L: (L.human(0), L.call(10, 'a', command='q'), L.result(20, 'a', '막음'), L.call(50, 'b', command='q'), L.result(60, 'b', '막음')))
    ok('G31', '막힌 뒤 아무 일도 없이 끝난 막힘은 횟수에만 들고 평균의 나눗수에는 안 듦', (B(d31)['n'], B(d31)['w'], B(d31)['s']) == (2, 1, 30), d31)
    ok('G11', '이어 연 세션의 복사본은 두 번 세지 않음', days['2026-12-05']['act'] == 19 and B(days['2026-12-05'])['n'] == 1 and len(days['2026-12-05']['first']) == 1, days)

    pd = os.path.join(root, 'mid')
    L = Log(os.path.join(pd, '-p', 'm.jsonl'), 5, hour=23)
    L.human(3500); L.call(3580, 'q', command='w'); L.result(3590, 'q', '막음'); L.call(3620, 'r', command='w'); L.say(3650); L.write()
    days, _ = G.collect(pd, 0, 4e9, lambda *a: '?')
    ok('G12', '자정을 넘는 구간은 날마다 나눔(10초 + 20초)', B(days['2026-12-05'])['s'] == 10 and B(days['2026-12-06'])['s'] == 20 and days['2026-12-06']['act'] == 50, days)

    # ---------- 명령줄: 저장, 끈 플러그인, 앞뒤 견주기
    cfg, hist, store = os.path.join(root, '.claude'), os.path.join(root, 'reports'), os.path.join(root, 'gains.json')
    plug = os.path.join(cfg, 'plugins', 'cache', 'mk', 'gate', '1.0.0')
    os.makedirs(os.path.join(plug, 'hooks'))
    CMD = 'node "${CLAUDE_PLUGIN_ROOT}/gate.js"'
    json.dump(dict(hooks=dict(PreToolUse=[dict(matcher='*', hooks=[dict(type='command', command=CMD)])])), open(os.path.join(plug, 'hooks', 'hooks.json'), 'w'))
    open(os.path.join(plug, 'gate.js'), 'w', encoding='utf8').write('// 먼저 사실을 적으세요\n')
    json.dump(dict(version=2, plugins={'gate@mk': [dict(scope='user', installPath=plug, version='1.0.0')]}), open(os.path.join(cfg, 'plugins', 'installed_plugins.json'), 'w'))

    def turn(on):
        json.dump(dict(enabledPlugins={'gate@mk': on}), open(os.path.join(cfg, 'settings.json'), 'w'))

    def plan(at, plugins):
        d = os.path.join(hist, at.replace(':', '-'))
        os.makedirs(d, exist_ok=True)
        json.dump(dict(now=at, plugins=plugins), open(os.path.join(d, 'plan.json'), 'w'))

    def work(day, blocks, hook, hours=2):
        """하루치: 막힘마다 60초, 훅 한 번 60초, 일한 시간 hours시간"""
        L = Log(os.path.join(cfg, 'projects', '-p', 'd%d.jsonl' % day), day)
        L.human(0); L.listing(1, *(['gate'] if hook else ['other'])); L.say(5, 30000 if hook else 20000)
        for i in range(blocks):
            L.call(100 + i * 200, 'a%d' % i, command='x%d' % i); L.result(110 + i * 200, 'a%d' % i, '먼저 사실을 적으세요'); L.call(170 + i * 200, 'b%d' % i, command='x%d' % i)
        L.tick(blocks * 200 + 100, hours * 3600, 100)
        if hook:
            L.hook(hours * 3600 - 10, CMD, 60000)
        L.write()

    def run(until, *a):
        p = subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'gains.py'), '--config', cfg, '--store', store, '--history', hist, '--until', until, *a], capture_output=True, text=True, env=dict(os.environ, HOME=root))
        return (json.loads(p.stdout) if p.returncode == 0 else {}), p.returncode, p.stderr
    turn(True)
    for d in (2, 3, 4):
        work(d, 5, True)
    plan('2026-12-04T20:00', ['gate'])
    v, rc, err = run('2026-12-04T21:00:00Z')
    c = {x['key']: x for x in v.get('causes', [])}
    KB, KH = 'block|먼저 사실을 적으세요', 'hook|plugin:gate'
    ok('G13', '전체: 일한 6시간, 잃은 시간 18분(막힘 15번 15분 + 훅 3분)과 원인·출처', rc == 0 and v['act'] == 21600 and v['lost'] == 1080 and (c[KB]['s'], c[KB]['n'], c[KB]['plugin']) == (900, 15, 'gate') and (c[KH]['s'], c[KH]['n'], c[KH]['off']) == (180, 3, False), (rc, err[-300:], v))
    raw = open(store, encoding='utf8').read()
    ok('G30', '기간은 기록이 있는 첫날부터 오늘까지(막힘은 뒤에 시간이 흐른 횟수도 따로)', v['days'] == 3 and c[KB]['w'] == 15 and not c[KB].get('off'), (v['days'], c[KB]))
    ok('G14', '저장 파일: 나만 읽고, 경로·폴더 이름·명령·대화 글이 없음', os.stat(store).st_mode & 0o777 == 0o600 and not any(w in raw for w in ('/Users/', 'secret', 'gate.js', '해 줘', '/w/')), raw[:400])
    ok('G15', '모르는 원인은 표시하지 못함(저장도 바뀌지 않음)', run('2026-12-04T21:00:00Z', '--mark', 'block|없음')[1] != 0 and open(store, encoding='utf8').read() == raw, '')
    v = run('2026-12-04T21:00:00Z', '--mark', KB)[0]
    ok('G30', '실제로 돌린 결과에도 계정에서 켠 플러그인의 설치 이름이 있음', [x.get('id') for x in v['causes'] if x['key'] == KH] == ['gate@mk'], [(x['key'], x.get('id')) for x in v['causes']])
    m = (v.get('changes') or [{}])[0]
    ok('G16', '바꿨다고 표시: 뒤가 모자라면 견주지 않고 남은 시간을 알림, 바꾼 날은 앞뒤에서 뺌', m.get('state') == 'wait' and m['left'] == 10800 and m['words'] == {} and m['before']['act'] == 14400 and v['causes'][0]['marked'] == '2026-12-04', m)
    turn(False)
    for d in (5, 6):
        work(d, 1, False)
    plan('2026-12-06T20:00', [])
    os.remove(os.path.join(cfg, 'projects', '-p', 'd2.jsonl'))       # Claude Code가 옛 기록을 지움
    v, rc, err = run('2026-12-06T21:00:00Z')
    ch = {x['kind']: x for x in v.get('changes', [])}
    c = {x['key']: x for x in v.get('causes', [])}
    m, o = ch.get('mark') or {}, ch.get('off') or {}
    ok('G17', '옛 기록이 지워져도 앞서 잰 날은 남음', v.get('act') == 36000, (rc, err[-300:], v.get('act')))
    ok('G18', '표시한 원인: 10시간에 25분 → 5분, "줄었음"', m.get('state') == 'ok' and (m['before']['cause'], m['after']['cause'], m['words']['cause']) == (25.0, 5.0, 'less') and (m['before']['n'], m['after']['n']) == (10, 2), m)
    ok('G19', '끈 플러그인: 끈 뒤에도 지난 훅의 주인을 알고, 바꾼 날은 목록에 마지막으로 뜬 날', o.get('name') == 'gate' and o['day'] == '2026-12-04' and c[KH]['off'] and (o['before']['cause'], o['after']['cause'], o['before']['start'], o['after']['start'], o['words']['start']) == (5.0, 0.0, None, None, None), o)
    ok('G29', '꺼 둔 플러그인이 낸 막힘은 그 이름과 함께 이미 끈 것으로(다시 끄라고 하지 않게)', (c[KB]['plugin'], c[KB]['off']) == ('gate', True), c[KB])
    ok('G20', '가까운 때 바꾼 다른 것의 수를 알림', m.get('others') == 1 and o.get('others') == 1, (m, o))
    again = run('2026-12-06T21:00:00Z')[0]
    ok('G21', '같은 자료로 다시 돌려도 같고, 같은 변화를 두 번 적지 않음', again == v, len(again.get('changes', [])))
    v = run('2026-12-06T21:00:00Z', '--keep', KB)[0]
    k1 = [x['keep'] for x in v['causes'] if x['key'] == KB]
    v = run('2026-12-06T21:00:00Z', '--unkeep', KB)[0]
    ok('G22', '그대로 두기와 되돌리기', k1 == [True] and [x['keep'] for x in v['causes'] if x['key'] == KB] == [False], k1)
    v = run('2026-12-06T21:00:00Z', '--unmark', m.get('id', ''))[0]
    ok('G23', '표시를 지우면 사라지고, 끈 플러그인 기록은 남음', [x['kind'] for x in v['changes']] == ['off'], v['changes'])
    plan('2026-12-07T20:00', ['gate']); turn(True); work(7, 0, True)
    v = run('2026-12-07T21:00:00Z')[0]
    ok('G24', '다시 켠 것도 적고 바꾼 날은 목록에 처음 뜬 날', [(x['kind'], x['day']) for x in v['changes']] == [('on', '2026-12-07'), ('off', '2026-12-04')], v['changes'])
    L = Log(os.path.join(cfg, 'projects', '-p', 'extra.jsonl'), 7, hour=15); L.human(0); L.tick(100, 1000); L.write()
    v1 = run('2026-12-07T21:00:00Z')[0]; os.remove(L.path); v2 = run('2026-12-07T21:00:00Z')[0]
    ok('G26', '하루 기록의 일부만 지워져도 앞서 잰 값을 지킴(줄여 고치지 않음)', v1['act'] == v['act'] + 1000 and v2['act'] == v1['act'], (v['act'], v1['act'], v2['act']))
    open(store, 'w').write('{"format": 1, "days": [], "info": 3')
    v, rc, _ = run('2026-12-06T21:00:00Z')
    ok('G25', '저장 파일이 깨졌으면 새로 재고, 기록이 없어도 오류 없이 0', rc == 0 and v['act'] > 0 and subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'gains.py'), '--config', os.path.join(root, 'none'), '--store', os.path.join(root, 'n.json')], capture_output=True).returncode == 0, rc)
    typed = lambda L, at, text: L.add(at, type='queue-operation', operation='enqueue', content=text)
    W = lambda x: x['causes'].get('wait|') or {}

    def f(L):
        L.human(0); L.call(10, 'a', command='build'); typed(L, 100, '이것도 해 줘'); typed(L, 200, '아니다'); L.result(700, 'a'); L.say(710)
    x = run_one(f)[1]
    ok('G27', '명령이 도는 동안 친 말: 처음 친 때부터 명령이 끝날 때까지(5분 넘어도 자리 비움이 아님), 여러 번 쳐도 한 번으로', W(x) == dict(s=600.0, x=600.0, n=1) and x['act'] == 710, x)

    def f(L):
        L.human(0); L.call(10, 'a', command='build', run_in_background=True); typed(L, 20, '말'); L.result(60, 'a'); L.call(70, 'b', command='x'); typed(L, 80, '<task-notification>끝남'); L.add(82, type='queue-operation', operation='enqueue'); L.result(120, 'b'); L.call(130, 'c', 'Read', file_path='/a'); typed(L, 140, '말'); L.result(170, 'c'); L.call(180, 'd', command='y'); typed(L, 185, '말'); L.result(190, 'd')
    ok('G28', '뒤에서 도는 명령, 앱이 넣은 알림, 명령이 아닌 도구, 10초 안에 끝난 것은 세지 않음', W(run_one(f)[1]) == {}, W(run_one(f)[1]))
    # 열 때 읽는 양: 같은 폴더에서 연 세션끼리만
    ds = lambda *xs: {'2026-12-%02d' % d: dict(act=20000, lost=0, first=sum(at.values(), []), on=[], causes={}, **(dict(at=at) if known else {})) for d, at, known in xs}
    two = lambda *xs: G.compare(dict(days=ds(*xs), changes=[]), dict(id='1', kind='off', name='gate', day='2026-12-10'), '2026-12-12')
    got = lambda v: (v['before']['start'], v['after']['start'], v['words']['start'])
    v = two((9, dict(a=[70000]), True), (11, dict(home=[50000] * 5, a=[60000] * 6), True))
    ok('G65', '열 때 읽는 양: 다른 폴더에서 연 세션과는 견주지 않고, 같은 폴더의 세션이 앞뒤 3개씩 안 되면 값을 내지 않음', v['state'] == 'ok' and got(v) == (None, None, None), v)
    v = two((9, dict(a=[70000] * 3, b=[10000] * 9), True), (11, dict(home=[50000] * 50, a=[60000] * 3), True))
    ok('G66', '같은 폴더의 세션이 앞뒤 3개씩 있으면 그 폴더의 값으로만 견줌', got(v) == (70000, 60000, 'less'), v)
    v = two((9, dict(a=[70000] * 9, b=[10000] * 3), True), (11, dict(a=[70000] * 3, b=[10000] * 9), True))
    ok('G67', '폴더가 여럿이면 앞뒤에 같은 몫으로 섞음: 어느 폴더에서 더 자주 열었는지로 달라 보이지 않게', got(v) == (40000, 40000, 'same'), v)
    ok('G68', '폴더를 모르는 옛 기록으로는 견주지 않음', got(two((9, dict(a=[70000] * 5), False), (11, dict(a=[50000] * 5), True))) == (None, None, None), '')
    at = json.load(open(store, encoding='utf8'))['days'].get('2026-12-05', {}).get('at') or {}
    ok('G69', '세션을 연 폴더는 지문으로만 남김', list(at.values()) == [[20000]] and all(re.fullmatch(r'[0-9a-f]{10}', k) for k in at), at)
    P = lambda **k: {'gate': dict(dict(ids=['gate@team'], enabled=True, user_on=True), **k)}
    st = dict(format=1, days={'2026-12-05': dict(act=1, lost=1, first=[], on=[], causes={'hook|plugin:gate': dict(s=1, x=1, n=1)})}, info={'hook|plugin:gate': dict(kind='hook', owner='plugin:gate')}, changes=[], keep=[])
    ids = [G.view(st, datetime(2026, 12, 6, tzinfo=timezone.utc), 30, p, [])['causes'][0]['id'] for p in (P(), P(user_on=False), P(ids=['gate@a', 'gate@b']), {})]
    ok('G29', '끄기 명령에 쓸 이름은 계정에서 켠 플러그인이 하나로 정해질 때만', ids == ['gate@team', None, None, None], ids)
    dy = lambda st_, act=11000, lost=600, ch=0: dict(act=act, lost=lost, first=st_, on=[], causes={})
    T = lambda days, ch=(): G.trend(dict(days=days, changes=list(ch)))
    t = T({'2026-11-02': dy([50000, 40000]), '2026-11-08': dy([60000]), '2026-11-09': dy([30000] * 3, 5000), '2026-11-16': dy([1], 20000)}, [dict(kind='off', name='big', day='2026-11-10')])
    ok('G31', '추이: 월요일부터 한 주로 묶고, 대화 3개·3시간이 안 되는 주는 값을 내지 않으며, 바꾼 것은 그 주에', t['by'] == 'week' and [(x['at'], x['start'], x['lost']) for x in t['rows']] == [('2026-11-02', 50000, 32.7), ('2026-11-09', 30000, None), ('2026-11-16', None, 18.0)] and t['word'] == 'less' and [len(x['changes']) for x in t['rows']] == [0, 1, 0], t)
    t2 = T({'2026-11-09': dy([1] * 3)}, [dict(kind='mark', name='느린', key='hook|settings/느린', day='2026-11-10', edit='fix')])
    ok('G60', '추이의 바꾼 것에 훅을 고쳤는지 뺐는지도 담음', [(c['name'], c['edit']) for c in t2['rows'][0]['changes']] == [('느린', 'fix')], t2)
    t = T({'2026-05-04': dy([5] * 3), '2026-05-30': dy([7] * 3), '2026-11-08': dy([9] * 3)})
    ok('G32', '추이: 길면 달로 묶고, 기록이 없으면 없음', t['by'] == 'month' and [(x['at'], x['start']) for x in t['rows']] == [('2026-05-01', 6), ('2026-11-01', 9)] and T({}) is None, t)

    def f(L):
        L.listing(0, 'big', 'big', 'small'); L.human(1); L.say(5); L.listing(50, 'big', 'late'); L.say(60)
    x = run_one(f)[1]
    one = len('- big:x: 설명') + 1
    ok('G33', '실린 목록의 글자: 플러그인마다 처음 실린 것만, 전체는 따로, 목록에 뜬 이름에 전체 표시가 섞이지 않음', x['list']['big'] == 2 * one and x['list']['late'] == one + 1 and x['list']['*'] == 2 * one + one + 2 and x['on'] == ['big', 'late', 'small'], x)

    # ---------- 끄기 전에 연 창
    def f(L):
        L.human(0); L.say(100); L.hook(110, '가', 10000)
        for k in (1, 2, 3):
            L.human(86400 * k); L.say(86400 * k + 100)
            L.hook(86400 * k + 110, '가', 10000)
            if k == 1:
                L.add(86400 * 2 - 50, type='attachment', attachment=dict(type='hook_success', hookName='SessionStart:compact', hookEvent='SessionStart', command='', durationMs=0))
            if k == 2:
                L.add(86400 * 2 + 120, type='attachment', attachment=dict(type='hook_success', hookName='SessionStart:resume', hookEvent='SessionStart', command='', durationMs=0))
    days = run_one(f)[0]
    o = {d: sorted((x.get('old') or {}).items()) for d, x in days.items()}
    ok('G34', '며칠 이어 쓴 창의 일은 언제 연 창인지 따로 적음(정리는 다시 연 것이 아니고, 이어 열면 새로 연 것)', o['2026-12-05'] == [] and [k for k, _ in o['2026-12-06']] == ['2026-12-05'] and [k for k, _ in o['2026-12-07']] == ['2026-12-05'] and [k for k, _ in o['2026-12-08']] == ['2026-12-07']
       and o['2026-12-06'][0][1] == dict(act=110.0, lost=10.0, causes={'hook|가': dict(s=10.0, n=1)}), o)

    def f(L):
        for k in (0, 1):
            L.base['version'] = '1.%d' % k
            L.human(86400 * k); L.say(86400 * k + 100)
    ok('G35', 'Claude Code 버전이 바뀌면 다시 연 것으로 봄', not any(x.get('old') for x in run_one(f)[0].values()), '')
    d1 = lambda act, s, old=None: dict(act=act, lost=s, first=[], on=[], causes={'hook|plugin:gate': dict(s=s, x=s, n=9)}, **(dict(old=old) if old else {}))
    st = dict(days={'2026-12-03': d1(20000, 1000), '2026-12-05': d1(20000, 1000), '2026-12-06': d1(20000, 1000, {'2026-12-04': dict(act=6000, lost=900, causes={'hook|plugin:gate': dict(s=900, n=8)}), '2026-12-05': dict(act=100, lost=1, causes={})})}, changes=[dict(id='c', kind='off', name='gate', day='2026-12-04')])
    st['days'].pop('2026-12-05')
    r = G.compare(st, st['changes'][0], '2026-12-07')
    ok('G36', '끄기 전(끈 날까지)에 연 창의 시간은 뒤쪽 셈에서 빼고 얼마나 뺐는지 알림. 끈 뒤에 연 창은 셈', (r['after']['act'], r['after']['n'], r['old'], r['state']) == (14000, 1, 6000, 'ok') and r['after']['cause'] == round(100 / 60 / (14000 / 36000), 1) and r['before']['act'] == 20000, r)

    d2 = lambda act, n, old: dict(act=act, lost=60, first=[], on=[], causes={'hook|plugin:gate': dict(s=n, x=n, n=n)}, old=old)
    w = lambda act, n: {'2026-12-01': dict(act=act, lost=60, causes={'hook|plugin:gate': dict(s=n, n=n)} if n else {})}
    st = dict(days={'2026-12-03': d1(20000, 1000), '2026-12-05': d2(5000, 7, w(5000, 7)), '2026-12-06': d2(12000, 0, w(12000, 0))}, changes=[dict(id='c', kind='off', name='gate', day='2026-12-04')])
    r = G.compare(st, st['changes'][0], '2026-12-07')
    ok('G61', '끄기 전에 연 창이라도 끈 플러그인이 돌지 않은 날의 일은 셈. 돈 날만 뺌', (r['after']['act'], r['after']['cause'], r['old'], r['ran'], r['state'], r['left']) == (12000, 0, 5000, True, 'ok', 0), r)
    st['days'].pop('2026-12-05')
    r = G.compare(st, st['changes'][0], '2026-12-07')
    ok('G62', '돈 흔적이 없으면 옛 창 탓을 하지 않음', (r['old'], r['ran']) == (0, False), r)
    r = G.compare(st, dict(id='p', kind='off', name='quiet', day='2026-12-04'), '2026-12-07')
    ok('G64', '시간을 잃게 한 적 없는 끈 플러그인도 옛 창이라는 까닭만으로 빼지 않음', (r['key'], r['old'], r['ran'], r['after']['act']) == (None, 0, False, 12000), r)
    r = G.compare(st, dict(id='m', kind='mark', name='x', key='wait|', day='2026-12-04'), '2026-12-07')
    ok('G63', '규칙을 넣은 것은 새 규칙을 읽었는지 알 수 없어 앞선 창을 빼되, 옛 것이 돈다고 하지 않음', (r['old'], r['ran']) == (12000, False), r)

    # ---------- "1분 넘게" 규칙, 훅을 넣은 앱
    c2, s2 = os.path.join(root, 'c2'), os.path.join(root, 'g2.json')
    os.makedirs(os.path.join(root, 'Applications', 'Kiwi.app'))
    KC, MY, NO = 'sh "$HOME/.kiwi/agent-hooks/a.sh"', 'python3 "$HOME/.claude/hooks/check.py"', 'sh "$HOME/.nothing/a.sh"'
    os.makedirs(c2)
    json.dump(dict(hooks=dict(PreToolUse=[dict(hooks=[dict(type='command', command=c) for c in (KC, MY, NO)])])), open(os.path.join(c2, 'settings.json'), 'w'))
    L = Log(os.path.join(c2, 'projects', '-p', 'w.jsonl'), 4)
    L.human(0); L.call(10, 'a', command='build'); L.add(100, type='queue-operation', operation='enqueue', content='이것도'); L.result(700, 'a')
    L.hook(720, KC, 5000); L.hook(740, MY, 4000); L.hook(760, NO, 3000); L.say(800); L.write()

    def run2(*a, until='2026-12-05T21:00:00Z'):
        p = subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'gains.py'), '--config', c2, '--store', s2, '--until', until, *a], capture_output=True, text=True, env=dict(os.environ, HOME=root))
        return json.loads(p.stdout) if p.returncode == 0 else dict(causes=[], changes=[], err=p.stderr[-400:])
    s = json.load(open(s2, encoding='utf8')) if os.path.exists(s2) else dict(format=1)
    OLD = 'sh "$HOME/.kiwi/agent-hooks/a.sh" --old'                         # 앱이 명령 글을 바꾸기 전에 돈 것: 저장한 주인은 "내 설정"
    s['owners'] = {G.D.digest('PreToolUse\n' + OLD): 'settings'}; json.dump(s, open(s2, 'w', encoding='utf8'))
    L.hook(780, OLD, 2000); L.write()
    v = run2()
    c = {x['key']: x for x in v['causes']}
    ok('G37', '내 설정의 훅 가운데 깔린 앱의 폴더에서 도는 것은 그 앱 이름으로 나누고(앱이 예전에 넣었던 명령도), 나머지는 훅마다 파일 이름으로', (c.get('hook|settings:Kiwi') or {}).get('s') == 7 and (c.get('hook|settings/check.py') or {}).get('s') == 4 and (c.get('hook|settings/a.sh') or {}).get('s') == 3 and 'hook|settings' not in c and c['hook|settings:Kiwi']['owner'] == 'settings:Kiwi', v)
    ok('G43', '훅의 이름: 안내 글은 그대로, 명령이면 스크립트 이름만(경로·인자는 남기지 않음), 없으면 빈 글', [G.hook_name(x) for x in ('한국어인지 확인', 'node ${X}/.aif/bin/aif.mjs check --a /Users/' + 'kim/b', 'cat /etc/x')] == ['한국어인지 확인', 'aif.mjs', ''], '')
    ok('G44', '앱 이름은 깔려 있는 것만: 앱 안의 파일, 앱 이름의 숨은 폴더. 둘 이상이면 말하지 않음', [G.app_of(x, {'Kiwi', 'Lime'}) for x in ('/Applications/Kiwi.app/Contents/h', 'sh ~/.lime/h', '/Applications/Nope.app/h', 'sh ~/.lime/h /Applications/Kiwi.app/h')] == ['Kiwi', 'Lime', None, None], '')
    ok('G38', '규칙을 넣기 전: 아직 줄일 수 있는 것', c['wait|']['ruled'] is False and v['changes'] == [], v)
    md = os.path.join(c2, 'CLAUDE.md')
    open(md, 'w', encoding='utf8').write('- 1분 넘게 걸릴 명령은 뒤에서 돌리고(run_in_background), 그동안 다른 일을 이어서 한다.\n')
    t4 = datetime(2026, 12, 4, 12, tzinfo=timezone.utc).timestamp(); os.utime(md, (t4, t4))
    v = run2(); w = run2(until='2026-12-06T21:00:00Z')
    c = {x['key']: x for x in w['causes']}
    ok('G39', '"1분 넘게" 규칙이 계정 규칙 파일에 있으면 누르지 않아도 바꾼 것으로 알고, 여러 번 재도 한 번만 적음', c['wait|']['ruled'] is True and [(x['kind'], x['key'], x['day'], x['auto']) for x in w['changes']] == [('mark', 'wait|', '2026-12-04', True)], (v['changes'], w['changes']))
    os.remove(md)
    v = run2()
    ok('G40', '규칙을 지우면 다시 줄일 수 있는 것으로', v['changes'] == [] and {x['key']: x for x in v['causes']}['wait|']['ruled'] is False, v['changes'])
    s = json.load(open(s2, encoding='utf8')); s['keep'] = ['hook|settings']; s['info'].pop('hook|settings:Kiwi'); s['info'].pop('hook|settings/check.py'); json.dump(s, open(s2, 'w', encoding='utf8'))
    v = run2(); k = {x['key']: x['keep'] for x in v['causes']}
    v = run2('--unkeep', 'hook|settings:Kiwi'); k2 = {x['key']: x['keep'] for x in run2()['causes']}
    ok('G41', '예전에 "내 설정의 훅"을 그대로 두기로 했으면 이름으로 나뉜 뒤에도 그대로(되돌린 것은 다시 두지 않음)', k['hook|settings:Kiwi'] and k['hook|settings/check.py'] and not k2['hook|settings:Kiwi'], (k, k2))
    js = open(os.path.join(ROOT, 'app', 'renderer', 'app.js'), encoding='utf8').read()
    ok('G42', '화면이 넣어 달라는 규칙과 엔진이 찾는 규칙이 같음', G.WAIT_RULE in js, '')
    ok('G56', '훅을 권하는 크기와 앞뒤를 견주는 횟수가 화면과 엔진에서 같음', 'const GN_SMALL = %d;' % G.EDIT_MIN in js and 'const GN_RUNS = %d;' % G.EDIT_RUNS in js, '')
    # ---------- 고치거나 뺀 훅을 스스로 알아보기(0.18.1)
    c3, s3, home3 = os.path.join(root, 'c3'), os.path.join(root, 'g3.json'), os.path.join(root, 'h3')
    os.makedirs(c3); os.makedirs(os.path.join(home3, 'hk'))
    SL, SM = os.path.join(home3, 'hk', 'slow.py'), os.path.join(home3, 'hk', 'small.py')
    ts = lambda d, h=0: datetime(2026, 12, d, h, tzinfo=timezone.utc).timestamp()

    def script(f, text, at):
        open(f, 'w', encoding='utf8').write(text); os.utime(f, (at, at))

    def conf(*names):
        json.dump(dict(hooks=dict(PreToolUse=[dict(hooks=[dict(type='command', command='python3 "$HOME/hk/%s"' % n) for n in names])])), open(os.path.join(c3, 'settings.json'), 'w'))

    def runs(name, day, n, ms, hour=10):
        L = Log(os.path.join(c3, 'projects', '-q', '%s-%d-%d.jsonl' % (name, day, hour)), day, hour)
        L.human(0)
        for i in range(n):
            L.say(20 * i + 1); L.hook(20 * i + 15, 'python3 "$HOME/hk/%s"' % name, ms); L.say(20 * i + 16)
        L.write()

    def run3(until):
        p = subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'gains.py'), '--config', c3, '--store', s3, '--until', until], capture_output=True, text=True, env=dict(os.environ, HOME=home3))
        v = json.loads(p.stdout) if p.returncode == 0 else dict(causes=[], changes=[], err=p.stderr[-600:])
        return v, {x['key']: x for x in v['causes']}, [x for x in v['changes'] if x.get('edit')]
    KS, KM = 'hook|settings/slow.py', 'hook|settings/small.py'
    script(SL, 'a', ts(1)); script(SM, 'a', ts(1)); conf('slow.py', 'small.py')
    runs('slow.py', 3, 50, 10000); runs('small.py', 3, 10, 1000, 14)
    v, c, e = run3('2026-12-03T20:00:00Z')
    ok('G45', '고치지 않은 훅은 그대로 줄일 수 있는 것', e == [] and c[KS]['done'] is False and c[KS]['s'] == 500, v)
    script(SL, 'b', ts(4, 9)); script(SM, 'b', ts(4, 9))
    v, c, e = run3('2026-12-04T09:30:00Z')
    ok('G46', '훅 파일을 고치면 누르지 않아도 바꾼 것으로 앎: 고친 날·고치기 전 한 번의 시간. 아직 돌지 않아 줄었다고 하지 않지만 더 권하지 않음. 작은 훅은 적지 않음',
       [(x['key'], x['day'], x['edit'], x['was'], x['runs'], x['took'], x['quick']) for x in e] == [(KS, '2026-12-04', 'fix', 10.0, 0, None, None)] and c[KS]['done'] is True and c[KS]['marked'] is None, (v, e))
    seen = e[0]['seen'] if e else ''
    runs('slow.py', 4, 4, 100)
    v, c, e = run3('2026-12-04T20:00:00Z')
    ok('G47', '몇 번 돌지 않았으면(5번 미만) 앞뒤를 말하지 않고, 여러 번 재도 한 번만 적음', len(e) == 1 and e[0]['runs'] == 4 and e[0]['quick'] is None and e[0]['seen'] == seen and seen.startswith('2026-12-04T09:30'), e)
    runs('slow.py', 5, 6, 100)
    v, c, e = run3('2026-12-05T20:00:00Z')
    ok('G48', '다섯 번 넘게 돌면 한 번에 걸린 시간의 앞뒤를 견줌', e[0]['quick'] == 'less' and (e[0]['was'], e[0]['took'], e[0]['runs']) == (10.0, 0.1, 10) and c[KS]['done'] is True, e)
    script(SL, 'c', ts(6, 9)); runs('slow.py', 6, 6, 9800)
    v, c, e = run3('2026-12-06T20:00:00Z')
    ok('G49', '다시 고쳤는데 한 번에 걸리는 시간이 처음과 비슷하면 다시 줄일 수 있는 것으로. 처음 고치기 전과 견줌', len(e) == 1 and e[0]['day'] == '2026-12-06' and e[0]['was'] == 10.0 and e[0]['quick'] == 'same' and c[KS]['done'] is False, e)
    v, c, e = run3('2027-01-08T20:00:00Z')
    ok('G50', '고친 날이 재는 기간보다 앞이면 남은 값은 모두 고친 뒤의 것: 다시 크기로 판단', KS not in c and [G.after_edit(dict(key='k', edit='fix', at=10, was=10), {'k': [(t, 1) for t in range(20, 30)]}, b)['done'] for b in (5, 15)] == [True, False], v)
    json.dump(dict(json.load(open(s3, encoding='utf8')), changes=[], scripts={}), open(s3, 'w', encoding='utf8'))
    v, c, e = run3('2026-12-06T20:00:00Z')
    ok('G51', '처음 재는 PC: 재는 기간에 파일이 바뀌었으면 그날을 고친 날로 보고, 알아본 때가 아니라 고친 때로 적음', [(x['day'], x['seen'][:16]) for x in e] == [('2026-12-06', '2026-12-06T09:00')], e)
    conf('small.py')
    v, c, e = run3('2026-12-07T20:00:00Z')
    ok('G52', '설정에서 뺀 훅도 앎: 마지막으로 돈 날, 더 권하지 않음', [(x['key'], x['day'], x['edit']) for x in e] == [(KS, '2026-12-06', 'off')] and c[KS]['done'] is True, e)
    open(os.path.join(c3, 'settings.json'), 'a').write('깨짐')
    json.dump(dict(json.load(open(s3, encoding='utf8')), changes=[]), open(s3, 'w', encoding='utf8'))
    v, c, e = run3('2026-12-07T20:00:00Z')
    ok('G53', '설정 파일을 읽지 못했으면 뺐다고 하지 않음', e == [] and c[KS]['done'] is False, e)
    conf('slow.py', 'small.py'); run3('2026-12-07T21:00:00Z'); conf('small.py'); off = run3('2026-12-07T21:10:00Z')[2]; conf('slow.py', 'small.py'); os.utime(SL, (ts(1) - 90 * 86400,) * 2)
    v, c, e = run3('2026-12-07T21:20:00Z')
    ok('G54', '뺐던 훅을 다시 넣으면 뺐다는 기록을 지움', [x['edit'] for x in off] == ['off'] and e == [] and c[KS]['done'] is False, (off, e))
    raw3 = open(s3, encoding='utf8').read()
    ok('G55', '저장 파일에 훅의 경로·내용이 없음(지문만)', '/hk/' not in raw3 and home3 not in raw3 and KS in raw3, raw3[-300:])
    shutil.rmtree(root)
    print('%d/%d' % (sum(res), len(res)))
    sys.exit(0 if all(res) else 1)


if __name__ == '__main__':
    main()
