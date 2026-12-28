#!/usr/bin/env python3
"""규칙 지킴(keep.py)과 막는 장치(guard.py) 정답 시험: 셀 수 있는 규칙 고르기, 지킴·어김 세기, 넣기 전후, 정리, 막기, 저절로 확인.
  python3 tests/run_keep.py   → 하나라도 틀리면 종료 코드 1"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
os.environ['TZ'] = 'UTC'
time.tzset()
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import guard as U
import keep as K

UNTIL = '2026-12-20T00:00:00Z'
res = []


def ok(i, desc, cond, note=''):
    res.append(bool(cond))
    print('%s %s %s%s' % ('✓' if cond else '✗', i, desc, '' if cond else ' | %s' % (note,)))


KINDS = [('Never use `npm install`. Use `pnpm`.', 'nocmd|npm install'), ('`--no-verify`를 쓰지 않는다', 'nocmd|--no-verify'), ('`package-lock.json`은 손으로 고치지 말 것', 'nofile|package-lock.json'),
         ('Always respond in Korean', 'ko|'), ('답은 한국어로 쓴다', 'ko|'), ('커밋 전에 테스트를 돌린다', 'test|'), ('Run tests before you commit', 'test|'), ('1분 넘게 걸릴 명령은 뒤에서 돌린다(run_in_background)', 'bg|'),
         ('PR을 올린 뒤 충돌 없이 병합할 수 있는지 확인한다', 'pr|'), ('파일 편집과 `git commit`을 한 번에 보내지 않는다', 'mix|'), ('출력을 파이프(`| tail`)로 자른 채 커밋을 잇지 않는다', 'cut|')]
NOT = ['테스트 없이 `git commit` 하지 않는다', 'README는 한국어로 번역하지 않는다', '`npm test`가 통과할 때까지 쓰지 않는다', 'Playwright `_electron.launch`도 쓰지 않는다', 'PR 제목은 짧게 쓴다', '코드는 `prettier`로 맞춘다', "Don't use `npm` unless asked"]
USES = [('npm publish --tag x', 1), ('echo "npm publish"', 0), ("cat > a <<'E'\nnpm publish\nE\nls", 0), ("cat > a <<'E'\nE\nnpm publish", 1), ('cd a && X=1 npm publish', 1), ('npm run publish', 0), ('grep -r "npm publish" .', 0), ('true; (npm publish)', 1), ('git commit -m "npm publish\n끝"', 0)]
CUT = [('npm test | tail -5 && git commit -m a', 1), ('npm test && git commit -m a', 0), ('ls | head; npm test && git commit -m a', 0), ('npm test 2>&1 | tail && git add . && git -C /x commit -m a', 1), ('npm test | tail && git log', 0)]


class Talk:
    """가짜 대화 기록"""
    def __init__(self, cfg, name, cwd):
        d = os.path.join(cfg, 'projects', name)
        os.makedirs(d, exist_ok=True)
        self.f, self.cwd, self.n, self.name = os.path.join(d, name + '.jsonl'), cwd, 0, name

    def row(self, at, kind, content, **more):
        self.n += 1
        with open(self.f, 'a', encoding='utf8') as fh:
            fh.write(json.dumps(dict(dict(type=kind, uuid='%s-%d' % (self.name, self.n), timestamp=at, cwd=self.cwd, message=dict(role=kind, content=content, id=more.pop('mid', '%s-m%d' % (self.name, self.n)))), **more), ensure_ascii=False) + '\n')

    def say(self, at, text):
        self.row(at, 'assistant', [dict(type='text', text=text)])

    def tool(self, at, end, name, inp, fail=None, mid=None):
        i = '%s-t%d' % (self.name, self.n)
        self.row(at, 'assistant', [dict(type='tool_use', id=i, name=name, input=inp)], **(dict(mid=mid) if mid else {}))
        self.row(end, 'user', [dict(type='tool_result', tool_use_id=i, content=fail or 'ok', is_error=bool(fail))])

    def sh(self, at, cmd, sec=1, **k):
        d, t = at[:11], at[11:]
        h, m, s = (int(x) for x in t[:8].split(':'))
        e = h * 3600 + m * 60 + s + sec
        self.tool(at, '%s%02d:%02d:%02dZ' % (d, e // 3600, e // 60 % 60, e % 60), 'Bash', dict(command=cmd, **({'run_in_background': True} if k.pop('bg', 0) else {})), **k)


KO, EN = '결과를 확인했고 시험도 모두 통과했습니다. ' * 4, 'I checked the result and every single test has passed now. ' * 3


def main():
    for t, want in KINDS:
        ok('K01', '셀 수 있는 규칙: %s' % t[:24], ['%s|%s' % k for k in K.kinds(t)] == [want], K.kinds(t))
    ok('K02', '조건이 붙거나 명령이 아닌 것은 셀 수 없다고 한다', not [t for t in NOT if K.kinds(t)], [(t, K.kinds(t)) for t in NOT if K.kinds(t)])
    ok('K03', '예문·따옴표 속 글자는 명령을 쓴 것이 아니다', not [c for c, w in USES if U.uses(c, 'npm publish') != bool(w)], [c for c, w in USES if U.uses(c, 'npm publish') != bool(w)])
    ok('K04', '자른 출력 뒤 커밋만 잡는다', not [c for c, w in CUT if U.cut_commit(c) != bool(w)], [c for c, w in CUT if U.cut_commit(c) != bool(w)])
    ok('K05', '파일 꼴 맞추기', U.touches('/a/db/V1.sql', 'db/V*.sql') and not U.touches('/a/x.env', '.env') and U.touches('/a/.env', '.env') and U.touches('/a/dist/x/y.js', './dist/'))
    ok('K06', '코드 속 영어는 영어 답이 아니고, 짧으면 모른다', U.not_korean('```\n' + EN + '```') is None and U.not_korean(KO + EN[:50]) is False and U.not_korean(EN) is True)

    root = os.path.realpath(tempfile.mkdtemp(prefix='ad keep-'))
    cfg, shop, api, gd, store = (os.path.join(root, x) for x in ('cfg', 'w/shop', 'w/api', 'data/guard', 'data/keep.json'))
    for d in (cfg, shop, api, os.path.dirname(gd)):
        os.makedirs(d)

    def put(f, t):
        open(f, 'w', encoding='utf8').write(t)
    put(cfg + '/CLAUDE.md', '- 1분 넘게 걸릴 명령은 뒤에서 돌린다(run_in_background)\n- 답은 한국어로 쓴다\n- 알기 쉽게 쓴다 결론부터\n')
    put(shop + '/CLAUDE.md', '- `npm publish`는 쓰지 않는다\n- 답은 한국어로 쓴다\n- 커밋 전에 테스트를 돌린다\n- 배포는 `npm publish --tag next`로 올린다\n- `gen/*.js`는 손으로 고치지 않는다\n- 파일 편집과 `git commit`을 한 번에 보내지 않는다\n')
    put(api + '/CLAUDE.md', '- PR을 올린 뒤 충돌 없이 병합할 수 있는지 확인한다\n')
    put(root + '/data/repeats.json', json.dumps(dict(groups=[dict(rule='답은 모두 한국어로 쓴다', added='2026-12-15T00:00:00+00:00')])))
    put(root + '/data/gains.json', json.dumps(dict(changes=[dict(auto=True, day='2026-12-16', kind='mark')])))
    a, b = Talk(cfg, 'shop', shop), Talk(cfg, 'api', api)
    for d in range(4):
        a.say('2026-12-%02dT01:00:00Z' % (10 + d), EN)                       # 넣기 전: 영어 4번
    for h in range(9):
        a.say('2026-12-17T%02d:00:00Z' % h, KO)                              # 넣은 뒤: 한국어 9번, 영어 0번
    a.sh('2026-12-10T02:00:00Z', 'npm run build', 200)                       # 넣기 전 오래 1
    a.sh('2026-12-16T02:00:00Z', 'npm run build', 200)                       # 넣은 날도 넣기 전으로
    a.sh('2026-12-18T02:00:00Z', 'npm run build', 200)                       # 넣은 뒤 1
    a.sh('2026-12-18T02:10:00Z', 'npm run e2e', 1, bg=1)
    a.sh('2026-12-18T02:12:00Z', 'ls', 2)
    a.sh('2026-12-18T03:00:00Z', 'npm publish', 1)
    a.sh('2026-12-18T03:01:00Z', "cat > x <<'E'\nnpm publish\nE", 1)
    a.sh('2026-12-18T03:02:00Z', 'npm publish', 1, fail='PreToolUse:Bash hook error: [x]: 막음')
    a.tool('2026-12-18T04:00:00Z', '2026-12-18T04:00:01Z', 'Edit', dict(file_path=shop + '/a.js'))
    a.sh('2026-12-18T04:01:00Z', 'git commit -m 1')                          # 시험 없이
    a.tool('2026-12-18T04:02:00Z', '2026-12-18T04:02:01Z', 'Edit', dict(file_path=shop + '/a.js'))
    a.sh('2026-12-18T04:03:00Z', 'npm test')
    a.sh('2026-12-18T04:04:00Z', 'git commit -m 2')                          # 시험 뒤
    a.tool('2026-12-18T04:05:00Z', '2026-12-18T04:05:01Z', 'Edit', dict(file_path=shop + '/gen/z.js'), mid='same')
    a.sh('2026-12-18T04:05:02Z', 'npm test && git commit -m 3', mid='same')  # 편집과 한 번에
    b.sh('2026-12-18T05:00:00Z', 'gh pr create --title a')
    b.sh('2026-12-18T05:01:00Z', 'gh pr checks')                             # CI만 봄: 병합 확인 아님
    b.sh('2026-12-18T05:02:00Z', 'gh pr create --title b')
    b.sh('2026-12-18T05:03:00Z', 'gh pr view --json mergeable')
    b.sh('2026-12-18T05:04:00Z', 'npm publish')                              # 이 규칙은 shop에만 있다

    def run(*more, until=UNTIL):
        p = subprocess.run([sys.executable, '-B', ROOT + '/keep.py', '--config', cfg, '--store', store, '--guard', gd, '--repeats', root + '/data/repeats.json', '--gains', root + '/data/gains.json', '--until', until, *more], capture_output=True, text=True)
        return p.returncode, json.loads(p.stdout) if p.returncode == 0 else p.stderr
    c, v = run()
    if c:
        print(v)
        sys.exit(1)
    r = {x['kind']: x for x in v['rules']}
    ok('K10', '셀 수 있는 규칙만 모으고 모든 규칙 줄 수도 센다', sorted(r) == sorted(['bg', 'ko', 'nocmd', 'test', 'nofile', 'mix', 'pr']) and v['lines'] == 9, (sorted(r), v['lines']))
    ok('K11', '계정 규칙이 프로젝트 규칙보다 앞선다', r['ko']['dirs'] is None and r['ko']['file'] == cfg + '/CLAUDE.md' and r['nocmd']['dirs'] == [shop], r['ko'])
    ok('K12', '한국어 답: 넣기 전 어김 4, 넣은 뒤 지킴 9', r['ko']['before'] == [0, 4] and r['ko']['after'] == [9, 0] and r['ko']['state'] == 'good', r['ko'])
    ok('K13', '뒤에서: 짧은 명령은 세지 않고, 넣은 날은 넣기 전으로', r['bg']['before'] == [0, 2] and r['bg']['after'] == [1, 1] and r['bg']['state'] == 'wait', r['bg'])
    ok('K14', '쓰지 않을 명령: 예문·막힌 것·다른 프로젝트는 빼고 1번', r['nocmd']['week'] == [0, 1] and r['nocmd']['state'] == 'some', r['nocmd'])
    ok('K15', '커밋 전 시험: 지킴 2, 어김 1', r['test']['week'] == [2, 1], r['test'])
    ok('K16', '편집과 커밋을 한 답에 보낸 것 1번', r['mix']['week'] == [2, 1], r['mix'])
    ok('K17', '고치지 않을 파일 1번', r['nofile']['week'] == [0, 1] and r['nofile']['ex'][0]['text'].endswith('gen/z.js'), r['nofile'])
    ok('K18', 'PR: CI만 본 것은 확인이 아니다', r['pr']['week'] == [1, 1], r['pr'])
    td = [(x['kind'], x['a']['line']) for x in v['tidy']]
    ok('K19', '정리: 겹치는 규칙과 부딪히는 규칙', ('same', 2) in td and any(x['kind'] == 'clash' and x['what'] == 'npm publish' and x['b']['line'] == 4 for x in v['tidy']) and len(td) == 2, v['tidy'])
    ok('K20', '막을 수 있는 방식: 막기·알려 주기·없음', (r['nocmd']['can'], r['bg']['can'], r['test']['can']) == ('stop', 'tell', ''), [(k, x['can']) for k, x in r.items()])
    ok('K21', '켜기 전에는 막는 장치 폴더를 만들지 않는다', not os.path.exists(gd))

    ok('K30', '막을 수 없는 규칙은 켜지지 않는다', run('--on', 'test|')[0] != 0)
    run('--quick', '--on', 'nocmd|npm publish')
    run('--on', 'bg|')
    c, v = run('--quick', '--on', 'ko|')
    ok('K44', '빨리 켜기는 다시 세지 않고 센 값도 그대로', {x['kind']: x['week'] for x in v['rules']} == {k: x['week'] for k, x in r.items()})
    ok('K31', '켜면 장치와 규칙이 놓이고, 아직 안 걸렸다고 한다', sorted(os.listdir(gd)) == ['guard.py', 'rules.json'] and v['wired'] == [] and sum(x['on'] for x in v['rules']) == 3, (os.listdir(gd), v['wired']))

    def fire(**k):
        p = subprocess.run([sys.executable, v['guard'], '--hook'], input=json.dumps(k), capture_output=True, text=True)
        return p.returncode, json.loads(p.stdout) if p.stdout else None, p.stderr
    pre = lambda cmd, cwd=shop: fire(hook_event_name='PreToolUse', tool_name='Bash', cwd=cwd, tool_input=dict(command=cmd))
    x = pre('npm publish')
    ok('K32', '막기: 까닭에 내 규칙 글이 들어간다', x[0] == 0 and x[1]['hookSpecificOutput']['permissionDecision'] == 'deny' and '`npm publish`는 쓰지 않는다' in x[1]['hookSpecificOutput']['permissionDecisionReason'], x)
    ok('K33', '다른 프로젝트·예문은 막지 않는다', pre('npm publish', api)[1] is None and pre('echo "npm publish"')[1] is None and pre('npm publish', shop + '-old')[1] is None)
    post = lambda ms, **i: fire(hook_event_name='PostToolUse', tool_name='Bash', cwd=api, tool_input=dict(command='x', **i), duration_ms=ms)[1]
    ok('K34', '오래 걸린 명령은 끝난 뒤 알려 준다(막지 않음)', 'additionalContext' in post(61000)['hookSpecificOutput'] and post(59000) is None and post(90000, run_in_background=True) is None)
    stop = lambda t, again=False: fire(hook_event_name='Stop', cwd=api, stop_hook_active=again, last_assistant_message=t)[1]
    ok('K35', '영어 답은 한 번만 다시 쓰게 한다', stop(EN)['decision'] == 'block' and stop(EN, True) is None and stop(KO) is None)
    p = subprocess.run([sys.executable, v['guard'], '--hook'], input='깨진 입력', capture_output=True, text=True)
    ok('K36', '깨진 입력에도 막지 않고 조용히 끝난다', (p.returncode, p.stdout, p.stderr) == (0, '', ''), p)
    c, v = run('--off', 'ko|')
    ok('K37', '막은 횟수를 센다(내용은 적지 않음)', {x['kind']: x['blocked'] for x in v['rules']}['nocmd'] == 1 and 'publish --' not in open(gd + '/log.jsonl').read() and 'I checked' not in open(gd + '/log.jsonl').read())
    ok('K38', '끄면 바로 막지 않는다', stop(EN) is None and pre('npm publish')[1] is not None)
    put(cfg + '/settings.json', json.dumps(dict(hooks=v['hooks'])))
    ok('K39', '설정에 걸린 것을 알아본다(빈칸 든 경로)', run('--quick')[1]['wired'] == ['PostToolUse', 'PreToolUse', 'Stop'])
    cmd = v['hooks']['PreToolUse'][0]['hooks'][0]['command']
    sh = lambda: subprocess.run(['/bin/sh', '-c', cmd], input=json.dumps(dict(hook_event_name='PreToolUse', tool_name='Bash', cwd=shop, tool_input=dict(command='npm publish'))), capture_output=True, text=True)
    p = sh()
    ok('K45', '설정에 넣는 명령 그대로 돌려도 막는다', p.returncode == 0 and '"deny"' in p.stdout, p)
    os.rename(gd, gd + '-x')
    p = sh()
    ok('K46', '장치를 지워도 일을 막지 않는다', (p.returncode, p.stdout, p.stderr) == (0, '', ''), p)
    os.rename(gd + '-x', gd)

    was = {x['key']: x['before'] for x in v['rules']}
    os.remove(a.f)
    c, v2 = run(until='2026-12-20T01:00:00Z')
    ok('K40', '기록이 지워져도 전에 센 값은 남는다', {x['key']: x['before'] for x in v2['rules']} == was and [x for x in v2['rules'] if x['kind'] == 'ko'][0]['after'] == [9, 0], v2['rules'])
    md = open(cfg + '/CLAUDE.md', encoding='utf8').read()
    put(cfg + '/CLAUDE.md', '- 알기 쉽게 쓴다 결론부터\n')
    run(until='2026-12-20T01:10:00Z')
    put(cfg + '/CLAUDE.md', md)
    c, v2 = run(until='2026-12-20T01:20:00Z')
    ok('K43', '규칙을 뺐다가 다시 넣어도 전에 센 값을 잇는다', [x for x in v2['rules'] if x['kind'] == 'bg'][0]['before'] == [0, 2], v2['rules'])
    os.remove(cfg + '/CLAUDE.md')
    c, v3 = run('--no-files', until='2026-12-20T01:00:00Z')
    ok('K41', '저절로 확인은 규칙 파일을 다시 읽지 않는다', 'ko' in {x['kind'] for x in v3['rules']} and v3['lines'] == v2['lines'])
    for h in range(12):
        b.say('2026-12-20T%02d:10:00Z' % (h + 1), EN)
    one, two = run('--no-files', until='2026-12-21T00:00:00Z')[1], run('--no-files', until='2026-12-21T00:10:00Z')[1]
    ok('K42', '지켜지던 규칙을 다시 어기면 한 번만 알린다', one['relapsed'] == ['ko|'] and two['relapsed'] == [], (one['relapsed'], two['relapsed']))
    shutil.rmtree(root)
    print('%d/%d' % (sum(res), len(res)))
    sys.exit(0 if all(res) else 1)


if __name__ == '__main__':
    main()
