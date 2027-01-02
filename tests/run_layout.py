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
import time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import habits as H
import meaning as N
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


FAKE = '''#!/usr/bin/env python3
import json, os, sys
d = os.path.dirname(os.path.abspath(__file__))
t = sys.stdin.read()
open(d + '/calls.txt', 'a').write('1\\n')
a = json.load(open(d + '/answer.json'))
if a == 'fail':
    sys.stderr.write('Not logged in\\n'); sys.exit(1)
if isinstance(a, dict):      # 글의 앞부분 → 그 줄의 번호. 뒤에 *를 붙이면 둘째 것
    rows = [json.loads(l) for l in t.split('\\n규칙:\\n', 1)[1].splitlines()]
    def num(x):
        hit = [r['id'] for r in rows if r['text'].startswith(x.rstrip('*'))]
        return hit[x.endswith('*')] if len(hit) > x.endswith('*') else x
    a = json.dumps({k: [dict(g, ids=[num(i) for i in g['ids']]) if isinstance(g, dict) and isinstance(g['ids'], list) else g for g in v] if isinstance(v, list) else v for k, v in a.items()}, ensure_ascii=False)
print(json.dumps(dict(result='답입니다 ' + a)))
'''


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

    def talk(self, d, n, old=False, say=True, at_first=None, **more):
        """대화 기록. say: 사람이 말했나(아니면 열기만 한 창), at_first: 다른 폴더에서 시작해 옮겨 온 대화"""
        at = datetime.datetime.fromisoformat(NOW.replace('Z', '+00:00')).timestamp() - (200 if old else 5) * 86400
        for i in range(n):
            f = '%s/projects/%s' % (self.cfg, re.sub(r'[^A-Za-z0-9]', '-', d))
            p = '%s/%d.jsonl' % (f, len(os.listdir(f)) if os.path.isdir(f) else 0)
            rows = [dict(type='attachment', cwd=at_first or d)] + [dict(dict(type='user', cwd=d, message=dict(role='user', content='결제 화면을 만들어 줘')), **more)] * say
            put(p, ''.join(json.dumps(r) + '\n' for r in rows))
            os.utime(p, (at, at))

    def work(self, day, d, cmds=(), calls=(), at=None, sdk=False, kind='general-purpose', copy=1, hour=3):
        """사람이 시킨 일 하나: 돌린 명령과 부른 agent. at: 그때 있던 폴더, copy: 이어서 연 대화에 같은 줄이 또 있음"""
        self.n = getattr(self, 'n', 0) + 1
        when = '%sT%02d:%02d:00.000Z' % (day, hour, self.n % 60)
        said = dict(type='user', timestamp=when, cwd=d, message=dict(role='user', content='다음 일을 해 줘 %d' % self.n), **(dict(promptSource='sdk', entrypoint='sdk-cli') if sdk else {}))
        use = lambda i, name, x: dict(type='assistant', timestamp=when, cwd=at or d, message=dict(role='assistant', content=[dict(type='tool_use', id='t%d-%d' % (self.n, i), name=name, input=x)]))
        rows = [said] + [use(i, 'Bash', dict(command=c)) for i, c in enumerate(cmds)] + [use(100 + i, 'Agent', dict(description=c['name'], prompt=c['text'], subagent_type=kind)) for i, c in enumerate(calls)]
        rows += [dict(type='progress', message=x['message']) for x in rows[1:]]      # 같은 것이 다른 종류의 줄에도 든다
        for i in range(copy):
            f = '%s/projects/%s/w%d-%d.jsonl' % (self.cfg, re.sub(r'[^A-Za-z0-9]', '-', d), self.n, i)
            put(f, ''.join(json.dumps(r) + '\n' for r in rows))
            os.utime(f, (datetime.datetime.fromisoformat(NOW.replace('Z', '+00:00')).timestamp() - 5 * 86400,) * 2)

    def ask(self, answer, *a):
        """계획을 보고 동의한 뒤 가짜 claude에 한 번 보낸다"""
        put(self.root + '/bin/answer.json', json.dumps(answer, ensure_ascii=False))
        put(self.root + '/bin/claude', FAKE)
        os.chmod(self.root + '/bin/claude', 0o755)
        plan = self.run('--plan-json', *a)
        return plan if isinstance(plan, str) else self.run('--run', '--yes', '--expect', plan['digest'], *a)

    def calls(self):
        f = self.root + '/bin/calls.txt'
        return len(open(f).read().split()) if os.path.exists(f) else 0

    def run(self, *a):
        p = subprocess.run([sys.executable, '-B', ROOT + '/layout.py', '--config', self.cfg, '--store', self.root + '/layout.json', '--docs', self.root + '/docs.json', '--until', NOW, *a], capture_output=True, text=True, env=dict(ENV, HOME=self.root + '/me', AD_CLAUDE=self.root + '/bin/claude'))
        return json.loads(p.stdout) if p.returncode == 0 else p.stderr

    def reads(self, *a):
        """한 번 부를 때 전체를 몇 번 읽나"""
        code = 'import sys, layout as L\nold, n = L.view, []\nL.view = lambda *a, **k: (n.append(1), old(*a, **k))[1]\nL.main(sys.argv[1:])\nprint(len(n), file=sys.stderr)'
        p = subprocess.run([sys.executable, '-B', '-c', code, '--config', self.cfg, '--store', self.root + '/layout.json', '--docs', self.root + '/docs.json', '--until', NOW, *a], capture_output=True, text=True, cwd=ROOT, env=dict(ENV, HOME=self.root + '/me'))
        return p.stderr.strip()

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
        for say in c.get('commit', ()):      # shop에서 커밋하고, side는 그 저장소의 다른 작업 폴더
            git(pc.w + '/shop', 'add', '-A')
            git(pc.w + '/shop', 'commit', '-qm', say, '--allow-empty')
        if 'side' in c:
            git(pc.w + '/shop', 'worktree', 'add', '-q', '-b', 'side', pc.w + '/side')
            for f, text in c['side'].items():
                put(pc.w + '/side/' + f, text)
        for w in c.get('works', ()):
            pc.work(w['day'], pc.w + '/' + w['p'], w.get('cmds', ()), w.get('calls', ()), sdk=w.get('sdk', False), kind=w.get('kind', 'general-purpose'))
        try:
            v = pc.ask(c['answer']) if 'answer' in c else pc.run()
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
    kept = open(pc.root + '/layout.json', encoding='utf8').read()
    n = pc.reads('--pick', key, 'take')
    ok('L55', '정한 것 하나를 저장할 때 전체를 한 번만 읽고, 거절할 때는 저장한 것을 바꾸지 않음', n == '1' and isinstance(pc.run('--pick', 'state-in-rule|x', 'take'), str) and isinstance(pc.run('--pick', key, 'zzz'), str) and open(pc.root + '/layout.json', encoding='utf8').read() == kept, n)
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
    pc = PC({'quiet/a.md': '# a\n', 'auto/a.md': '# a\n', 'moved/a.md': '# a\n', 'from/a.md': '# a\n', 'rest/CLAUDE.md': '# 쉼\n', 'plain/a.md': '# a\n', 'known/CLAUDE.md': '# 앎\n'}, talks=0)
    w = pc.w + '/'
    git(w + 'known', 'add', '.')
    git(w + 'known', 'commit', '-qm', 'a')
    git(w + 'known', 'worktree', 'add', '-q', '-b', 'two', w + 'known-two')
    shutil.rmtree(w + 'rest/.git')
    pc.talk(w + 'known', 1)
    pc.talk(w + 'quiet', 3, say=False)
    pc.talk(w + 'auto', 3, promptSource='sdk', entrypoint='sdk-cli')
    pc.talk(w + 'auto', 1, promptSource='sdk', entrypoint='claude-desktop', origin=dict(kind='human'))
    pc.talk(w + 'moved', 3, at_first=w + 'from')
    pc.talk(w + 'moved', 1, at_first=w + 'none')
    v = pc.run()
    pc.done()
    n = {p['name']: (p['talks'], [x['rule'] for x in p['items']]) for p in v['projects']}
    ok('L20', '대화 수는 사람이 말한 것만: 열기만 한 창과 프로그램이 띄운 것은 빼고, 데스크톱 앱에서 말한 것은 셈. 폴더를 옮긴 대화는 옮긴 곳에(시작한 폴더가 지워졌어도)', n == {'quiet': (0, []), 'auto': (1, []), 'moved': (4, ['no-guide']), 'from': (0, []), 'known': (1, [])}, n)
    ok('L21', '지침이 있는데 대화 기록이 없어 보지 않은 이웃 프로젝트를 말함(지침이 없는 폴더, 이미 본 저장소의 다른 작업 폴더는 말하지 않음)', v['unseen'] == ['rest'], v.get('unseen'))
    pc = PC({'one/CLAUDE.md': '# 하나\n', 'two/CLAUDE.md': '# 둘\n'}, repo=False)
    git(pc.w, 'init', '-q', '-b', 'main')
    v = pc.run()
    pc.done()
    ok('L21b', '위 폴더가 저장소여도 이미 본 프로젝트는 보지 않았다고 하지 않음', v['unseen'] == [] and len(v['projects']) == 2, v)
    hk = lambda *c: json.dumps(dict(hooks=dict(PreToolUse=[dict(matcher='Bash', hooks=[dict(type='command', command=x) for x in c])])))
    pc = PC({'shop/CLAUDE.md': keep, 'shop/.claude/settings.json': hk('a', 'b'), 'shop/.claude/hooks/a.sh': '# a\n', 'shop/.claude/settings.local.json': hk('c'), 'api/CLAUDE.md': keep.replace('짧게', '길게'), 'api/.claude/settings.json': '{깨짐', 'web/CLAUDE.md': keep.replace('짧게', '곱게'), 'web/.claude/settings.json': '{"hooks": {"Stop": [3, {"hooks": 1}]}}'})
    v = pc.run()
    pc.done()
    h = {p['name']: [(x['p'], x['what']) for x in p['now'] if '훅' in x['what']] for p in v['projects']} if isinstance(v, dict) else v
    ok('L22', '훅은 설정에 이어진 것을 셈. 설정이 깨졌거나 모양이 달라도 멈추지 않음', h == {'shop': [('.claude/settings.json', '훅 2개'), ('.claude/settings.local.json', '훅 1개')], 'api': [], 'web': []}, h)
    pc = PC({'shop/CLAUDE.md': '## 지금 상태\n- 옛 코드는 태그에 있고 새 코드는 없다\n- 기획은 끝났고 다음은 결제 화면이다\n- 다시 지을 때 지킬 것: 상태는 한 곳 / 먼저 재기 /\n  화면을 먼저 보기\n- 끝난 일을 다시 묻지 않는다\n'})
    x = items(pc.run(), 'state-in-rule')[0]
    pc.done()
    ok('L23', '상태 묶음에 섞인 규칙은 옮길 줄에서 빼고 몇 줄인지 말함', [l['n'] for l in x['lines']] == [1, 2, 3] and '3줄' in x['note'], x)
    rx, home = re.compile(next(r['run'] for r in RULES['rules'] if 'run' in r)), '/me'
    say = lambda c: [(d, n) for d, n, _ in H.runs(c, '/w/shop', rx, home)]
    want = {'cd app && npm run dist > log 2>&1; echo $?': [('/w/shop/app', 'npm run dist')], 'npm --prefix app run dist': [('/w/shop/app', 'npm run dist')], 'git -C ~/api push -u origin a': [('/me/api', 'git push')],
            'CI=1 timeout 60 python3 -B tests/a.py --x': [('/w/shop', '/w/shop/tests/a.py')], 'python3 ~/api/a.py': [('/me/api', '/me/api/a.py')], './tools/a.sh && npx -y vitest run': [('/w/shop', '/w/shop/tools/a.sh'), ('/w/shop', 'npx vitest')],
            'grep "npm test" a.md; echo npm test': [], 'node --check app/main.js': [], 'python3 -m pytest -q': [('/w/shop', 'pytest')], "python3 -c 'import a' tests/a.py": [], '# npm test\nls': [], 'cd $X && npm test': [], 'cd "$(pwd)/a b" && npm test; cd /w/api; npm test': [('/w/api', 'npm test')],
            'git commit -m "npm test; git push"': [('/w/shop', 'git commit')], 'git status && git log': [], 'for i in 1 2; do npm test; done': [('/w/shop', 'npm test')], "it's 'broken": []}
    bad = {c: say(c) for c, w in want.items() if say(c) != w}
    ok('L24', '명령 읽기: 폴더를 옮기거나 지정한 것은 그 폴더로, 글 속의 명령·읽기만 한 것·모르는 폴더는 세지 않음', not bad, bad)
    days = ['2026-12-0%d' % i for i in range(1, 6)]
    cmds = ['python3 tests/unit.py', 'bash tools/pack.sh', 'git push', 'gh pr create']
    pc = PC({'shop/CLAUDE.md': keep, 'shop/tests/unit.py': '1\n', 'shop/tools/pack.sh': '1\n', 'api/CLAUDE.md': keep.replace('짧게', '길게'), 'api/docs/ship.md': '# 올리기\n1. tests/unit.py\n2. tools/pack.sh\n'})
    shop, api, gone = pc.w + '/shop', pc.w + '/api', pc.w + '/shop-1.2'
    pc.work(days[0], api, ['cd ../shop && ' + ' && '.join(cmds)], copy=3)
    pc.work(days[1], api, ['cd %s' % shop, 'git -C %s worktree add -b two ../shop-1.2 main' % shop] + ['cd %s && %s' % (gone, c) for c in cmds])
    for d in days[2:4]:
        pc.work(d, shop, cmds)
    four = [proj(pc.run(), n)['items'] for n in ('shop', 'api')]
    pc.work(days[4], shop, cmds)
    v = pc.run()
    x = (proj(v, 'shop')['items'] or [{}])[0]
    ok('L25', '되풀이한 절차: 창을 연 곳이 아니라 돌린 곳에 세고, 지금은 지운 작업 폴더의 것도 그 저장소에, 이어서 연 대화의 복사본은 한 번만', four == [[], []] and x.get('rule') == 'repeat-steps' and '5일 동안 5번' in x['note'] and x['lines'][0]['text'] == 'tests/unit.py → tools/pack.sh → git push → gh pr create' and not proj(v, 'api')['items'], [four, v['projects']])
    ok('L26', '권하는 구조에 새 skill 자리가 생기고, 지금 문서에는 옮김 표시가 없음', [(r['p'], r['mark']) for r in proj(v, 'shop')['next']] == [('CLAUDE.md', ''), ('.claude/skills/', 'new')] and {r['mark'] for r in proj(v, 'shop')['now']} == {''}, proj(v, 'shop'))
    pc.work('2026-12-06', shop, cmds + ['git tag v1'])
    pc.run('--pick', x['key'], 'keep')
    y = proj(pc.run(), 'shop')['items'][0]
    ok('L27', '한 번 더 되풀이해도 정한 것이 남음', y['pick'] == 'keep' and '6번' in y['note'], y)
    shutil.rmtree(pc.cfg + '/projects/' + re.sub(r'[^A-Za-z0-9]', '-', api))
    put(shop + '/docs/ship.md', '# 올리기\n1. `tests/unit.py`\n2. `tools/pack.sh`\n')
    z = proj(pc.run('--pick', x['key'], 'none'), 'shop')['items'][0]
    ok('L28', '단추를 누를 때는 대화 기록을 다시 읽지 않고 지난번에 찾은 것을 씀', '6번' in z['note'] and z['pick'] is None, z)
    st = json.load(open(pc.root + '/layout.json'))
    put(pc.root + '/layout.json', json.dumps(dict(st, habits=dict(version=1, found=3))))
    ok('L28b', '적어 둔 것이 깨졌거나 기준표가 바뀌었으면 다시 읽음', '5번' not in str(z) and isinstance(pc.run('--pick', x['key'], 'none'), str), z)
    pc.work(days[0], shop, cmds)
    pc.work(days[1], shop, cmds)
    w = proj(pc.run(), 'shop')['items'][0]
    ok('L29', '차례가 다른 문서에 적혀 있으면 그 문서를 말함', '차례가 docs/ship.md에 적혀 있음' in w['note'], w)
    pc.done()
    role = next(c for c in CASES if c['rule'] == 'repeat-role' and c['hit'] is True)['works'][0]['calls'][0]['text']
    pc = PC({'shop/CLAUDE.md': '## 지금 상태\n- 로그인은 끝났고 결제는 반쯤 했다\n- 다음은 주문 응답을 만든다\n', 'shop/.claude/skills/a/SKILL.md': '---\nname: a\ndescription: x\n---\n- 가\n', 'api/CLAUDE.md': keep})
    for i, d in enumerate(days[:3]):
        pc.work(d, pc.w + '/api', calls=[dict(name='%d회차 화면 후기 %s' % (i + 1, k), text=role + ' 대상: ~/w/shop/docs') for k in 'AB'] + [dict(name='옛 것 검토', text='%s 대상: %s/none/a.py' % (role[::-1], pc.w))])
    v = pc.run()
    x = [x for x in proj(v, 'shop')['items'] if x['rule'] == 'repeat-role']
    ok('L30', '되풀이한 역할: 시킨 글이 말한 프로젝트에 세고, 이제 없는 프로젝트의 일은 세지 않음', len(x) == 1 and '화면 후기: 시킨 일 3번에서 6번 부름' in x[0]['note'] and not proj(v, 'api')['items'], v['projects'])
    ok('L31', '설명이 긴 만큼 글자 수를 말함', x and '약 %s자' % format(int(round(len(role) + 16, -1)), ',') in x[0]['note'], [x, len(role) + 16])
    pc.done()
    pc = PC({'shop/CLAUDE.md': keep})
    for d, name in zip(days, ('기준 대조 검증', '빠진 줄 찾기', '화면 글 확인')):      # 이름이 저마다 달라 묶음 이름이 '기준 대조 검증 등'
        pc.work(d, pc.w + '/shop', calls=[dict(name=name, text=role)])
    x = [x for x in items(pc.run()) if x['rule'] == 'repeat-role']
    put(pc.w + '/shop/.claude/agents/check.md', '---\nname: check\ndescription: 기준 대조 검증을 맡는다\n---\n- 본 것만 적는다\n')
    y = [x for x in items(pc.run()) if x['rule'] == 'repeat-role']
    ok('L50', '되풀이한 역할: 그 일을 맡은 agent를 만들면 묶음 이름 끝의 "등" 때문에 다시 권하지 않음', len(x) == 1 and x[0]['note'].startswith('기준 대조 검증 등: ') and not y, [x, y])
    pc.done()
    got = []
    for first, desc in (('조사', '이미 조사한 자료를 표로 옮겨 적는다'), ('신호 등', '신호 처리 코드를 고친다')):
        pc = PC({'shop/CLAUDE.md': keep, 'shop/.claude/agents/other.md': '---\nname: other\ndescription: %s\n---\n- 본 것만 적는다\n' % desc})
        for d, name in zip(days, (first, '색 고르기', '빠진 줄 찾기') if first == '조사' else (first,) * 3):
            pc.work(d, pc.w + '/shop', calls=[dict(name=name, text=role)])
        got.append([x['note'].split(':')[0] for x in items(pc.run()) if x['rule'] == 'repeat-role'])
        pc.done()
    ok('L52', '되풀이한 역할: "등"을 떼면 한 낱말만 남는 이름은 떼지 않음. 그 낱말이 우연히 든 다른 agent 때문에 권하는 것이 사라지지 않음', got == [['조사 등'], ['신호 등']], got)
    pc = PC({'shop/CLAUDE.md': '# shop\n\n1. `docs/spec.md` — 무엇을 만드나\n   눌러 보는 그림\n\n## 지금 상태\n- 결제 화면을 만드는 중이고 주문은 끝났다\n- 다음은 배송 화면을 만든다\n\n## 규칙\n- 답은 짧게 쓴다 언제나 그렇게 한다(10/21에 실제로 그랬다)\n- 바꾼 뒤에는 `npm test`\n- 색은 토큰만 쓴다 언제나\n\n## 함정\n- 숨긴 창은 그려지지 않는다\n', 'shop/docs/spec.md': '# 1\n',
             'api/CLAUDE.md': '- 답은 길게 쓴다 언제나 그렇게 한다\n- 바꾼 뒤에는 `make test`\n- 색은 토큰만 쓴다 늘\n'})
    v = pc.run()
    pc.done()
    r = [(x['name'], x['now'], x['to']) for x in (proj(v, 'shop')['inside'] or [dict(rows=[])])[0]['rows']]
    ok('L51', '지난 일이 섞인 규칙: 짧은 까닭은 규칙 옆에 남기고 날짜와 경위만 옮기라고 함', '까닭은 남기' in v['rules']['history-in-rule']['to'] and not any('까닭' in y['go']['what'] for y in items(v, 'history-in-rule')) and items(v, 'history-in-rule'), v['rules']['history-in-rule'])
    ok('L32', '문서 안 구조: 섞인 줄이 있는 문서만, 있는 줄을 네 칸에 나누고 옮길 줄은 뺌', r == [('정본 문서', '3~4', '그대로'), ('확인 명령', '12', '없는 명령은 빼기'), ('지킬 규칙', '11, 13', '한곳에 모으기 · 지난 일은 이력 문서로'), ('자주 틀리는 것', '16', '그대로')] and proj(v, 'api')['inside'] == [], r)
    q = PC({'shop/CLAUDE.md': '## 지금 상태\n- 결제 화면을 만드는 중이고 주문은 끝났다\n- 다음은 배송 화면을 만든다\n', 'shop/.claude/rules/b.md': '## 진행 상황\n- 로그인은 끝났고 결제는 반쯤 했다\n- 다음은 주문 응답을 만든다\n'})
    n = proj(q.run(), 'shop')['next']
    q.done()
    ok('L33', '새 문서 하나로 여러 제안이 가도 새로 만드는 것으로 표시', [x['mark'] for x in n if x['p'] == 'docs/STATUS.md'] == ['new'], n)
    pc = PC({**{k: v for k, v in next(c for c in CASES if c['rule'] == 'same-meaning')['files'].items()}, '~/CLAUDE.md': '- 메일은 a.kim@example.com 으로만 보낸다\n- 답은 짧게 쓴다 언제나 그렇게\n', 'web/CLAUDE.md': '- 시험은 만들기 전에 적어 둔다 언제나\n'})
    p = pc.run('--plan-json')
    ok('L34', '계획: 보낼 줄 수와 글 그대로. 프로젝트 이름, 경로, 메일은 없고 claude를 부르지 않음', p['n'] == 7 and p['files'] == 4 and not re.search(r'shop|api|web|a\.kim|%s' % re.escape(pc.root), p['text']) and '"where": "모든 프로젝트"' in p['text'] and {x['name']: x['n'] for x in p['projects']} == {'shop': 2, 'api': 2, 'web': 1} and p['common'] == 2 and pc.calls() == 0, p)
    no = pc.run('--run', '--yes', '--expect', p['digest'])
    pc.ask('fail')      # 이제 claude가 있음
    n0 = pc.calls()
    e = [pc.run('--run'), pc.run('--run', '--yes'), pc.run('--run', '--yes', '--expect', 'x')]
    ans = dict(same=[dict(ids=['시험을 먼저 쓰고', '실패하는 시험부터'], say='시험을 먼저 쓴다', why='같은 말'), dict(ids=['시험을 먼저 쓰고', '시험은 만들기'], say='x', why='이미 든 줄'), '이상한 값', dict(ids='글')], clash=3)
    ok('L35', '동의 없이는, 계획과 다르면, claude가 없으면 보내지 않음', n0 == 1 and 'claude 파일이 없습니다' in no and 'claude 파일이 없습니다' in p['claude_error'] and '계획(--plan-json)' in e[0] and '계획(--plan-json)' in e[1] and '바뀌어 보내지' in e[2] and pc.calls() == n0 and p['claude'] is None, [no, e, p.get('claude_error')])
    ok('L36', '실패하거나 못 읽는 답이면 까닭을 말하고 본 것으로 치지 않음', 'Not logged in' in str(pc.ask('fail')) and '읽지 못' in str(pc.ask('글뿐')) and pc.run()['ai']['at'] is None and pc.run()['ai']['new'] == 7)
    n = pc.calls()
    v = pc.ask(ans)
    x = items(v, 'same-meaning')
    ok('L37', '한 번만 보내고, 뜻이 같은 줄은 어느 문서 몇 번째 줄인지와 합친 글을 함께 전체 공통에. 한 줄은 한 묶음에만', pc.calls() == n + 1 and len(x) == 1 and v['common']['items'] == x and [(l['at'], l['n']) for l in x[0]['lines']] == [(pc.w + '/api/CLAUDE.md', 1), (pc.w + '/shop/CLAUDE.md', 1)] and x[0]['paths'] == [pc.w + '/api/CLAUDE.md', pc.w + '/shop/CLAUDE.md'] and x[0]['say'] == '시험을 먼저 쓴다' and 'api, shop' in x[0]['note'] and v['ai']['new'] == 0 and v['ai']['at'], [x, v['ai']])
    put(pc.w + '/shop/CLAUDE.md', '# shop\n\n- 새로 더한 규칙은 이것이다\n- 시험을 먼저 쓰고 일부러 깨뜨려 본다\n- 색은 토큰만 쓴다 언제나\n')
    v = pc.run('--pick', x[0]['key'], 'take')
    y = items(v, 'same-meaning')
    ok('L38', '다시 묻지 않고 지난 답을 씀: 줄이 옮겨 가면 따라가고, 새 규칙이 몇 줄인지 말함', len(y) == 1 and y[0]['pick'] == 'take' and [l['n'] for l in y[0]['lines']] == [1, 4] and v['ai']['new'] == 1 and pc.calls() == n + 1, [y, v['ai']])
    put(pc.w + '/shop/CLAUDE.md', '- 시험은 나중에 써도 된다 이제는\n')
    ok('L39', '원문이 바뀌어 한 줄만 남으면 사라짐', not items(pc.run(), 'same-meaning'))
    p = pc.run('--plan-json', '--exclude', 'shop')
    ok('L40', '뺀 프로젝트의 규칙은 보내지 않음', p['n'] == 5 and '나중에' not in p['text'] and {x['name'] for x in p['projects']} == {'shop', 'api', 'web'}, p)
    pc.ask(dict(same=[]), '--exclude', 'shop')
    big = [dict(path='/a', n=i, text='가' * 400, project='p' if i % 2 else '') for i in range(400)]
    got, left = N.pick(big)
    ok('L42', '너무 많으면 전역부터 상한까지만 보내고 몇 줄을 못 보내는지 말함', 100 < len(got) < 200 and len(got) + left == 400 and all(x['project'] == '' for x in got) and len(N.prompt(got)) < 80000, [len(got), left])
    two = PC({'shop/CLAUDE.md': '- 시험을 먼저 쓰고 일부러 깨뜨려 본다\n- 배포는 금요일에 하지 않고 월요일에 한다\n', 'shop/.claude/rules/a.md': '- 실패하는 시험부터 만들고 고친 줄을 되돌려 확인한다\n', 'api/CLAUDE.md': '- 배포는 금요일에 하지 않고 월요일에 한다\n'})
    v = two.ask(dict(same=[dict(ids=['시험을 먼저 쓰고', '실패하는 시험부터'], say='x', why='y')]))
    both = [x for x in v['common']['items'] if x['rule'] == 'same-in-projects']
    ok('L43', '한 프로젝트 안의 것은 그 프로젝트에서 말함. 여러 프로젝트에 똑같은 것은 문서를 모두 앎(사본을 남기려고)', [x['rule'] for x in proj(v, 'shop')['items']] == ['same-meaning'] and len(both) == 1 and sorted(both[0]['paths']) == [two.w + '/api/CLAUDE.md', two.w + '/shop/CLAUDE.md'], [both, v['projects']])
    two.done()
    one = '- 배포는 금요일에 하지 않고 월요일에 한다\n'
    for i, (say, hit) in enumerate([('Orca writes this file and bot.json; edits to them are replaced.\n', False), ('<!-- Code generated by tool. DO NOT EDIT. -->\n', False), ('이 파일은 도구가 자동으로 만듭니다. 직접 고치지 마세요.\n', False),
                                    ('This rule applies to this file only.\n', True), ('- 자동 생성된 파일은 직접 고치지 않는다\n', True), ('- Generated files: DO NOT EDIT\n', True), ('이 파일은 자동으로 만든 것이 아니다.\n', True)]):
        x = PC({'shop/CLAUDE.md': say + one, 'api/CLAUDE.md': say + one})
        got = items(x.run(), 'same-in-projects')
        ok('L56.%d' % i, '프로그램이 쓴다고 스스로 적은 문서는 옮기라고 하지 않음. 그 말이 규칙이거나 아니라고 하면 봄: %s' % say.strip()[:30], bool([g for g in got if '배포는' in g['lines'][0]['text']]) == hit, got)
        x.done()
    own, past = 'Orca writes this file; edits are replaced.\n', '- 결제 시험은 먼저 쓴다(2026-11-03에 세 번 틀려서 더함)\n- 자세한 순서는 `docs/none.md`를 먼저 읽고 따른다\n'
    x, y = PC({'shop/CLAUDE.md': own + past + one}), PC({'shop/CLAUDE.md': past + one})
    a, b = x.run(), y.run()
    ok('L59', '프로그램이 쓰는 문서는 다른 제안도 하지 않고, 뜻을 보려고 Claude에게 보내지도 않음. 구조에는 그대로 보임', not items(a) and {'missing-ref', 'history-in-rule'} <= {i['rule'] for i in items(b)} and a['ai']['lines'] == 0 < b['ai']['lines'] and len(proj(a, 'shop')['now']) == len(proj(b, 'shop')['now']) > 0, [items(a), items(b), a['ai'], b['ai']])
    x.done()
    y.done()
    x = PC({'shop/CLAUDE.md': one, 'api/CLAUDE.md': one, 'web/CLAUDE.md': '- 다른 규칙 하나를 여기에 길게 적어 둔다\n'})

    def start(name, text, n, day=1, event='SessionStart'):
        d = x.w + '/' + name
        f = '%s/projects/%s/s%d.jsonl' % (x.cfg, re.sub(r'[^A-Za-z0-9]', '-', d), n)
        put(f, ''.join(json.dumps(r, ensure_ascii=n % 2 == 0) + '\n' for r in [dict(type='attachment', cwd=d, attachment=dict(type='hook_additional_context', hookEvent=event, content=[text])), dict(type='user', cwd=d, message=dict(role='user', content='화면을 고쳐 줘'))]))
        at = datetime.datetime.fromisoformat(NOW.replace('Z', '+00:00')).timestamp() - day * 86400
        os.utime(f, (at, at))
    look = lambda: items(x.run(), 'same-in-projects')[0]
    start('shop', '# 공통\n' + one, 2, day=2, event='UserPromptSubmit')
    start('web', '# 공통\n' + one, 2)
    g0 = look()
    start('shop', '# 공통\n' + one, 3)
    g1 = look()
    start('shop', '# 공통\n- 배포는 금요일에 하지 않고 월요일에 한다는 말은 옛 규칙이다\n', 4, day=0)
    g2 = look()
    ok('L57', '세션을 시작할 때 훅이 같은 규칙을 넣은 기록이 있으면, 모으기 대신 사본 지우기를 권하고 어느 프로젝트인지 말함', '사본' in g1.get('to', '') and 'shop' in g1['why'] and 'api' not in g1['why'] and g1['key'] == g0['key'], g1)
    ok('L58', '다른 때의 훅, 다른 프로젝트의 기록, 이제는 넣지 않는 옛 기록은 근거로 삼지 않음', 'to' not in g0 and 'to' not in g2, [g0, g2])
    x.done()
    rows = [dict(id='r%d' % i, path='/%d' % i, n=1, text=t, project='') for i, t in ((1, '시험을 먼저 쓰고 일부러 깨뜨려 본다'), (12, '실패하는 시험부터 만든다'))]
    g = N.read(json.dumps(dict(same=[dict(ids=['r1', 'r12'], say='r1과 같다', why='r12의 만들기는 남긴다. r99, bar1, r1x는 그대로')])), rows)[0]
    ok('L44', '답 속의 줄 번호는 사람이 알아볼 규칙 글로 바꿈. 보내지 않은 번호와 다른 낱말은 그대로', g['say'] == '“시험을 먼저 쓰고 일부러…”과 같다' and g['why'] == '“실패하는 시험부터 만든다”의 만들기는 남긴다. r99, bar1, r1x는 그대로', g)
    ok('L41', '뺀 규칙은 아직 보지 않은 것으로 셈', pc.run()['ai']['new'] == 1, pc.run()['ai'])
    pc.done()
    A, B, C, T = '- 시험을 먼저 쓰고 일부러 깨뜨려 본다\n', '- 실패하는 시험부터 만들고 고친 줄을 되돌려 확인한다\n', '- 시험은 만들기 전에 적어 둔다 언제나\n', '---\npaths:\n  - "src/**"\n---\n'
    ids = ['시험을 먼저 쓰고', '실패하는 시험부터', '시험은 만들기']

    def weigh(files, n):
        pc = PC(files)
        x = items(pc.ask(dict(same=[dict(ids=ids[:n], say='시험을 먼저 쓴다', why='같은 말')])), 'same-meaning')
        pc.done()
        return x[0]
    got = [weigh(f, n) for f, n in (({'shop/CLAUDE.md': A, 'api/CLAUDE.md': B}, 2), ({'shop/CLAUDE.md': A, 'api/CLAUDE.md': B, 'web/CLAUDE.md': C}, 3), ({'~/CLAUDE.md': A, 'shop/CLAUDE.md': B}, 2), ({'shop/CLAUDE.md': A, 'shop/.claude/rules/a.md': B}, 2),
                                       ({'shop/CLAUDE.md': A, 'shop/.claude/rules/a.md': T + B}, 2), ({'~/CLAUDE.md': A, 'shop/.claude/rules/a.md': T + B}, 2), ({'shop/CLAUDE.md': A, 'shop/.claude/rules/a.md': B, 'api/CLAUDE.md': C}, 3), ({'shop/CLAUDE.md': A, 'shop/.claude/rules/a.md': T + B, 'api/CLAUDE.md': C}, 3))]
    ok('L48', '뜻이 같은 규칙은 함께 읽는 문서 두 곳이나 세 프로젝트 이상일 때만 권장. 두 프로젝트, 필요할 때만 읽는 문서는 참고', [x['sure'] for x in got] == ['참고', '권장', '권장', '권장', '참고', '참고', '권장', '참고'], [(x['sure'], x['note']) for x in got])
    ok('L49', '참고로 둔 까닭을 말함', '두 프로젝트에만' in got[0]['note'] and all('일부러 두 번' in got[i]['note'] for i in (4, 5)) and not any(w in got[i]['note'] for i in (1, 2, 3, 6) for w in ('일부러', '에만')), [x['note'] for x in got])
    hook = json.dumps(dict(hooks=dict(UserPromptSubmit=[dict(hooks=[dict(type='command', command='node "$CLAUDE_PROJECT_DIR/hooks/pre.js"'), dict(type='command', command='grep -A9 규칙 docs/plan.md')])])))
    pc = PC({'shop/CLAUDE.md': '# shop\n\n## 작업 방식\n- 색은 토큰만 쓴다 언제나\n\n## 확인 명령\n- 시험: `npm test`\n', 'shop/.claude/settings.json': hook, 'shop/docs/plan.md': '# 계획\n', 'shop/docs/a.md': '# a\n', 'shop/docs/b.md': '# b\n', 'shop/docs/c.md': '# c\n', 'shop/.claude/rules/web.md': '- 화면은 넓게 쓴다 언제나\n',
             'shop/hooks/pre.js': "// CLAUDE.md의 확인 명령: read('docs/a.md') ## 확인 명령\nconst read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');\nconst m = /##\\s*작업 방식\\s*\\n/.exec(read('CLAUDE.md'));\n",
             'shop/tests/rules.test.ts': "for (const f of ['CLAUDE.md', 'README.md']) {\n  const text = readFileSync(join(ROOT, f), 'utf8');\n}\n",
             'shop/tools/check.py': 'RULE = ROOT / ".claude/rules/web.md"\nPLAN = ROOT / "docs/a.md"\n\ndef go():\n    return RULE.read_text(), PLAN.exists()\n',
             'shop/tools/no.py': "print('docs/b.md를 보세요')\nopen('docs/b.md', 'w').write('x')\nopen(os.path.join(tmp, 'CLAUDE.md')).read()\nopen(os.path.join(HOME, '.claude', 'CLAUDE.md')).read()\nos.path.isfile('docs/b.md')\nd = seen[os.path.join(A, 'CLAUDE.md')]; open(d)\nput('x', \"read('docs/b.md')\")\n",
             'shop/tools/list.ts': "const ALL = tracked.filter((f) => f === '.claude/rules/web.md');\nconst n = 1;\nfor (const f of ALL) {\n  expect(readFileSync(join(ROOT, f), 'utf8')).toBe(n);\n}\n", 'shop/tools/start.py': 'S = ROOT / "docs" / "c.md"\nif S.exists():\n    for line in S.read_text().splitlines():\n        print(line)\n',
             'shop/dist/big.js': "read('docs/b.md');\n" + 'x' * 400001,
             'shop/tools/join.py': "x = open(os.path.join(ROOT, 'docs', 'c.md')).read()\n", 'api/CLAUDE.md': '- 응답은 표로 정리해 보여 준다\n'})
    v = pc.run()
    got = [(r['doc'], r['by'], r['n'], r['kind'], r['heads']) for r in proj(v, 'shop')['readers']]
    ok('L45', '문서를 읽는 코드: 훅, 시험, 도구가 몇 번째 줄에서 읽고 어떤 제목을 찾는지', got == [('docs/plan.md', '.claude/settings.json', 0, 'hook', []), ('CLAUDE.md', 'hooks/pre.js', 3, 'hook', ['작업 방식']), ('.claude/rules/web.md', 'tools/check.py', 1, 'code', []), ('docs/c.md', 'tools/join.py', 1, 'code', []), ('.claude/rules/web.md', 'tools/list.ts', 1, 'code', []), ('docs/c.md', 'tools/start.py', 1, 'code', []), ('CLAUDE.md', 'tests/rules.test.ts', 1, 'test', [])], got)
    ok('L46', '주석, 안내 글, 쓰기, 있는지만 보는 것, 다른 폴더의 같은 이름은 아님', not [g for g in got if g[1] == 'tools/no.py' or g[0] in ('docs/a.md', 'docs/b.md')] and proj(v, 'api')['readers'] == [], got)
    ok('L47', '문서의 절대 경로도 함께(걸친 제안과 맞대려고). 제안의 수는 늘지 않음', all(r['path'] == pc.w + '/shop/' + r['doc'] for r in proj(v, 'shop')['readers']) and not [x for x in proj(v, 'shop')['items'] if 'read' in x['rule']], v)
    pc.done()
    pr = '# 상태\n\n- PR #12 올림. 사람의 병합 대기\n- PR #13은 병합 대기\n- PR #12는 병합 대기였다가 끝남\n'
    pc = PC({'shop/CLAUDE.md': '- 이력은 `docs/old/log.md`에 적는다 언제나\n- 상태는 `docs/STATUS.md`에 있다 언제나\n- 없는 것은 `docs/none.md`에 적는다 언제나\n', 'shop/docs/STATUS.md': pr, 'shop/.gitignore': 'docs/old\n', 'shop/.claude/settings.json': json.dumps(dict(hooks=dict(Stop=[dict(hooks=[dict(type='command', command='node hooks/pre.js')])]))), 'shop/hooks/pre.js': "read('docs/gone.md');\nread('docs/made.md');\n", 'shop/docs/gone.md': '# 옛것\n', 'api/CLAUDE.md': '- 응답은 표로 정리해 보여 준다\n'})
    d = pc.w + '/shop'
    git(d, 'add', '-A'); git(d, 'commit', '-qm', '결제 화면 (#12)'); git(d, 'rm', '-q', 'docs/gone.md'); git(d, 'commit', '-qm', '정리. #13은 나중에')
    with open(d + '/.gitignore', 'a', encoding='utf8') as fh:
        fh.write('docs/made.md\n')
    git(d, 'worktree', 'add', '-q', '-b', 'side', pc.w + '/side')
    v0 = pc.run()
    put(pc.w + '/side/docs/old/log.md', '# 이력\n')
    v = pc.run()
    one, mp, hk = items(v, 'lone-copy'), items(v, 'merged-pr'), items(v, 'hook-missing-doc')
    ok('L50', '하나뿐인 사본: 규칙이 가리키는 문서가 git에 없고 다른 작업 폴더에만 있을 때만. 어느 폴더인지 말함', not items(v0, 'lone-copy') and len(one) == 1 and [l['n'] for l in one[0]['lines']] == [1] and pc.w + '/side' in one[0]['note'], [items(v0, 'lone-copy'), one])
    ok('L51', '병합된 PR을 대기로 적음: git에 병합 기록이 있는 번호만. 글 속의 번호와 지난 말은 아님', len(mp) == 1 and [l['n'] for l in mp[0]['lines']] == [3] and mp[0]['path'] == d + '/docs/STATUS.md', mp)
    ok('L52', '훅이 읽는 없는 문서: 지운 날을 말하고, git이 무시하는 것(돌 때 만드는 것)은 뺌', len(hk) == 1 and [(l['at'], l['n']) for l in hk[0]['lines']] == [(d + '/hooks/pre.js', 1)] and 'docs/gone.md' in hk[0]['note'] and '지움' in hk[0]['note'] and re.search(r'20\d\d-\d\d-\d\d에 지웠는데 훅은', hk[0]['cause']) and hk[0]['sure'] == '확실', hk)
    ok('L53', '문서 관리가 모르는 문서는 사본을 남길 것으로 넘기지 않음(넘기면 정리가 멈춘다)', all(x['paths'] == [] for x in mp + hk) and one[0]['paths'] == [d + '/CLAUDE.md'], [mp, hk, one])
    pc.done()
    bad = 'ROW = re.compile(r"^- (\\d+-)+(\\d+-?)+x$")\nSLOW = re.compile(r"^- \\d(.*)(.*)(.*)(.*)(.*)(.*)z$")\nDOC = ROOT / "docs/STATUS.md"\nt = DOC.read_text()\n'
    pc = PC({'shop/docs/STATUS.md': '# 상태\n' + '- 2026-12-10 ' % () + 'a' * 3000 + '\n', 'shop/tools/slow.py': bad})
    t0 = time.time(); v = pc.run()
    ok('L54', '끝나지 않는 식을 만나도 오래 기다리지 않고 나머지를 봄', isinstance(v, dict) and time.time() - t0 < 15 and not items(v, 'half-read'), [time.time() - t0, v])
    pc.done()
    ok('L19', '임시 폴더와 집 폴더는 프로젝트가 아님', not L.is_project('/private/tmp/x', '/Users') and not L.is_project('/a/me', '/a/me') and L.is_project('/a/me/w', '/a/me'))


def cards():
    """개선안 카드(0.26.0): 차례, 근거, 맞은 비율, 고쳐졌는지 다시 보기"""
    G = [g['id'] for g in RULES.get('groups', [])]
    ok('L60', '기준마다 무슨 일이 생기는지의 묶음과, 고쳤는지 어떻게 아는지가 적혀 있음', len(G) == 6 and all(r.get('group') in G and r.get('check') for r in RULES['rules']) and {r['group'] for r in RULES['rules']} == set(G), [r['id'] for r in RULES['rules'] if r.get('group') not in G or not r.get('check')])
    bad, mess = '- 자세한 순서는 `docs/none.md`를 먼저 읽고 따른다\n', '## 현재 상태\n- 로그인 화면은 끝났다\n- 지금 결제 화면을 만든다\n'
    x = PC({'api/CLAUDE.md': bad, 'shop/CLAUDE.md': mess + bad, 'web/CLAUDE.md': mess, 'web/src/a.js': '1\n', 'zoo/CLAUDE.md': '# 규칙\n- 화면 글은 짧게 쓴다\n'})
    for day in ('2026-12-20', '2026-12-21', '2026-12-21', '2026-11-20'):
        x.work(day, x.w + '/shop')
    x.work('2026-12-20', x.w + '/web')
    for day in ('2026-12-22', '2026-12-23', '2026-12-24'):
        x.work(day, x.w + '/api')
    v = x.run()
    name = {p['key']: p['name'] for p in v['projects']}
    got = [(name[k], i.split('|')[0]) for k, i in v['order']]
    ok('L61', '차례: 생기는 일의 묶음이 먼저, 같은 묶음에서는 최근 30일에 쓴 날이 많은 프로젝트가 먼저. 프로젝트와 그 안의 제안도 같은 차례',
       got == [('api', 'missing-ref'), ('shop', 'missing-ref'), ('shop', 'state-in-rule'), ('web', 'state-in-rule')] and [proj(v, n)['used'] for n in ('shop', 'web', 'api', 'zoo')] == [2, 1, 3, 0] and [p['name'] for p in v['projects']] == ['api', 'shop', 'web', 'zoo'] and [i['rule'] for i in proj(v, 'shop')['items']] == ['missing-ref', 'state-in-rule'], [got, [(p['name'], p['used']) for p in v['projects']]])
    key = lambda v, n, r: next(i['key'] for i in proj(v, n)['items'] if i['rule'] == r)
    k = key(v, 'shop', 'missing-ref')
    v = x.run('--pick', k, 'keep')
    ok('L62', '그대로 두거나 틀림인 것은 차례에서 빠짐', ['shop', 'missing-ref'] not in [[name[a], b.split('|')[0]] for a, b in v['order']] and len(v['order']) == 3, v['order'])
    # 담기만 한 것은 맞은 것으로 세지 않는다. 고친 것이 확인되면 센다
    v = x.run('--pick', k, 'take')
    r0 = v['rules']['missing-ref']
    put(x.w + '/shop/CLAUDE.md', mess)
    v = x.run()
    r1, sh = v['rules']['missing-ref'], proj(v, 'shop')
    ok('L63', '담은 것을 고치면 다음 검사에서 고쳐짐으로 바뀌고, 그때 맞은 것으로 셈. 담기만 한 것은 세지 않음', (r0['right'], r0['wrong'], r1['right'], r1['wrong']) == (0, 0, 1, 0) and [(f['rule'], f['path']) for f in sh['fixed']] == [('missing-ref', x.w + '/shop/CLAUDE.md')] and not items(v, 'missing-ref')[1:] and proj(v, 'shop')['items'][0]['rule'] == 'state-in-rule', [r0, r1, sh['fixed']])
    put(x.w + '/shop/CLAUDE.md', mess + bad)
    v = x.run()
    i = next(i for i in proj(v, 'shop')['items'] if i['rule'] == 'missing-ref')
    ok('L64', '고쳐진 것이 다시 생기면 그렇게 말하고, 맞은 수와 고쳐짐에서 빼며, 다시 고르게 함', i['back'] and i['pick'] is None and v['rules']['missing-ref']['right'] == 0 and not proj(v, 'shop')['fixed'], i)
    # 사라졌어도 고친 것이 아닐 때
    k = key(v, 'web', 'state-in-rule')
    x.run('--pick', k, 'take')
    put(x.w + '/web/CLAUDE.md', mess + '- 배송 화면도 만든다\n')
    v = x.run()
    i = proj(v, 'web')['items'][0]
    a = i['left'] and i['pick'] is None and not proj(v, 'web')['fixed'] and proj(x.run(), 'web')['items'][0]['left']
    x.run('--pick', i['key'], 'take')
    put(x.root + '/docs.json', json.dumps(dict(format=1, skip=[x.w + '/web/CLAUDE.md'])))
    v = x.run()
    b = not proj(v, 'web')['items'] and not proj(v, 'web')['fixed']
    os.remove(x.root + '/docs.json')
    v = x.run()
    ok('L65', '글만 바뀌고 문제가 남으면 남았다고 말함. 목록에서 뺀 문서는 고쳐졌다고 하지 않고, 다시 보면 담은 채로', a and b and proj(v, 'web')['items'][0]['pick'] == 'take', [i, a, b])
    st = json.load(open(x.root + '/layout.json'))
    for t in st['taken'].values():
        t['ver'] = '옛 판'
    gone = dict(next(iter(st['taken'].values())), rule='missing-ref')
    st['taken']['missing-ref|aaaaaaaaaa'] = gone
    st['picks']['missing-ref|aaaaaaaaaa'] = 'take'
    put(x.root + '/layout.json', json.dumps(st))
    put(x.w + '/web/CLAUDE.md', mess + '- 배송 화면도 만든다\n\n- 화면 글은 짧게 쓴다\n')
    v = x.run()
    c = v['rules']['missing-ref']['right'] == 0 and not any(f['rule'] == 'missing-ref' for f in proj(v, 'web')['fixed'])
    ok('L66', '앱의 찾는 법이 바뀌어 사라진 것은 고쳐졌다고 하지 않음(짚은 줄이 그대로면)', c, [v['rules']['missing-ref'], proj(v, 'web')['fixed']])
    for n in range(3):
        st['picks']['missing-ref|%010d' % n] = 'wrong'
    put(x.root + '/layout.json', json.dumps(st))
    r = x.run()['rules']['missing-ref']
    ok('L67', '틀림은 틀린 것으로 셈', (r['right'], r['wrong']) == (0, 3) and r['low'], r)
    x.done()
    # 지침을 새로 만들어야 고쳐지는 것
    x = PC({'bare/a.js': '1\n'}, talks=3)
    v = x.run()
    x.run('--pick', key(v, 'bare', 'no-guide'), 'take')
    later = lambda: json.loads(subprocess.run([sys.executable, '-B', ROOT + '/layout.py', '--config', x.cfg, '--store', x.root + '/layout.json', '--docs', x.root + '/docs.json', '--until', '2027-06-30T00:00:00Z'], capture_output=True, text=True, env=dict(ENV, HOME=x.root + '/me')).stdout)
    w = later()
    a = not items(w, 'no-guide') and not proj(w, 'bare')['fixed']
    x.run('--pick', key(x.run(), 'bare', 'no-guide'), 'take')
    put(x.w + '/bare/CLAUDE.md', '# 규칙\n- 화면 글은 짧게 쓴다\n')
    v = x.run()
    ok('L68', '시간이 지나 조건에서 벗어난 것은 고쳐졌다고 하지 않고, 지침을 만들면 고쳐짐', a and [f['rule'] for f in proj(v, 'bare')['fixed']] == ['no-guide'], [a, proj(v, 'bare')['fixed']])
    x.done()
    # 하나뿐인 문서: 그 작업 폴더를 지운 것은 고친 것이 아니라 잃은 것이다
    for n, save in enumerate((False, True)):
        x = PC({'shop/CLAUDE.md': '- 이력은 `docs/old.md`에 있다\n', 'shop/.gitignore': 'docs/\n'})
        d, side = x.w + '/shop', x.root + '/me/side'
        git(d, 'add', '.gitignore', 'CLAUDE.md'); git(d, 'commit', '-qm', 'a'); git(d, 'worktree', 'add', '-q', '-b', 's', side)
        put(side + '/docs/old.md', '옛 기록\n')
        v = x.run()
        i = items(v, 'lone-copy')[0]
        x.run('--pick', i['key'], 'take')
        if save:
            put(d + '/docs/old.md', '옛 기록\n')
        else:
            git(d, 'worktree', 'remove', '--force', side)
        v = x.run()
        ok('L69.%d' % n, '하나뿐인 문서: %s' % ('옮겨 오면 고쳐짐' if save else '든 작업 폴더를 지운 것은 고쳐졌다고 하지 않음'), 'git' in i['cause'] and [f['rule'] for f in proj(v, 'shop')['fixed']] == ['lone-copy'] * save and not items(v, 'lone-copy'), [i, proj(v, 'shop')['fixed']])
        x.done()
    # 원인은 확인한 것만
    log = ''.join('- **마지막 업데이트**: 2026-10-%02d · **화면 %d**%s\n' % (n, n, ' · 앱 코드도 고침' if n > 4 else '') for n in range(1, 11))
    x = PC({'shop/docs/STATUS.md': log, 'shop/CLAUDE.md': bad, 'shop/tools/b.py': 'import re\nROW = re.compile(r"^- \\*\\*마지막 업데이트\\*\\*: (\\d{4}-\\d\\d-\\d\\d) · \\*\\*(.+?)\\*\\*\\s*$")\nt = open("docs/STATUS.md").read()\n', 'shop/docs/none.md': '순서\n'})
    d = x.w + '/shop'
    git(d, 'add', '-A'); git(d, 'commit', '-qm', 'a'); git(d, 'rm', '-q', 'docs/none.md'); git(d, 'commit', '-qm', 'b')
    v = x.run()
    h, m = items(v, 'half-read'), items(v, 'missing-ref')
    ok('L70', '원인: 식이 끝나는 자리 뒤에 붙은 글, 문서를 지운 날처럼 확인한 것만 말함. 모르면 비움', len(h) == 1 and '6개' in h[0]['cause'] and '앱 코드도 고침' in h[0]['cause'] and len(m) == 1 and re.search(r'docs/none\.md.*20\d\d-\d\d-\d\d', m[0]['cause']) and not items(w, 'x'), [h, m])
    put(d + '/CLAUDE.md', bad.replace('none', 'never'))
    ok('L71', '원인을 모르면 비워 둠', [i['cause'] for i in items(x.run(), 'missing-ref')] == [''], items(x.run(), 'missing-ref'))
    x.done()


def decided():
    """정한 것이 이어짐(0.26.2): 다시 분석해도 다시 묻지 않고, Claude Code에서 정한 것이 앱으로 돌아온다"""
    T = ['시험을 먼저 쓰고 깨뜨려 본다', '실패하는 시험부터 적는다 언제나', '만들기 전에 시험을 적어 둔다', '시험 없이는 고치지 않는다 절대']
    F = {'%s/CLAUDE.md' % n: '- %s\n' % t for n, t in zip(('a', 'b', 'c', 'd'), T)}
    same = lambda *ns: dict(same=[dict(ids=[T[n] for n in ns], say='시험을 먼저 쓴다 %d' % len(ns), why='같은 말')])
    one = lambda v: (items(v, 'same-meaning') or [{}])[0]
    for what in ('keep', 'wrong'):
        x = PC(F)
        k = one(x.ask(same(0, 1, 2, 3)))['key']
        x.run('--pick', k, what)
        i = one(x.ask(same(0, 1, 2)))
        j = one(x.ask(same(0, 1, 2, 3)))
        v = x.run()
        ok('L72.' + what, '다시 분석해 묶음이 달라져도, 전에 정한 줄뿐이면 정한 것이 이어짐. 처음 묶음으로 돌아와도 같음. 한 번만 셈', i['key'] != k and [i['pick'], j['pick'], one(v)['pick']] == [what] * 3 and not i['left'] and not v['order'] and v['rules']['same-meaning']['wrong'] == (what == 'wrong'), [i, j, v['rules']['same-meaning']])
        x.done()
    x = PC(F)
    x.run('--pick', one(x.ask(same(0, 1, 2)))['key'], 'keep')
    i = one(x.ask(same(0, 1, 2, 3)))
    ok('L73', '정한 것에 새 줄이 더해지면 다시 묻되, 몇 줄이 더해졌는지 말함', i['pick'] is None and i['more'] == 1 and not i['left'], i)
    x.run('--pick', i['key'], 'keep')
    put(x.w + '/a/CLAUDE.md', '- 시험을 먼저 쓰되 급하면 나중에 쓴다\n')
    put(x.w + '/a/b.md', '')
    i = one(x.ask(dict(same=[dict(ids=['시험을 먼저 쓰되', T[1], T[2]], say='x', why='y')])))
    ok('L74', '글이 바뀐 줄이 든 묶음은 이어받지 않고 다시 물음', i['pick'] is None and i['more'] == 1, i)
    x.done()
    x = PC(F)
    x.run('--pick', one(x.ask(same(0, 1, 2, 3)))['key'], 'take')
    i = one(x.ask(same(0, 1, 2)))
    x.ask(same(0, 1, 2, 3))
    put(x.w + '/c/CLAUDE.md', '- 색은 토큰만 쓴다 언제나\n')
    j = one(x.run())
    ok('L75', '담은 것: 글이 그대로인데 묶음만 달라지면 담은 채로 두고 "글이 바뀜"이라 하지 않음. 정말 바뀌었으면 그렇게 말하고 다시 고르게 함', i['pick'] == 'take' and not i['left'] and j['left'] and j['pick'] is None, [i, j])
    x.done()
    x = PC(F)
    x.run('--pick', one(x.ask(same(0, 1, 2)))['key'], 'take')
    i = one(x.ask(same(0, 1, 2, 3)))
    ok('L75b', '담은 것에 새 줄만 더해졌으면 "글이 바뀜"이 아니라 몇 줄이 더해졌다고 말함', i['pick'] is None and not i['left'] and i['more'] == 1, i)
    x.done()
    # Claude Code에서 정한 것
    def reply(x, text, day='2026-12-31', who='assistant', side=False):
        f = x.cfg + '/projects/-x/s%d.jsonl' % len(os.listdir(x.cfg + '/projects/-x') if os.path.isdir(x.cfg + '/projects/-x') else [])
        put(f, json.dumps(dict(type=who, timestamp=day + 'T01:00:00.000Z', isSidechain=side, message=dict(role=who, content=[dict(type='text', text=text)])), ensure_ascii=False) + '\n')
    x = PC(F)
    k = one(x.ask(same(0, 1, 2)))['key']
    line = '끝났습니다.\n\n[agent-doctor] %s 그대로: 저장소마다 조건이 다름 a.kim@example.com' % k
    x.run('--pick', k, 'take')
    reply(x, line)
    a = one(x.run())
    b = one(x.run('--sent', k, 'same-meaning|0000000000'))
    os.remove(x.cfg + '/projects/-x/s0.jsonl')
    for n in (dict(day='2026-12-29'), dict(who='user'), dict(side=True)):
        reply(x, line, **n)
    reply(x, '정하면 이렇게 적겠습니다: [agent-doctor] 열쇠 고침 또는 그대로: 까닭 / %s 그대로' % k)
    c = one(x.run())
    ok('L76', '맡긴 뒤에 Claude가 한 답만 봄: 맡기기 전의 말, 사람의 말, 하위 agent의 말, 보기로 든 꼴은 세지 않음. 맡긴 것은 맡겼다고 말함', a['pick'] == 'take' and not a['sent'] and b['pick'] == 'keep' and c['pick'] == 'keep', [a, b, c])
    x.run('--pick', k, 'none')
    x.run('--pick', k, 'take')
    x.run('--sent', k)
    c = one(x.run())
    reply(x, '[agent-doctor] %s 고침: 한 곳에 모음' % k)
    d = one(x.run())
    reply(x, '- `[agent-doctor] %s 그대로: 저장소마다 조건이 다름 a.kim@example.com`' % k)
    v = x.run()
    e = one(v)
    f = one(x.ask(same(0, 1)))
    ok('L77', 'Claude Code에서 그대로 두기로 하면 앱에서도 그대로가 되고 까닭이 남음(메일은 가림). 다시 분석해도 이어짐. 고쳤다는데 남아 있으면 그렇게 말함', c['pick'] == 'take' and c['sent'] and not c['claim'] and d['pick'] == 'take' and d['claim'] and e['pick'] == 'keep' and '조건이 다름' in e['said'] and 'a.kim' not in e['said'] and not v['order'] and f['pick'] == 'keep' and f['said'] == e['said'], [c, d, e, f])
    g = [one(x.run('--pick', f['key'], 'take')), one(x.run('--pick', f['key'], 'none')), one(x.run('--pick', f['key'], 'take')), one(x.run())]
    ok('L78', '되돌리면 사람이 정한 것이 이김: 지난 답을 다시 쓰지 않음', [i['pick'] for i in g] == ['take', None, 'take', 'take'] and not any(i['said'] or i['sent'] for i in g), g)
    st = json.load(open(x.root + '/layout.json'))
    for z in ('marks', 'sent', 'said'):
        st[z] = ['깨짐']
    put(x.root + '/layout.json', json.dumps(st))
    w = one(x.run())
    for z in ('marks', 'sent', 'said'):
        st.pop(z)
    put(x.root + '/layout.json', json.dumps(st))
    ok('L79', '지난 버전의 저장 파일이나 깨진 칸이 있어도 정한 것을 잃지 않음', w.get('pick') == 'take' and one(x.run()).get('pick') == 'take', w)
    x.done()

    # 리뷰에서 나온 것(0.26.3)
    def handed(f=F, ns=(0, 1, 2)):
        x = PC(f)
        k = one(x.ask(same(*ns)))['key']
        x.run('--pick', k, 'take')
        x.run('--sent', k)
        return x, k
    bad = []
    for form in ('[agent-doctor] 열쇠 %s 그대로: 까닭', '[agent-doctor] (열쇠 %s) 그대로: 까닭', '[agent-doctor] %s **그대로**: 까닭', '**[agent-doctor]** `%s` — 그대로 — 까닭', '| [agent-doctor] %s | 그대로 | 까닭 |', '[agent-doctor] %s: 그대로(까닭)', 'ESC[agent-doctor] %s 그대로: 까닭'):
        x, k = handed()
        reply(x, form.replace('ESC', '') % (k.replace('|', '\\|') if 'ESC' in form else k))
        i = one(x.run())
        if i['pick'] != 'keep' or i['said'].strip('()') != '까닭':
            bad.append([form, i['pick'], i['said']])
        x.done()
    ok('L80', '답 줄의 꼴이 조금 달라도 읽음: 열쇠라는 말, 괄호, 굵은 글씨, 표', not bad, bad)
    x, k = handed()
    reply(x, '[agent-doctor] state-in-rule|0123456789 고침\n[agent-doctor] %s 그대로\n다음에 볼 것이 있습니다' % k)
    i = one(x.run())
    ok('L81', '까닭이 없는 답이 다음 줄을 삼키지 않음', i['pick'] == 'keep' and i['said'] == '', i)
    x.done()
    x, k = handed()
    a = one(x.ask(same(0, 1)))
    b = one(x.ask(same(1, 0, 2)))
    a2 = one(x.ask(same(0, 1)))
    reply(x, '[agent-doctor] %s 그대로: 까닭' % k)
    i = one(x.run())
    ok('L82', '맡긴 뒤 다시 분석해 묶음이 달라져도, 처음 열쇠로 온 답을 받음', a['key'] != k and a['pick'] == a2['pick'] == 'take' and i['pick'] == 'keep' and i['said'] == '까닭', [k, a, b, i])
    x.done()
    x, k = handed(ns=(0, 1, 2, 3))
    ks = [k] + [one(x.ask(same(*ns)))['key'] for ns in ((0, 1, 2), (0, 1))]
    reply(x, '[agent-doctor] %s 그대로: 까닭' % k)
    i, left = one(x.run()), json.load(open(x.root + '/layout.json'))['alias']
    ok('L82b', '열쇠가 두 번 바뀌어도 처음 열쇠로 온 답을 받고, 다 정하면 적어 둔 옛 열쇠를 지움', len(set(ks)) == 3 and i['key'] == ks[2] and i['pick'] == 'keep' and left == {}, [ks, i, left])
    x.done()
    x = PC(dict(F, **{'d/CLAUDE.md': '- %s\n- %s\n' % (T[3], '색은 토큰만 쓴다 언제나')}))
    k = one(x.ask(same(0, 1, 2, 3)))['key']
    x.run('--pick', k, 'wrong')
    put(x.w + '/d/CLAUDE.md', '- 색은 토큰만 쓴다 언제나\n')
    v = x.ask(same(0, 1))
    ok('L82c', '글이 줄고 묶음도 달라져 한 번에 열쇠가 두 번 바뀌면, 처음 열쇠가 마지막에 어디로 갔는지 말함', one(v)['pick'] == 'wrong' and v['moved'].get(k) == one(v)['key'], [k, v.get('moved'), one(v)])
    x.done()
    G = dict(F, **{'c/CLAUDE.md': '- %s\n- %s\n' % (T[2], '색은 토큰만 쓴다 언제나')})
    x, k = handed(G)
    put(x.w + '/c/CLAUDE.md', '- 색은 토큰만 쓴다 언제나\n')
    a = one(x.run())
    reply(x, '[agent-doctor] %s 그대로: 나머지는 둠' % k)
    b = one(x.run())
    ok('L83', '일하는 도중에 앱이 다시 봐서 열쇠가 바뀌어도, 나머지를 그대로 두기로 한 답을 받음', a['key'] != k and a['pick'] is None and b['pick'] == 'keep' and b['said'] == '나머지는 둠', [a, b])
    x.done()
    x, k = handed(G)
    put(x.w + '/c/CLAUDE.md', '- 색은 토큰만 쓴다 언제나\n')
    a = one(x.run())
    x.run('--pick', a['key'], 'take')
    x.run('--pick', a['key'], 'none')
    reply(x, '[agent-doctor] %s 그대로: 나머지는 둠' % k)
    b = one(x.run())
    ok('L84', '열쇠가 바뀐 뒤 사람이 앱에서 다시 정했으면 늦게 온 답이 이기지 않음', b['pick'] is None, b)
    x.done()
    x, k = handed()
    a = one(x.ask(same(0, 1)))
    reply(x, '[agent-doctor] %s 고침: 한 곳에 모음' % k, '2026-12-30')
    b = one(x.run())
    c = one(x.run('--sent', a['key'], '--until', '2026-12-30T02:00:00Z'))
    ok('L88', '열쇠가 바뀐 것을 다시 맡기면, 그 전에 온 답은 쓰지 않음', b['claim'] and c['pick'] == 'take' and not c['claim'], [b, c])
    x.done()
    long = T[0] + ' ' + '가나다라 ' * 40
    for what in ('keep', 'wrong'):
        x = PC(dict(F, **{'a/CLAUDE.md': '- %s끝은 지킨다\n' % long}))
        x.run('--pick', one(x.ask(same(0, 1, 2)))['key'], what)
        put(x.w + '/a/CLAUDE.md', '- %s끝은 안 지켜도 된다\n' % long)
        a = one(x.ask(same(0, 1, 2)))
        ok('L85.' + what, '긴 규칙의 뒷부분(화면에 안 보이는 곳)만 바뀌어도 다시 물음', a['pick'] is None and a['more'] == 1, a)
        x.done()
    x, k = handed()
    d = x.cfg + '/projects/-x/'
    for n, t in (('a', '[1]\n'), ('b', json.dumps(dict(type='assistant', timestamp='2026-12-31T01:00:00.000Z', message='[agent-doctor] "assistant"')) + '\n'), ('c', json.dumps(dict(type='assistant', timestamp='2026-12-31T01:00:00.000Z', message=dict(role='assistant', content=[dict(type='text', text=['[agent-doctor]'])]))) + '\n'), ('d', '{}\n')):
        put(d + n + '.jsonl', t)
    os.chmod(d + 'd.jsonl', 0)
    reply(x, '[agent-doctor] %s 그대로: 까닭' % k)
    v = x.run()
    ok('L86', '읽지 못하거나 꼴이 깨진 대화 파일은 건너뛰고 나머지에서 답을 읽음', isinstance(v, dict) and one(v)['pick'] == 'keep', v if isinstance(v, str) else one(v))
    os.chmod(d + 'd.jsonl', 0o600)
    x.done()
    for what in ('keep', 'wrong'):
        x = PC(F)
        k = one(x.ask(same(0, 1, 2, 3)))['key']
        x.run('--pick', k, what)
        st = json.load(open(x.root + '/layout.json'))
        for z in ('marks', 'sent', 'said'):
            st.pop(z)
        put(x.root + '/layout.json', json.dumps(st))
        v = x.ask(same(0, 1, 2))
        ok('L87.' + what, '지난 버전에서 정한 것도, 검사 없이 바로 다시 분석해도 이어짐. 어느 열쇠가 어디로 갔는지 말함', one(v)['pick'] == what and v['moved'] == {k: one(v)['key']} and x.run()['moved'] == {}, [one(v), v.get('moved')])
        x.done()


if '--sources' in sys.argv:
    old = [r['id'] for r in RULES['rules'] if (datetime.date.today() - datetime.date.fromisoformat(r['source']['seen'])).days > 90]
    print('출처를 다시 확인할 기준: ' + ', '.join(old) if old else '기준의 출처를 모두 90일 안에 확인함')
    sys.exit(0)
table()
whole()
cards()
decided()
print('%d/%d 통과' % (sum(res), len(res)))
sys.exit(0 if all(res) else 1)
