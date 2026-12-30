#!/usr/bin/env python3
"""전체 구조(layout.py)와 기준표(layout_rules.json) 정답 시험: 기준마다 맞힘·헛짚음·놓침을 세고, 목표 구조와 사람이 정한 것을 본다.
  python3 tests/run_layout.py            → 하나라도 틀리면 종료 코드 1
  python3 tests/run_layout.py --sources  → 출처를 확인한 지 90일이 넘은 기준만 알린다(내보내기 전에)
틀린 결과를 알게 되면 tests/layout_cases.json에 지어낸 예로 바꿔 더한다(실제 이름과 글은 넣지 않는다)."""
import collections
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import layout as L
RULES = json.load(open(os.path.join(ROOT, 'layout_rules.json'), encoding='utf8'))
CASES = json.load(open(os.path.join(HERE, 'layout_cases.json'), encoding='utf8'))
NOW = '2026-12-30T00:00:00Z'
ENV = dict(os.environ, GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_NOSYSTEM='1', GIT_AUTHOR_NAME='a', GIT_AUTHOR_EMAIL='a@example.com', GIT_COMMITTER_NAME='a', GIT_COMMITTER_EMAIL='a@example.com')
res = []


def ok(i, desc, cond, note=''):
    res.append(bool(cond))
    print('%s %s %s%s' % ('✓' if cond else '✗', i, desc, '' if cond else ' | %s' % (str(note)[:900],)))


def put(p, t):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf8') as fh:
        fh.write(t)


def git(d, *a):
    subprocess.run(['git', '-C', d, *a], check=True, capture_output=True, env=ENV)


class PC:
    """지어낸 PC 하나: 집 폴더, 프로젝트들, 대화 기록"""
    def __init__(self, files, talks=1, old=False, repo=True):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix='ad-layout-'))
        self.cfg, self.w = self.root + '/me/.claude', self.root + '/me/w'      # 실제처럼 집 폴더 안에
        os.makedirs(self.cfg)
        os.makedirs(self.w)
        for p, t in files.items():
            put(self.cfg + p[1:] if p.startswith('~/') else self.w + '/' + p, t)
        for d in sorted(os.listdir(self.w)):
            if os.path.isdir(self.w + '/' + d):
                if repo:
                    git(self.w + '/' + d, 'init', '-q', '-b', 'main')
                self.talk(self.w + '/' + d, talks, old)

    def talk(self, d, n, old=False):
        at = datetime.datetime.fromisoformat(NOW.replace('Z', '+00:00')).timestamp() - (200 if old else 5) * 86400
        for i in range(n):
            p = '%s/projects/%s/%d.jsonl' % (self.cfg, re.sub(r'[^A-Za-z0-9]', '-', d), i)
            put(p, json.dumps(dict(cwd=d)) + '\n')
            os.utime(p, (at, at))

    def run(self, *a):
        p = subprocess.run([sys.executable, '-B', ROOT + '/layout.py', '--config', self.cfg, '--store', self.root + '/layout.json', '--docs', self.root + '/docs.json', '--until', NOW, *a], capture_output=True, text=True, env=dict(ENV, HOME=self.root + '/me'))
        return json.loads(p.stdout) if p.returncode == 0 else p.stderr

    def done(self):
        shutil.rmtree(self.root)


def items(v, rule=None):
    return [x for g in [v['common'], *v['projects']] for x in g['items'] if rule in (None, x['rule'])]


def proj(v, name):
    return next((p for p in v['projects'] if p['name'] == name), None)


def table():
    ids = [r['id'] for r in RULES['rules']]
    bad = [r.get('id') for r in RULES['rules'] if not (r['find'] in L.FIND and r['how'] in ('regex', 'algo', 'ai') and r['sure'] in L.SURE and r['name'] and r['to'] and r['why']
           and r['source']['url'].startswith('https://') and re.fullmatch(r'\d{4}-\d\d-\d\d', r['source']['seen']) and (r['how'] != 'regex' or re.compile(r['pattern'])))]
    ok('L1', '기준표: 줄마다 찾는 법·옮길 자리·까닭·출처가 있고 이름이 겹치지 않음', not bad and len(set(ids)) == len(ids), bad)
    score = collections.defaultdict(collections.Counter)
    wrong = []
    for c in CASES:
        pc = PC(c['files'], c.get('talks', 1), c.get('old', False))
        try:
            v = pc.run()
            got = [x['sure'] for x in items(v, c['rule'])] if isinstance(v, dict) else [v]
        finally:
            pc.done()
        good = got == [c['hit']] if isinstance(c['hit'], str) else bool(got) == c['hit']
        kind = '맞힘' if good else '놓침' if c['hit'] else '헛짚음'
        score[c['rule']][kind] += 1
        if good == bool(c.get('miss')):      # miss: 아직 못 가리는 것으로 적어 둔 예. 맞히게 되면 표시를 뗀다
            wrong.append('%s: %s → %s %s' % (c['rule'], c['name'], kind, got))
    for i in ids:
        print('  %-18s 맞힘 %d · 헛짚음 %d · 놓침 %d' % (i, score[i]['맞힘'], score[i]['헛짚음'], score[i]['놓침']))
    ok('L2', '기준마다 맞는 예와 틀린 예를 모두 가림', not wrong, '\n    '.join(wrong))
    has = {i: {bool(c['hit']) for c in CASES if c['rule'] == i} for i in ids}
    ok('L3', '모든 기준에 맞는 예와 틀린 예가 함께 있고, "확실"은 헛짚음이 0', all(v == {True, False} for v in has.values()) and set(score) == set(ids) and not any(score[r['id']]['헛짚음'] for r in RULES['rules'] if r['sure'] == '확실'), has)


def whole():
    keep = '- 답은 짧게 쓴다 언제나 그렇게 한다\n'
    pc = PC({'~/CLAUDE.md': '- 한국어로 답한다 언제나 그렇게 한다\n', '~/agents/qa.md': '---\nname: qa\ndescription: x\n---\n코드는 고치지 않는다.\n',
             'shop/CLAUDE.md': '# shop\n' + keep + '- 기준은 `docs/none.md`의 둘째 절이다\n\n## 지금 상태\n- 결제 화면을 만드는 중이고 주문은 끝났다\n- 다음은 배송 화면을 만든다\n',
             'shop/README.md': '# shop\n', 'shop/docs/decisions/001-a.md': '# a\n', 'shop/docs/decisions/002-b.md': '# b\n', 'shop/.claude/rules/web.md': '---\npaths: web/**\n---\n- 색은 토큰만 쓴다 언제나\n',
             'shop/.claude/skills/ship/SKILL.md': '---\nname: ship\ndescription: x\n---\n- 태그를 먼저 만들고 올린다\n', 'shop/.gitignore': 'out/\n', 'shop/out/r1.md': '# 1\n', 'shop/out/r2.md': '# 2\n', 'shop/kit/skills/plan/SKILL.md': '# 제품\n', 'shop/kit/specs/a.md': '# 제품\n',
             'calm/CLAUDE.md': keep.replace('짧게', '길게'), 'calm/docs/progress.md': '# 진행\n', 'api/CLAUDE.md': '- 서버를 고치면 다시 켠다 언제나\n\n## 진행 상황\n- 로그인은 끝났고 결제는 반쯤 했다\n- 다음은 주문 응답을 만든다\n', 'api/docs/PROGRESS.md': '# 진행\n'})
    shop, api = pc.w + '/shop', pc.w + '/api'
    git(shop, 'add', '.')
    git(shop, 'commit', '-qm', 'a')
    git(shop, 'worktree', 'add', '-q', '-b', 'two', pc.w + '/shop-two')
    put(pc.w + '/shop-two/docs/none.md', '# 여기에는 있음\n')
    pc.talk(pc.w + '/shop-two', 2)
    pc.talk(pc.root + '/me', 3)
    put('%s/projects/%s/memory/MEMORY.md' % (pc.cfg, re.sub(r'[^A-Za-z0-9]', '-', shop)), '# 목록\n')
    put('%s/projects/%s/memory/a.md' % (pc.cfg, re.sub(r'[^A-Za-z0-9]', '-', shop)), '# a\n')
    v = pc.run()
    if isinstance(v, str):
        sys.exit(v)
    s = proj(v, 'shop')
    ok('L4', '같은 저장소의 작업 폴더는 한 프로젝트로 묶고, 집 폴더는 프로젝트로 세지 않음. 문제가 많은 곳부터', [p['name'] for p in v['projects']][2:] == ['calm'] and {p['name'] for p in v['projects']} == {'shop', 'api', 'calm'} and len(s['dirs']) == 2 and s['dir'] == shop and s['talks'] == 3, [(p['name'], p['dirs'], p['talks']) for p in v['projects']])
    ok('L5', '다른 작업 폴더에 있는 파일은 없는 것이 아님', [x['rule'] for x in s['items']] == ['state-in-rule'], s['items'])
    nx, now = {x['p']: x for x in s['next']}, {x['p']: x for x in s['now']}
    ok('L6', '지금 구조와 권하는 구조: 옮길 것은 표시하고, 상태 문서가 없으면 새로, 규칙·skill·결정 문서는 자리마다 한 줄. git이 무시하는 결과물과 제품 폴더의 문서는 넣지 않음', now['CLAUDE.md']['mark'] == 'out' and nx['docs/STATUS.md']['mark'] == 'new' and 'docs/STATUS.md' not in now and {'.claude/rules/', '.claude/skills/', 'docs/decisions/', 'README.md'} <= set(now) and set(now) <= set(nx) and nx['CLAUDE.md']['what'] == '지킬 것만' and not any(x['p'].startswith(('out/', 'kit/')) for x in s['now']), [s['now'], s['next']])
    a = proj(v, 'api')
    ok('L7', '같은 역할의 문서가 이미 있으면 새 이름을 만들지 않고 그 문서로', a['items'][0]['go']['p'] == 'docs/PROGRESS.md' and [x['mark'] for x in a['next'] if x['p'] == 'docs/PROGRESS.md'] == ['mod'] and not any(x['mark'] == 'new' for x in a['next']), a['next'])
    q = PC({'shop/CLAUDE.md': keep, 'shop/.claude/agents/qa.md': '---\nname: qa\ndescription: x\n---\n코드는 고치지 않는다.\n', 'shop/README.md': '# a\n'})
    g = proj(q.run(), 'shop')
    q.done()
    ok('L7b', '폴더 안의 한 파일을 고칠 때는 그 폴더 바로 아래에', [x['p'] for x in g['next']] == ['CLAUDE.md', '.claude/agents/', '.claude/agents/qa.md', 'README.md'] and [x['mark'] for x in g['now']] == ['', 'out', ''], [g['now'], g['next']])
    c = proj(v, 'calm')
    ok('L8', '찾은 것이 없으면 권하는 구조를 그리지 않음', c['items'] == [] and c['next'] == [] and c['now'], c)
    ok('L9', '메모리 수(목록 파일은 빼고)와 전체 공통', s['memory'] == 1 and v['common']['rules'] == 1 and v['common']['agents'] == 1 and [x['rule'] for x in v['common']['items']] == ['agent-open-tools'], v['common'])
    key = s['items'][0]['key']
    v = pc.run('--pick', key, 'take')
    ok('L10', '정한 것은 다음 검사에도 남고, 모르는 것은 거절', proj(pc.run(), 'shop')['items'][0]['pick'] == 'take' and isinstance(pc.run('--pick', 'state-in-rule|x', 'take'), str) and isinstance(pc.run('--pick', key, 'zzz'), str))
    s = proj(pc.run('--pick', key, 'keep'), 'shop')
    ok('L11', '그대로 두기로 하면 권하는 구조에서 빠지고, 되돌릴 수 있음', s['items'][0]['pick'] == 'keep' and s['next'] == [] and all(x['mark'] == '' for x in s['now']) and proj(pc.run('--pick', key, 'none'), 'shop')['next'], s)
    pc.run('--pick', key, 'keep')
    with open(shop + '/CLAUDE.md', 'a', encoding='utf8') as fh:
        fh.write('- 배송 화면도 끝났고 이제 환불 화면을 만든다\n')
    ok('L12', '글이 바뀌면 다시 물음', proj(pc.run(), 'shop')['items'][0]['pick'] is None)
    put(pc.root + '/docs.json', json.dumps(dict(format=1, skip=[shop + '/CLAUDE.md'])))
    ok('L13', '문서 목록에서 뺀 문서는 여기서도 보지 않음', not proj(pc.run(), 'shop')['items'])
    os.remove(pc.root + '/docs.json')
    st = os.stat(pc.root + '/layout.json').st_mode & 0o077
    put(pc.root + '/layout.json', '{깨짐')
    ok('L14', '저장 파일은 나만 읽고, 깨져도 멈추지 않음', st == 0 and isinstance(pc.run(), dict), st)
    one = 'state-in-rule|'
    put(pc.root + '/layout.json', json.dumps(dict(format=1, picks={one + 'a': 'wrong', one + 'b': 'wrong', one + 'c': 'wrong', one + 'd': 'take'})))
    v = pc.run()
    ok('L15', '이 PC에서 세 번, 절반 넘게 틀린 기준은 스스로 참고로 내려감', v['rules']['state-in-rule']['low'] and {x['sure'] for x in items(v, 'state-in-rule')} == {'참고'} and not proj(v, 'shop')['next'], v['rules']['state-in-rule'])
    put(pc.root + '/layout.json', json.dumps(dict(format=1, picks={**{one + x: 'wrong' for x in 'abc'}, **{one + x: 'take' for x in 'defg'}})))
    ok('L16', '맞은 것이 더 많으면 내려가지 않음', not pc.run()['rules']['state-in-rule']['low'])
    pc.done()
    pc = PC({'plain/CLAUDE.md': '- 기준은 `docs/none.md`의 둘째 절이다\n', 'plain/docs/guide.md': '# 안내\n'}, repo=False)
    p = proj(pc.run(), 'plain')
    ok('L17', 'git이 아닌 폴더도 봄', [x['rule'] for x in p['items']] == ['missing-ref'] and any(x['p'] == 'docs/guide.md' for x in p['now']), p)
    pc.done()
    pc = PC({'shop/README.md': '# a\n', 'api/CLAUDE.md': '## 지금 상태\n- 로그인은 끝났고 결제는 반쯤 했다\n- 다음은 주문 응답을 만든다\n'}, talks=3)
    v = pc.run()
    pc.done()
    pc = PC({'api/CLAUDE.md': '## 지금 상태\n- 로그인은 끝났고 결제는 반쯤 했다\n- 다음은 주문 응답을 만든다\n', 'api/docs/STATUS.md': '# a\n', 'api/docs/progress.md': '# b\n'})
    api = pc.w + '/api'
    n = proj(pc.run(), 'api')['next']
    ok('L17c', '상태 문서가 여럿이면 그중 하나로 옮기고, 새로 만든다고 하지 않음', [(x['p'], x['mark']) for x in n] == [('CLAUDE.md', 'mod'), ('docs/', ''), ('docs/STATUS.md', 'mod')], n)
    git(api, 'add', '.')
    git(api, 'commit', '-qm', 'a')
    git(pc.root, 'clone', '-q', api, pc.root + '/me/old')
    put(api + '/CLAUDE.md', '- 상태는 상태 문서에만 적는다 언제나\n')
    git(api, 'commit', '-qam', 'b')
    git(pc.root + '/me/old', 'fetch', '-q')
    pc.talk(pc.root + '/me/old', 1)
    old = proj(pc.run(), 'old')
    ok('L17d', '받아 온 기록에서 이미 바뀐 옛 문서로는 제안하지 않음', old and old['items'] == [], old)
    pc.done()
    ok('L17b', '새로 만들 CLAUDE.md는 맨 위에, 인용한 글에는 목록 기호가 없음', [x['p'] for x in proj(v, 'shop')['next']] == ['CLAUDE.md', 'README.md'] and [x['text'] for x in proj(v, 'api')['items'][0]['lines']][1].startswith('로그인'), v['projects'])
    pc = PC({})
    v = pc.run()
    ok('L18', '대화 기록이 없는 PC에서는 빈 결과', isinstance(v, dict) and v['projects'] == [] and v['common']['items'] == [], v)
    pc.done()
    ok('L19', '임시 폴더와 집 폴더는 프로젝트가 아님', not L.is_project('/private/tmp/x', '/Users') and not L.is_project('/a/me', '/a/me') and L.is_project('/a/me/w', '/a/me'))


if '--sources' in sys.argv:
    old = [r['id'] for r in RULES['rules'] if (datetime.date.today() - datetime.date.fromisoformat(r['source']['seen'])).days > 90]
    print('출처를 다시 확인할 기준: ' + ', '.join(old) if old else '기준의 출처를 모두 90일 안에 확인함')
    sys.exit(0)
table()
whole()
print('%d/%d 통과' % (sum(res), len(res)))
sys.exit(0 if all(res) else 1)
