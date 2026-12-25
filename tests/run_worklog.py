#!/usr/bin/env python3
"""이번 주 한 일(worklog.py) 정답 시험: 진짜 git 저장소를 임시 폴더에 만들어 끝낸 일·내 것만·주의 경계·저장소 찾기를 본다.
  python3 tests/run_worklog.py   → 하나라도 틀리면 종료 코드 1"""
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
import worklog as W

UNTIL = '2026-12-18T12:00:00Z'      # 금요일. 이번 주 = 12-14(월)부터, 지난주 = 12-07부터
ME, OTHER = 'me@example.com', 'you@example.com'
res = []


def ok(i, desc, cond, note=''):
    res.append(bool(cond))
    print('%s %s %s%s' % ('✓' if cond else '✗', i, desc, '' if cond else ' | %s' % (note,)))


def main():
    root = os.path.realpath(tempfile.mkdtemp(prefix='ad-work-'))
    cfg = os.path.join(root, '.claude')
    genv = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    genv.update(HOME=root, GIT_CONFIG_NOSYSTEM='1')

    def g(d, *a, day=15, who=ME):
        at = '2026-12-%02dT09:00:00Z' % day
        p = subprocess.run(['git', '-C', d, *a], capture_output=True, text=True, env=dict(genv, GIT_AUTHOR_DATE=at, GIT_COMMITTER_DATE=at, GIT_AUTHOR_NAME='n', GIT_COMMITTER_NAME='n', GIT_AUTHOR_EMAIL=who, GIT_COMMITTER_EMAIL=who))
        assert p.returncode == 0, (a, p.stderr)
        return p.stdout

    def repo(name, url=None, email=ME):
        d = os.path.join(root, 'work', name)
        os.makedirs(d)
        g(d, 'init', '-q', '-b', 'main')
        if email:
            g(d, 'config', 'user.email', email)
        if url:
            g(d, 'remote', 'add', 'origin', url)
        return d

    def commit(d, msg, **k):
        g(d, 'commit', '-q', '--allow-empty', '-m', msg, **k)

    def merge(d, br, msgs, title, day, who=ME, by=ME):
        g(d, 'checkout', '-q', '-b', br)
        for m in msgs:
            commit(d, m, day=day, who=who)
        g(d, 'checkout', '-q', 'main')
        g(d, 'merge', '-q', '--no-ff', br, '-m', title, day=day, who=by)
    shop = repo('shop-local', 'git@example.com:Team/shop.git')
    commit(shop, '처음', day=1)
    commit(shop, '지난주에 바로 올린 고침', day=9)
    merge(shop, 'f1', ['작은 1', '작은 2'], 'Merge pull request #7 from Team/f1\n\n장바구니 만들기', 15)
    merge(shop, 'f2', ['남의 커밋'], 'Merge pull request #8 from Team/f2\n\n남이 만든 것', 15, who=OTHER)            # 내가 합쳐 주기만 한 남의 PR
    merge(shop, 'f3', ['이름 없는 커밋'], 'Merge pull request #9 from Team/f3\n\n회사 메일로 올린 PR', 16, who='work@example.com', by='x@example.com')
    commit(shop, '결제 고치기 (#10)', day=16, who='12+me@users.noreply.github.com')                                  # squash: 메일이 다르지만 이 PC에서 올린 PR
    commit(shop, '남의 squash (#11)', day=16, who=OTHER)
    commit(shop, '열쇠 ghp_' + 'a' * 36 + ' 를 뺌', day=16)
    g(shop, 'tag', 'v1.2.0')
    solo = repo('solo'); commit(solo, '처음', day=1)
    merge(solo, 'g1', ['하나뿐인 커밋'], "Merge branch 'g1'", 16)
    merge(solo, 'g2', ['받아 온 것'], "Merge branch 'main' of github.com:Team/solo", 16)
    g(shop, 'checkout', '-q', '-b', 'main2'); g(shop, 'checkout', '-q', 'main')
    g(shop, 'checkout', '-q', '-b', 'f4', 'HEAD~1'); commit(shop, '아직 만드는 중', day=17); commit(shop, '작은 1', day=17)
    g(shop, 'checkout', '-q', 'main')
    g(shop, 'checkout', '-q', '-b', 'f5'); commit(shop, '아직 만드는 중', day=17); g(shop, 'checkout', '-q', 'main')      # 다시 얹은 같은 커밋
    g(shop, 'worktree', 'add', '-q', os.path.join(root, 'trees', 'wt'), 'f4')
    quiet, nome, plain = repo('quiet'), repo('nomail', email=None), os.path.join(root, 'notes')
    commit(quiet, '예전 일', day=1); commit(nome, '누구인지 모름', day=15)
    os.makedirs(plain)
    evil = os.path.join(root, 'ran.txt')
    g(shop, 'config', 'core.fsmonitor', 'touch ' + evil)
    pd = os.path.join(cfg, 'projects', '-p')
    os.makedirs(pd)

    def log(name, day, cwd, calls, title=None, prs=(), hour=10, mins=10, ask='해 줘', **k):
        """mins분 동안 1분마다 한 줄. calls: 처음에 부른 도구"""
        L = []
        add = lambda s, **e: L.append(dict(e, uuid='%s%d' % (name, len(L)), sessionId=name, timestamp='2026-12-%02dT%02d:%02d:00Z' % (day + (hour + s // 60) // 24, (hour + s // 60) % 24, s % 60), cwd=cwd))
        add(0, type='user', message=dict(role='user', content=ask), **k)
        for i in range(1, mins + 1):
            add(i, type='assistant', message=dict(role='assistant', content=[dict(type='tool_use', id='t%d' % i, name=n, input=inp) for n, inp in (calls if i == 1 else [])] or '답'))
        for r, n in prs:
            L.append(dict(type='pr-link', sessionId=name, prNumber=n, prRepository=r, timestamp='2026-12-%02dT%02d:30:00Z' % (day, hour)))
        if title:
            L.append(dict(type='ai-title', sessionId=name, aiTitle='옛 제목')); L.append(dict(type='ai-title', sessionId=name, aiTitle=title))
        open(os.path.join(pd, name + '.jsonl'), 'w', encoding='utf8').write('깨진 줄\n' + ''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in L))
    # 대화는 quiet 폴더에서 열었지만 일은 shop에서 함
    log('s1', 15, quiet, [('Bash', dict(command='cd %s && git commit -m x' % shop))], '장바구니 작업', [('Team/shop', 10), ('Team/shop', 9)])
    log('s2', 16, os.path.join(root, 'trees', 'wt'), [], '워크트리에서', mins=20)
    log('s3', 16, plain, [('Write', dict(file_path=os.path.join(plain, 'a.md')))], '기획서 정리', mins=30)
    log('s4', 16, plain, [], '짧은 대화', mins=3)
    log('s5', 17, quiet, [], '조용한 저장소에서 조사', mins=12)
    log('s6', 17, nome, [], '메일 없는 저장소', mins=6)
    log('s9', 17, solo, [], '앞', hour=8, mins=2); log('s9b', 17, solo, [], '뒤', hour=9, mins=2)
    a, b = (open(os.path.join(pd, x + '.jsonl'), encoding='utf8').read() for x in ('s9', 's9b'))      # 한 대화 안에서 58분 자리 비움
    open(os.path.join(pd, 's9.jsonl'), 'w', encoding='utf8').write(a + b.replace('"s9b"', '"s9"')); os.remove(os.path.join(pd, 's9b.jsonl'))
    H = dict(origin=dict(kind='human'))
    log('n1', 14, plain, [], mins=15, ask='경쟁사 비교를 한 장으로 줄여 줘\n표는 빼고 kim@example.com 에게 보낼 글로', **H)       # 제목이 없는 대화
    log('n2', 14, plain, [], mins=14, hour=13, ask='<system-reminder>알림</system-reminder>', **H)                                  # 사람이 친 말이 없음
    log('n3', 14, shop, [], '결제 방식 비교', mins=13, hour=15, ask='어떤 방식이 나은지 비교해 줘', **H)                                  # 커밋이 있는 저장소에서 커밋 없이 한 일
    log('n4', 14, shop, [('Bash', dict(command='git add -A && git -C . commit -m x'))], '커밋한 대화', mins=11, hour=17, ask='고쳐 줘', **H)
    log('s7', 9, shop, [], '지난주 대화', mins=60)
    log('s8', 13, plain, [], '일요일 밤에 연 대화', hour=23, mins=70)       # 월요일 0시를 넘김: 60분 + 10분

    def run(*a):
        p = subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'worklog.py'), '--until', UNTIL, *a], capture_output=True, text=True, env=genv)
        return json.loads(p.stdout) if p.returncode == 0 else dict(err=p.stderr[-600:])
    v = run()
    t, l = (v.get('weeks') or [{}, {}])[:2]
    P = {p['name']: p for p in t.get('projects', [])}
    s = P.get('shop') or dict(done=[], doing=[], rel=[], act=0)
    done = [(x['t'], x['n'], x['day']) for x in s['done']]
    ok('W01', '대화를 연 폴더가 아니라 일한 저장소로 셈(이름은 원격 이름), 워크트리도 한 저장소', list(P) == ['shop', 'solo'] and s['act'] == 1800 + 780 + 660, v)
    ok('W02', '합친 PR은 PR 제목 하나로(안의 작은 커밋을 따로 세지 않음)', ('장바구니 만들기', 7, '2026-12-15') in done and not any('작은' in x[0] for x in done), done)
    ok('W03', '남의 PR·남의 squash는 빼고, 이 PC의 대화에서 올린 PR은 메일이 달라도 넣음', {x[1] for x in done} == {7, 9, 10, None} and ('결제 고치기', 10, '2026-12-16') in done, done)
    ok('W04', '비밀 열쇠 꼴은 가림', any('[가림: 키]' in x[0] for x in done) and 'ghp_' not in json.dumps(v), done)
    ok('W05', '이번 주와 지난주를 나눔, 더 오래된 것은 없음', [x['t'] for x in l['projects'][0]['done']] == ['지난주에 바로 올린 고침'] and '처음' not in json.dumps(v, ensure_ascii=False) and (t['first'], t['last'], l['first'], l['last']) == ('2026-12-14', '2026-12-18', '2026-12-07', '2026-12-13'), l)
    ok('W06', '아직 안 합친 커밋은 따로, 다시 얹은 같은 커밋은 한 번만', sorted(x['t'] for x in s['doing']) == ['아직 만드는 중', '작은 1'], s['doing'])
    ok('W07', '내보낸 버전(태그)', s['rel'] == ['v1.2.0'], s['rel'])
    ok('W08', '커밋이 없는 일은 대화 제목(마지막 것)과 시간으로, 5분이 안 되면 뺌', [(x['t'], x['act']) for x in t['talks'] if not x['ask'] and not x['repo']] == [('기획서 정리', 1800), ('조용한 저장소에서 조사', 720), ('일요일 밤에 연 대화', 600), ('메일 없는 저장소', 360)], t['talks'])
    ok('W17', '제목이 없는 대화는 내가 처음 시킨 말의 첫 줄로(가린 것), 친 말도 없으면 뺌', [(x['t'], x['act']) for x in t['talks'] if x['ask']] == [('경쟁사 비교를 한 장으로 줄여 줘', 900)] and 'example.com' not in json.dumps(t['talks']), t['talks'])
    ok('W18', '커밋이 있는 저장소에서도 커밋하지 않은 대화는 후보로(저장소 이름과 함께), 커밋한 대화는 아님', [(x['t'], x['repo'], x['act']) for x in t['talks'] if x['repo']] == [('워크트리에서', 'shop', 1200), ('결제 방식 비교', 'shop', 780)] and not any('커밋한' in x['t'] for x in t['talks']), t['talks'])
    ok('W09', '주의 경계를 넘은 대화는 시간을 나눔', [(x['t'], x['act']) for x in l['talks'] if not x['repo']] == [('일요일 밤에 연 대화', 3600)], l['talks'])
    ok('W10', '내가 누구인지 모르는 저장소는 이름을 알림(빠진 까닭)', t['no_me'] == ['nomail'], t['no_me'])
    ok('W11', '저장소 설정에 적힌 프로그램을 띄우지 않음', not os.path.exists(evil))
    state = lambda: g(shop, 'for-each-ref') + g(shop, '-c', 'core.fsmonitor=false', 'status', '--porcelain')
    before = state(); again = run()
    ok('W12', '저장소를 바꾸지 않고, 같은 자료면 같은 결과', before == state() and again == v, (before, state(), again == v))
    ok('W13', '명령에서 폴더 찾기: cd·git -C·따옴표·$HOME, 상대 경로와 글 속의 cd는 아님', W.places('Bash', dict(command='echo cd /no; cd "/a b/c" && git -C /d log; cd ../x\ncd $HOME/e')) == ['/a b/c', '/d', os.path.expanduser('~/e')] and W.places('Read', dict(file_path='/z/a')) == [], W.places('Bash', dict(command='echo cd /no; cd "/a b/c" && git -C /d log; cd ../x\ncd $HOME/e')))
    so = P.get('solo') or dict(done=[], act=None)
    ok('W15', '5분 넘게 기록이 없던 때는 일한 시간에서 뺌', so['act'] == 240, so)
    ok('W16', 'PR 없이 합친 브랜치는 그 하나뿐인 커밋의 제목으로, 최신 것을 받아 온 합치기는 세지 않음', [x['t'] for x in so['done']] == ['하나뿐인 커밋'], so)
    e = run('--config', os.path.join(root, 'none'))
    ok('W14', '기록이 없어도 오류 없이 빈 결과', [w['projects'] + w['talks'] for w in e.get('weeks', [1])] == [[], []], e)
    shutil.rmtree(root)
    print('%d/%d' % (sum(res), len(res)))
    sys.exit(0 if all(res) else 1)


if __name__ == '__main__':
    main()
