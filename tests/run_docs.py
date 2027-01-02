#!/usr/bin/env python3
"""문서 관리(docs.py)와 저장 위치 확인(guard.py) 정답 시험: 역할 정하기, 맞지 않는 내용 찾기, 사본과 견주기, 규칙 문서에 이력·긴 글을 못 넣게 하기.
  python3 tests/run_docs.py   → 하나라도 틀리면 종료 코드 1"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import guard as U
res = []


def ok(i, desc, cond, note=''):
    res.append(bool(cond))
    print('%s %s %s%s' % ('✓' if cond else '✗', i, desc, '' if cond else ' | %s' % (note,)))


def put(p, t):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf8') as fh:
        fh.write(t)


PAST = ['훅을 껐다 2026-09-07 요청으로', '(2026-09-03 실제 지적: 커밋이 로컬에만 있었다)', '작업 20261208-public-cleanup에서 정함', '새 탭을 만들지 않는다(세 번 지적받았다)', '## 효율 규칙 (2026-09-14 결정)', '| 커밋 | 묶는다(두 번 지적받았다) | 늘 |']
RULE = ['2회차부터는 되돌린 자리만 다시 잰다', '3회 연속 실패하면 멈추고 묻는다', '2027-01-31까지는 옛 주소도 받는다', '날짜는 `2026-01-02` 꼴로 적는다', '시험을 지우지 않는다(건너뛰기도 안 됨)', '단계마다 세 줄로 적는다(검증 실패가 있었다면 회차별 까닭)', '작업을 멈추고 알린다(시험을 못 돌렸다면 그 까닭)', '답을 고친다(지적받으면 바로)', '1분 넘게 걸릴 명령은 뒤에서 돌린다', '| 이름 | `2026-01-02`|`a|b` 꼴로 적는다 |', '| 형식 | `a|2026-01-02|b` 꼴 |', '|---|---|']


def main():
    root = os.path.realpath(tempfile.mkdtemp(prefix='ad-docs-'))
    cfg, shop, api, tree = (os.path.join(root, x) for x in ('home/.claude', 'w/shop', 'w/api-server', 'w/shop-two'))
    ok('D1', '지난 일과 규칙을 가림', all(map(U.is_history, PAST)) and not any(map(U.is_history, RULE)), ([x for x in PAST if not U.is_history(x)], [x for x in RULE if U.is_history(x)]))
    both, spread = '답은 처음부터 끝까지 한국어로 쉽게 쓴다', '바꾸는 함수의 호출자와 피호출자를 끝까지 확인한다'
    put(cfg + '/CLAUDE.md', '- %s\n- api-server 폴더에서는 포트를 8090으로 연다\n- 서버를 고치면 다시 시작한다\n' % both)
    put(cfg + '/skills/deploy/SKILL.md', '---\nname: deploy\ndescription: x\n---\n- 태그를 먼저 만든다\n')
    put(cfg + '/skills/big/SKILL.md', '- 한 줄 규칙이다 정말로\n' * 501)
    put(cfg + '/skills/synced/a/SKILL.md', '- 받은 것이다 정말로\n')
    put(cfg + '/hooks/say.py', '#!/usr/bin/env python3\n# 2026-10-01에 사고가 나서 넣었다\nprint(1)\n')
    put(shop + '/CLAUDE.md', '# 규칙\n<!-- 2026-01-01 주석 -->\n- %s\n- %s\n- 콘텐츠는 저장소 안에 둔다\n  2026-09-13에 살아 있는 자료를 지운 사고가 있었다.\n- 전체 시험: `npm test`를 돌리고 결과를 본다\n@docs/more.md\n`@docs/no.md`\n' % (both, spread))
    put(shop + '/docs/more.md', '- 이어 읽는 문서의 규칙이다\n')
    put(shop + '/docs/no.md', '- 이어 읽지 않는 문서다\n')
    put(shop + '/CLAUDE_deploy.md', '- 배포는 금요일에 하지 않는다\n')
    put(shop + '/README.md', '# 가게\n')
    put(shop + '/.claude/rules/web.md', '---\npaths: src/web/**\n---\n- 화면 글은 짧게 쓴다 언제나\n')
    put(shop + '/.claude/agents/qa.md', '- 화면을 열어 본다 언제나\n')
    put(shop + '/.claude/agents/pm.md', '- 언제나 먼저 묻는다. 새 탭은 열지\n  않는다(2026-09-07 지적: 여러 번\n  말했다. 다시 말했다 2026-09-08). 다음 문장이다.\n- 포트는 8090이다(2026-09-09 확정).\n- **지시(2026-09-10): "직접 본다."** 그림은 보조다.\n')
    put(api + '/CLAUDE.md', '- %s\n- 전체 시험: `npm test`를 돌리고 결과를 본다\n' % spread)
    os.makedirs(shop + '/.git/worktrees/two'); os.makedirs(api + '/.git')
    put(tree + '/.git', 'gitdir: %s/.git/worktrees/two\n' % shop)
    put(tree + '/CLAUDE.md', '- 콘텐츠는 저장소 안에 둔다\n- 이 작업 폴더와 원래 폴더에만 있는 같은 규칙이다\n')
    with open(shop + '/CLAUDE.md', 'a', encoding='utf8') as fh:
        fh.write('- 이 작업 폴더와 원래 폴더에만 있는 같은 규칙이다\n')
    for n, d in enumerate((shop, api, tree)):
        put('%s/projects/p%d/a.jsonl' % (cfg, n), json.dumps(dict(cwd=d)) + '\n')
    store, copies = os.path.join(root, 'docs.json'), os.path.join(root, 'copies')

    def run(*a):
        p = subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'docs.py'), '--config', cfg, '--store', store, '--copies', copies, *a], capture_output=True, text=True, env=dict(os.environ, HOME=os.path.join(root, 'home')))
        return json.loads(p.stdout) if p.returncode == 0 else p.stderr
    v = run()
    if isinstance(v, str):
        sys.exit(v)
    by = lambda v: {os.path.relpath(x['path'], root): x for x in v['docs']}
    d = by(v)
    role = {k: x['role'] for k, x in d.items()}
    ok('D2', '이름이 아니라 자리로 역할을 정함: 전역·프로젝트·작업별·이어 읽는 문서·skill·agent·hook', [role.get(k) for k in ('home/.claude/CLAUDE.md', 'w/shop/CLAUDE.md', 'w/shop/.claude/rules/web.md', 'w/shop/docs/more.md', 'home/.claude/skills/deploy/SKILL.md', 'w/shop/.claude/agents/qa.md', 'home/.claude/hooks/say.py')] == ['global', 'project', 'task', 'project', 'skill', 'agent', 'hook'], role)
    ok('D3', '규칙처럼 보이는데 저절로 읽히지 않는 문서만 알림. 보통 문서·받은 skill·코드 속 @는 아님', role.get('w/shop/CLAUDE_deploy.md') == 'loose' and not {'w/shop/README.md', 'w/shop/docs/no.md', 'home/.claude/skills/synced/a/SKILL.md'} & set(role), role)
    bad = {k: [(b['why'], b['line']) for b in x['bad']] for k, x in d.items() if x['bad']}
    ok('D4', '자리가 맞지 않는 내용: 전역에도 있는 것, 문단 속 이력. 여러 프로젝트에 같은 규칙은 문서마다가 아니라 한 번만. 주석과 프로젝트마다 다른 명령은 아님', bad.get('w/shop/CLAUDE.md') == [('both', 3), ('hist', 6)] and [(x['text'], x['more'], [(os.path.relpath(p['path'], root), p['line']) for p in x['at']]) for x in v['same']] == [(spread, 'api-server, shop', [('w/api-server/CLAUDE.md', 1), ('w/shop/CLAUDE.md', 4)])] and 'w/api-server/CLAUDE.md' not in bad, (bad, v['same']))
    import docs as whole
    made = []
    for name, say in (('m1', 'Orca writes this file; edits are replaced.\n'), ('m2', '')):
        put(root + '/own/%s/CLAUDE.md' % name, say + '- 결제 시험은 먼저 쓴다(2026-11-03에 세 번 틀려서 더함)\n- 배포는 금요일에 하지 않고 월요일에 한다\n')
        made.append(dict(path=root + '/own/%s/CLAUDE.md' % name, role='project', dir=root + '/own/' + name))
    b43, s43 = whole.judge(made)
    ok('D43', '다른 프로그램이 쓴다고 스스로 적은 문서는 정리할 것으로도 겹친 규칙으로도 세지 않음', list(b43) == [made[1]['path']] and not s43, [dict(b43), s43])
    ok('D5', '전역 규칙에 든 한 프로젝트 이야기', [(b['why'], b['line'], b['more']) for b in d['home/.claude/CLAUDE.md']['bad']] == [('down', 2, 'api-server')], d['home/.claude/CLAUDE.md']['bad'])
    ok('D6', '같은 저장소의 다른 작업 폴더에 같은 규칙이 있는 것은 정상', 'w/shop-two/CLAUDE.md' not in bad, bad)
    ok('D7', 'hook에 적은 지난 일과 긴 skill', bad.get('home/.claude/hooks/say.py') == [('hist', 2)] and d['home/.claude/skills/big/SKILL.md']['long'] and not d['home/.claude/skills/deploy/SKILL.md']['long'], bad)
    ok('D8', '상한은 사용자가 고른 값으로', not d['w/shop/CLAUDE.md']['long'] and by(run('--limit', '100'))['w/shop/CLAUDE.md']['long'])
    ok('D21', '나뉜 문장은 이어서 보이고, 한 문장은 한 번만', [b['text'] for b in d['w/shop/.claude/agents/pm.md']['bad']] == ['새 탭은 열지 않는다(2026-09-07 지적: 여러 번 말했다. 다시 말했다 2026-09-08).', '포트는 8090이다(2026-09-09 확정).', '**지시(2026-09-10): "직접 본다."**'], d['w/shop/.claude/agents/pm.md']['bad'])
    ok('D22', '같은 저장소의 작업 폴더는 한 묶음', d['w/shop-two/CLAUDE.md']['repo'] == d['w/shop/CLAUDE.md']['repo'] == shop and d['home/.claude/CLAUDE.md']['repo'] is None)
    key = v['same'][0]['key']
    s = run('--skip', shop + '/CLAUDE.md', '--skip', key)
    s1 = by(s)['w/shop/CLAUDE.md']
    ok('D23', '목록에서 뺀 문서와 겹친 규칙은 다음 검사에도 빠져 있고, 되돌릴 수 있음. 모르는 것은 거절', s1['skip'] and by(run())['w/shop/CLAUDE.md']['skip'] and not s['same'] and [x['skip'] for x in run('--unskip', shop + '/CLAUDE.md')['same']] == [True] and [x['skip'] for x in run('--unskip', key)['same']] == [False] and isinstance(run('--skip', '/etc/hosts'), str), s1)
    v = run('--role', shop + '/CLAUDE_deploy.md', 'project')
    ok('D9', '읽히지 않는 문서의 역할은 사용자가 정하고, 다음 검사에도 남음', by(run())['w/shop/CLAUDE_deploy.md']['pick'] == 'project' and isinstance(run('--role', 'x', 'zzz'), str), v)
    # ---------- 정리하기 전 사본과 견주기
    md = shop + '/CLAUDE.md'
    long_ = '결과나 남은 일을 알릴 때는 첫 줄에 결론을 쓰고, 내부 용어는 쉬운 말로 풀어 쓴다'
    put(md, '- %s\n- 콘텐츠는 저장소 안에 두고 밖의 주소를 걸지 않는다\n- 배포는 금요일에 하지 않고 월요일에 한다\n- 껐다 켠 날 2026-09-13 사고\n' % long_)
    v = run('--snap', md)
    ok('D10', '사본만 남기고 아직 바뀐 것이 없으면 결과를 말하지 않음. 사본은 나만 읽음', v['done'] is None and all(os.stat(os.path.join(b, f)).st_mode & 0o077 == 0 for b, _, fs in os.walk(copies) for f in fs) and os.stat(copies).st_mode & 0o077 == 0, v['done'])
    put(md, '- 알릴 때는 첫 줄에 결론을 쓰고 쉬운 말로 쓴다\n')
    put(shop + '/docs/content.md', '- 콘텐츠는 저장소 안에 두고 밖의 주소를 걸지 않는다\n')
    g = run()['done']['docs'][0]
    ok('D11', '줄인 것은 남은 것, 다른 문서로 간 것은 옮긴 것, 이력은 따로, 어디에도 없는 규칙만 사라진 것', (g['kept'], g['moved'], g['hist'], [x['line'] for x in g['lost']]) == (1, 1, 1, [3]) and g['after'] < g['before'], g)
    ok('D12', '사본은 원래 글 그대로이고, 결과를 닫으면 다시 묻지 않음', '금요일' in open(g['copy'], encoding='utf8').read() and run('--done')['done'] is None and run()['done'] is None)
    put(tree + '/CLAUDE.md', '- 두 번째 작업 폴더의 규칙은 여기 있다\n')
    run('--snap', md)
    put(tree + '/CLAUDE.md', '- 비었다\n')
    ok('D24', '사본과 견주기는 같은 저장소의 다른 작업 폴더까지', [os.path.relpath(x['path'], root) for x in run()['done']['docs']] == ['w/shop-two/CLAUDE.md'])
    put(cfg + '/CLAUDE.md', '- api-server 폴더에서는 포트를 8090으로 연다\n')
    run('--snap', cfg + '/CLAUDE.md')
    put(cfg + '/CLAUDE.md', '- 비었다\n')
    put(api + '/CLAUDE.md', '- api-server 폴더에서는 포트를 8090으로 연다\n')
    g = run()['done']['docs'][0]
    ok('D25', '전역 규칙을 프로젝트로 옮긴 것은 사라진 것이 아님', (g['moved'], g['lost']) == (1, []), g)
    for n in range(7):
        run('--snap', md, '--until', '2026-12-2%dT00:00:00Z' % n)
    ok('D13', '사본은 다섯 묶음만 남김', len(os.listdir(copies)) == 5, os.listdir(copies))
    put(api + '/CLAUDE.md', '- 응답은 표로 정리해 보여 준다 언제나\n')
    was = open(md, encoding='utf8').read()
    run('--snap', md, '--snap', api + '/CLAUDE.md')
    put(md, '- 비었다\n')
    put(api + '/CLAUDE.md', '- 비었다\n')
    ok('D26', '여러 저장소에 걸친 정리는 저장소마다 사본을 남기고 함께 견줌. 하나라도 없으면 남기지 않음', {x['path'] for x in run()['done']['docs']} == {md, api + '/CLAUDE.md'} and isinstance(run('--snap', md, '--snap', '/etc/hosts'), str), run()['done'])
    put(md, was)
    run('--done')
    ok('D14', '없는 문서는 사본을 남기지 않음', isinstance(run('--snap', '/etc/hosts'), str))
    # ---------- 표와 제목, 오래된 폴더(0.20.2)
    c2, old, one = os.path.join(root, 'two/.claude'), os.path.join(root, 'w2/old'), os.path.join(root, 'w2/one')
    env = dict(os.environ, HOME=os.path.join(root, 'two'), GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_NOSYSTEM='1', GIT_AUTHOR_NAME='a', GIT_AUTHOR_EMAIL='a@b', GIT_COMMITTER_NAME='a', GIT_COMMITTER_EMAIL='a@b')
    git = lambda d, *a: subprocess.run(['git', '-C', d, *a], check=True, capture_output=True, env=env)
    up = os.path.join(root, 'w2/up')
    put(up + '/CLAUDE.md', '- %s\n- 2026-09-13에 자료를 지웠다\n' % spread)
    put(up + '/.claude/rules/same.md', '- 2026-09-14에 정한 것이 그대로 있다\n')
    git(up, 'init', '-q', '-b', 'main'); git(up, 'add', '.'); git(up, 'commit', '-qm', 'a')
    git(root, 'clone', '-q', up, old)
    put(up + '/CLAUDE.md', '- 새로 쓴 규칙이다\n'); git(up, 'commit', '-qam', 'b'); git(up, 'commit', '-qm', 'c', '--allow-empty')
    put(one + '/CLAUDE.md', '- %s\n\n## 효율 규칙 (2026-09-14 결정)\n| 이름 | 할 일 |\n|---|---|\n| 커밋 | 가드에 묶는다(2026-10-08) |\n| 배포 | 금요일에는 하지 않고 월요일에 한다 |\n- 꼬리 줄이다 2026-10-09\n' % spread)
    for n, d in enumerate((old, one)):
        put('%s/projects/p%d/a.jsonl' % (c2, n), json.dumps(dict(cwd=d)) + '\n')

    def run2(*a):
        p = subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'docs.py'), '--config', c2, '--store', store + '2', '--copies', copies + '2', *a], capture_output=True, text=True, env=env)
        return json.loads(p.stdout) if p.returncode == 0 else p.stderr
    v = run2()
    ok('D26', '인터넷에 묻지 않으므로, 아직 받아 온 적 없는 새 커밋은 모름', v['stale'] == [] and len(v['same']) == 1 and by(v)['w2/old/CLAUDE.md']['bad'], v)
    git(old, 'fetch', '-q')
    v = run2(); d = by(v)
    key = v['stale'][0]['key'] if v['stale'] else ''
    ok('D27', '받아 온 기록보다 뒤처진 폴더: 새 커밋에서 바뀐 문서만 정리할 것에서 빼고, 겹친 규칙으로도 세지 않음. 그대로인 문서는 계속 봄', [(x['dir'], x['behind'], x['docs'], x['skip']) for x in v['stale']] == [(old, 2, 1, False)] and d['w2/old/CLAUDE.md']['stale'] and not d['w2/old/CLAUDE.md']['bad'] and not v['same'] and d['w2/old/.claude/rules/same.md']['bad'] and not d['w2/old/.claude/rules/same.md']['stale'], v)
    ok('D28', '오래된 폴더도 목록에서 빼고 되돌릴 수 있음', [x['skip'] for x in run2('--skip', key)['stale']] == [True] and [x['skip'] for x in run2()['stale']] == [True] and [x['skip'] for x in run2('--unskip', key)['stale']] == [False])
    ok('D29', '표의 칸과 제목에 든 이력도 줄 순서대로 찾고, 표에서는 그 칸만 보임', [(b['line'], b['text']) for b in d['w2/one/CLAUDE.md']['bad']] == [(3, '효율 규칙 (2026-09-14 결정)'), (6, '가드에 묶는다(2026-10-08)'), (8, '꼬리 줄이다 2026-10-09')], d['w2/one/CLAUDE.md']['bad'])
    run2('--snap', one + '/CLAUDE.md')
    put(one + '/CLAUDE.md', '- %s\n' % spread)
    g = run2()['done']['docs'][0]
    ok('D30', '정리하면서 표에서 사라진 규칙도 찾음', [x['line'] for x in g['lost']] == [7] and '금요일' in g['lost'][0]['text'], g)
    put(one + '/CLAUDE.md', '- 게시한 글의 `slug:` 값을 고치는 것은 금지다. 되돌릴 수 없다\n- 새 배포 열쇠를 저장소에 절대 올리지 않는다\n- 이 모임은 봄에 시작했고 사람이 셋이다\n')
    run2('--snap', one + '/CLAUDE.md')
    put(one + '/CLAUDE.md', '- 이미 게시한 글의 `slug:` 값을 바꾸지 말고 새 글을 만든다\n')
    g = run2()['done']['docs'][0]['lost']
    ok('D31', '찾지 못한 줄: 말을 바꾼 것 같으면 닮은 줄을 함께, 센 규칙과 설명을 가름', [(x['must'], bool(x['near'])) for x in g] == [(True, True), (True, False), (False, False)] and '새 글을' in g[0]['near']['text'] and g[0]['near']['path'] == one + '/CLAUDE.md', g)
    # ---------- 저장 위치 확인(막는 장치)
    kstore, guard = os.path.join(root, 'keep.json'), os.path.join(root, 'guard')
    keep = lambda *a: subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'keep.py'), '--config', cfg, '--store', kstore, '--guard', guard, '--quick', *a], capture_output=True, text=True)
    v = json.loads(keep().stdout)
    ok('D15', '저장 위치 확인은 사용자가 켜기 전에는 꺼져 있음', v['place']['limit'] is None and not os.path.exists(guard) and 'UserPromptSubmit' in v['hooks'], v['place'])
    v = json.loads(keep('--place', '1000').stdout)

    def hook(**k):
        p = subprocess.run([sys.executable, '-B', guard + '/guard.py', '--hook'], input=json.dumps(dict(cwd=shop, **k)), capture_output=True, text=True)
        return json.loads(p.stdout)['hookSpecificOutput'] if p.stdout else None
    say = lambda t: hook(hook_event_name='UserPromptSubmit', prompt=t)
    edit = lambda tool, **k: hook(hook_event_name='PreToolUse', tool_name=tool, tool_input=k)
    yes, no = [say(t) for t in ('이거 기억해줘', '이거 적용해줘 앞으로도', '앞으로는 짧게 답해', 'Remember this for later')], [say(t) for t in ('버그를 고쳐줘', '기억이 안 나는데 뭐였지')]
    ok('D16', '"기억해줘"·"적용해줘"라고 하면 자리를 먼저 정하라고 알려 주고, 다른 말에는 끼어들지 않음', v['place']['limit'] == 1000 and all(x and '전역 규칙' in x['additionalContext'] and '별도 문서' in x['additionalContext'] for x in yes) and not any(no), (yes, no))
    put(md, '- 짧은 규칙이다\n- 2026-01-01에 넣었다\n')
    a = edit('Edit', file_path=md, old_string='- 짧은 규칙이다', new_string='- 짧은 규칙이다\n- 시험을 고쳤다 2026-12-28')
    b = edit('Write', file_path=md, content='- 짧은 규칙이다\n- 새 규칙은 이렇게 쓴다\n')
    c = edit('Write', file_path=shop + '/docs/history.md', content='- 2026-12-28에 고쳤다\n')
    e = edit('Edit', file_path=md, old_string='- 짧은 규칙이다', new_string='- 다듬은 규칙이다')
    ok('D17', '규칙 문서에 이력을 더하면 막고 어디에 적을지 알려 줌. 규칙을 넣거나 다듬는 것, 이력 문서에 적는 것은 막지 않음', a and a['permissionDecision'] == 'deny' and '이력 문서' in a['permissionDecisionReason'] and not b and not c and not e, (a, b, c, e))
    line = '- 표는 다섯 줄까지만 보인다(더 길면 옛 화면이 가려지기 때문)\n'
    b = edit('Write', file_path=md, content='- 짧은 규칙이다\n' + line)
    ok('D40', '막는 글은 까닭을 통과하는 꼴로 적으라고 알려 주고, 그대로 적으면 막지 않음', '"…하기 때문"' in a['permissionDecisionReason'] and '짧은 까닭만 남기' not in a['permissionDecisionReason'] and '"…하기 때문"' in yes[0]['additionalContext'] and b is None, (a, b))
    note = lambda x, i=1: '<task-notification>\n<task-id>b%d</task-id>\n<status>completed</status>\n<result>%s</result>\n</task-notification>' % (i, x)
    wrap = lambda x: '<system-reminder>\n[SYSTEM NOTIFICATION - NOT USER INPUT]\n%s\n</system-reminder>' % x
    word = '새 창에 "기억해줘"라고 치면 앞으로 이렇게 된다'
    auto = [note(word), wrap(note(word)), wrap(word), '\n' + note(word) + '\n', note(word) + '\n' + note(word, 2), note(word + ' </task-notification> 다음에도 기억해줘'), note(word) + '\n시험 돌려 줘']
    ok('D41', '자동으로 들어온 알림 속의 "기억해줘"에는 끼어들지 않음(알림이 둘이거나, 알림 글이 꼬리표를 말하거나, 사람이 다른 말을 덧붙였어도)', not any(say(x) for x in auto), [bool(say(x)) for x in auto])
    mine = ['이거 기억해줘\n' + note('끝남'), note('끝남') + '\n이거 기억해줘', note('끝남') + ' 이거 기억해줘 ' + note('끝남', 2), wrap('알림') + '이거 기억해줘', '이거 기억해줘 <task-notification>는 알림 꼬리표야', '<task-notification> 닫히지 않은 글도 기억해줘', '<task-notification>가 뭐야? 기억해줘\n' + note('끝남'), note('끝남') + ' 이거 기억해줘. </task-notification>는 닫는 꼬리표야']
    ok('D42', '사람이 친 글에 그 말이 있으면 알림이 앞뒤에 섞였어도 알려 줌', all(say(x) for x in mine), [bool(say(x)) for x in mine])
    os.remove(guard + '/log.jsonl')
    for x in ('이거 기억해줘',) * 4:
        say(x)
    edit('Edit', file_path=md, old_string='- 짧은 규칙이다', new_string='- 짧은 규칙이다\n- 시험을 고쳤다 2026-12-28')
    big = '- 이것은 지킬 규칙 한 줄이다\n'
    put(md, big * 80)
    a, b = edit('Write', file_path=md, content=big * 81), edit('Write', file_path=md, content=big * 70)
    c = edit('Write', file_path=shop + '/.claude/skills/x/SKILL.md', content=big * 81)
    ok('D18', '상한을 넘겨 늘리는 것만 막음. 긴 문서를 줄이는 것과 skill은 막지 않음', a and '상한 1000자' in a['permissionDecisionReason'] and not b and not c, (a, b, c))
    v = json.loads(keep().stdout)
    ok('D19', '막은 횟수와 알려 준 횟수를 셈', v['place']['blocked'] == 2 and v['place']['said'] == 4, v['place'])
    keep('--place', '0')
    ok('D20', '끄면 아무것도 막지 않음. 고를 수 없는 상한은 거절', not say('이거 기억해줘') and not edit('Write', file_path=md, content=big * 90) and keep('--place', '7').returncode)
    shutil.rmtree(root)
    print('%d/%d' % (sum(res), len(res)))
    sys.exit(0 if all(res) else 1)


if __name__ == '__main__':
    main()
