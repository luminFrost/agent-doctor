#!/usr/bin/env python3
"""다시 말한 것(repeats.py) 정답 시험: 사람이 친 말만 모으기, 가리기, 동의한 것만 보내기, 답 거르기, 규칙을 넣은 뒤 다시 세기.
claude는 가짜 명령이다(사용량 없음).
  python3 tests/run_repeats.py   → 하나라도 틀리면 종료 코드 1"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import repeats as R

UNTIL = '2026-12-20T00:00:00Z'
FAKE = '''#!/usr/bin/env python3
import json, os, re, sys
d = os.path.dirname(os.path.abspath(__file__))
t = sys.stdin.read()
open(os.path.join(d, 'calls.txt'), 'a').write('1\\n')
open(os.path.join(d, 'got.txt'), 'w').write(t)
mode = open(os.path.join(d, 'mode')).read().strip()
if mode == 'fail':
    sys.stderr.write('Not logged in\\n'); sys.exit(1)
if mode == 'junk':
    print(json.dumps({'result': '죄송합니다'})); sys.exit(0)
rows = [json.loads(l) for l in t.split('\\n말:\\n', 1)[1].splitlines()]
known = json.loads(re.search(r'이미 있는 묶음: (.*)', t).group(1))
if mode == 'like':       # 시험이 정한 대로: 규칙 글의 앞부분 → 그 규칙의 번호
    want = json.load(open(os.path.join(d, 'like.json')))
    m = re.search(r'\\n규칙:\\n(.*?)\\n\\n말:\\n', t, re.S)
    rules = [json.loads(l) for l in m.group(1).splitlines()] if m else []
    out = []
    for w in want:
        g = dict(w, ids=[r['id'] for r in rows if w['has'] in r['text']])
        g['like'] = next((r['id'] for r in rules if r['text'].startswith(w['like'])), w['like'])
        out.append(g)
    print(json.dumps({'result': json.dumps({'groups': out}, ensure_ascii=False)})); sys.exit(0)
en = [r['id'] for r in rows if '영어' in r['text']]
g = [{'key': known[0]['key'] if known else '', 'title': '영어로 답함', 'rule': '사람에게 보이는 답은 모두 한국어로 쓴다', 'scope': 'account', 'ids': en + ['nope']}]
if not known:
    g += [{'key': '', 'title': '하나뿐', 'rule': '한 번만 말한 것', 'scope': 'account', 'ids': [r['id'] for r in rows if '표로' in r['text']]},
          {'key': '', 'title': '겹침', 'rule': '이미 다른 묶음에 든 말', 'scope': 'account', 'ids': en}, '이상한 값', {'ids': '글'}]
print(json.dumps({'result': '답입니다 ' + json.dumps({'groups': g}, ensure_ascii=False)}))
'''


def rules_case(ok):
    """규칙이 있는데 또 말한 것: 규칙 줄만 골라 보내기·빼고 보내기·보낸 규칙만 인정·줄이 옮겨지거나 바뀐 뒤"""
    root = os.path.realpath(tempfile.mkdtemp(prefix='ad-rules-'))
    cfg, bind, shop, api, sec = (os.path.join(root, x) for x in ('cfg', 'bin', 'w/shop', 'w/api', 'w/secret-app'))
    for d in (bind, os.path.join(cfg, 'rules'), shop + '/.claude/rules', api, sec):
        os.makedirs(d)
    exe = os.path.join(bind, 'claude')
    open(exe, 'w', encoding='utf8').write(FAKE)
    os.chmod(exe, 0o755)
    open(os.path.join(bind, 'mode'), 'w').write('like')

    def put(f, t):
        open(f, 'w', encoding='utf8').write(t)
    acc, md = os.path.join(cfg, 'CLAUDE.md'), os.path.join(shop, 'CLAUDE.md')
    put(acc, '# 내 규칙\n설명하는 문단은 보내지 않는다 가나다\n- 답은 한국어로 쓴다\n- 질문은 kim@example.com 이나 %s 로 한다\n' % ('/Users/' + 'kimuser/ask'))
    put(md, '# 규칙\n- 문서는 결론부터 쓴다\n```\n- 코드 안의 줄은 보내지 않는다\n```\n<!-- \n- 주석 안의 줄은 보내지 않는다\n-->\n- `src/app/only-path.js`\n- [ ] 아직 안 한 할 일 목록 줄\n1. 커밋 전에 시험을 모두 돌린다\n- 답은 **한국어로** 쓴다.\n')
    put(shop + '/.claude/rules/ui.md', '---\npaths:\n  - src/front/matter/*.tsx\n  - "*.component.tsx"\n---\n- 단추 글은 동사로 끝낸다\n')
    put(os.path.join(api, 'CLAUDE.md'), '- 오류는 숨기지 않고 까닭을 적는다\n')
    put(os.path.join(sec, 'CLAUDE.md'), '- 비밀 프로젝트만의 규칙 한 줄이다\n')
    n = [0]

    def say(cwd, *texts):
        d = os.path.join(cfg, 'projects', os.path.basename(cwd))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, 'a.jsonl'), 'a', encoding='utf8') as fh:
            for t in texts:
                n[0] += 1
                fh.write(json.dumps(dict(type='user', timestamp='2026-12-10T01:%02d:00Z' % n[0], cwd=cwd, origin=dict(kind='human'), message=dict(role='user', content=t)), ensure_ascii=False) + '\n')
    say(shop, '결론부터 말해 줘', '또 결론부터 안 썼네', '시험을 안 돌렸잖아', '또 시험을 빼먹었네')
    say(api, '설명이 어려워', '계속 설명이 어렵네')
    say(sec, '비밀 쪽에서 한 말')
    store = os.path.join(root, 's.json')

    def run(*a):
        p = subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'repeats.py'), '--config', cfg, '--store', store, '--until', UNTIL] + list(a), capture_output=True, text=True, env=dict(os.environ, AD_CLAUDE=exe))
        return p.returncode, (json.loads(p.stdout.strip().splitlines()[-1]) if p.returncode == 0 else None), p.stderr
    ex = ('--exclude', 'secret-app')
    _, p, e = run('--plan-json', *ex)
    t = (p or {}).get('text', '')
    ok('R22', '규칙 줄만 보냄: 계정과 보낼 말이 든 프로젝트의 목록 줄. 설명 글·코드·주석·머리말의 경로·경로만 적은 줄·할 일 목록은 안 보냄', p and all(x in t for x in ('답은 한국어로 쓴다', '문서는 결론부터 쓴다', '커밋 전에 시험을 모두', '단추 글은 동사로', '오류는 숨기지'))
       and not any(x in t for x in ('설명하는 문단', '코드 안의', '주석 안의', 'only-path', 'front/matter', 'component', '아직 안 한')) and p['rules'] == 6, (e, p and p.get('rules'), t[-900:]))
    ok('R23', '뺀 프로젝트의 규칙은 안 보내고, 프로젝트 이름·파일 이름·이메일·홈 이름도 없음, 같은 줄은 한 번', p and not any(x in t for x in ('비밀 프로젝트만', 'secret-app', 'shop', 'CLAUDE.md"', 'ui.md', 'example.com', 'kimuser', root)) and t.count('한국어로') - t.split('\n규칙:\n')[0].count('한국어로') == 1, t[-900:])
    _, q, _ = run('--plan-json', '--no-rules', *ex)
    c, _, _ = run('--run', '--yes', '--expect', q['digest'], *ex) if q else (0, 0, 0)
    ok('R24', '"규칙은 빼고 보내기": 규칙이 하나도 없고 규칙 수는 알려 주며 지문이 다름. 빼기로 동의한 것에 규칙을 얹어 보내지 못함', q and '\n규칙:\n' not in q['text'] and '결론부터 쓴다' not in q['text'] and q['rules'] == 0 and q['rules_found'] == 6 and q['digest'] != p['digest'] and c == 3 and not os.path.exists(os.path.join(bind, 'calls.txt')), q)
    G = lambda has, like, rule: dict(key='', title=has, rule=rule, scope='account', has=has, like=like)
    put(os.path.join(bind, 'like.json'), json.dumps([G('결론부터', '문서는 결론부터', '첫 줄에 결론 한 문장을 쓴다'), G('시험을', 'r99', '커밋 전에 npm test를 돌린다'), G('설명이', '문서는 결론부터', '쉬운 말로 쓴다')], ensure_ascii=False))
    _, v, e = run('--run', '--yes', '--expect', p['digest'], *ex)
    by = {g['title']: g for g in (v or {}).get('groups', [])}
    a = by.get('결론부터') or {}
    ok('R25', '비슷한 규칙이 있으면 파일·줄·원문과 바꿀 문장', a.get('like') == dict(file=md, line=2, text='문서는 결론부터 쓴다', project='shop', gone=False) and a.get('rule') == '첫 줄에 결론 한 문장을 쓴다' and a.get('added') is None, (e, a))
    ok('R26', '보내지 않은 규칙 번호와, 그 말을 하지 않은 프로젝트의 규칙은 인정하지 않음. 견줬다는 것은 앎', len(by) == 3 and by['시험을']['like'] is None and by['설명이']['like'] is None and all(g['compared'] for g in by.values()), by)
    put(md, '# 규칙\n\n머리글\n- 문서는 결론부터 쓴다\n')
    b = next(g for g in run()[1]['groups'] if g['title'] == '결론부터')['like']
    put(md, '# 규칙\n- 문서는 요약부터 쓴다\n')
    c = next(g for g in run()[1]['groups'] if g['title'] == '결론부터')['like']
    ok('R27', '줄이 옮겨지면 새 줄 번호, 그 줄이 바뀌면 없어졌다고 알림', b['line'] == 4 and not b['gone'] and c['gone'] is True, (b, c))
    put(md, '# 규칙\n- 첫 줄에 결론 한 문장을 쓴다\n')
    c = next(g for g in run()[1]['groups'] if g['title'] == '결론부터')
    ok('R28', '제안한 문장으로 바꾸면 넣은 것으로 알아보고 그 뒤를 셈', c['added'] and c['file'] == md, c)
    put(md, '- 문서는 결론부터 쓴다\n')
    x = next(g for g in run('--unlike', a.get('key', ''))[1]['groups'] if g['title'] == '결론부터')
    y = next(g for g in run('--like', a.get('key', ''))[1]['groups'] if g['title'] == '결론부터')
    ok('R29', '"이 규칙이 아님"과 되돌리기', x['like'] is None and x['unliked'] is True and y['like']['line'] == 1 and y['unliked'] is False, (x, y))
    s = json.load(open(store, encoding='utf8'))
    for g in s['groups']:
        for k in ('like', 'compared', 'unliked'):
            g.pop(k, None)
    json.dump(s, open(store, 'w', encoding='utf8'))
    v = run()[1]
    ok('R30', '예전 버전이 저장한 묶음도 그대로 보임(견준 적 없음)', all(g['like'] is None and g['compared'] is False for g in v['groups']) and len(v['groups']) == 3, v['groups'])
    say(shop, '또 결론부터 안 말하네')
    put(os.path.join(bind, 'like.json'), json.dumps([dict(G('결론부터', '문서는 결론부터', '결론을 맨 앞 한 문장으로 쓴다'), key=a.get('key', ''))], ensure_ascii=False))
    p = run('--plan-json', *ex)[1]
    g = next(g for g in run('--run', '--yes', '--expect', p['digest'], *ex)[1]['groups'] if g['title'] == '결론부터')
    ok('R31', '전에 묶은 것도 다시 말하면 비슷한 규칙을 찾아 붙이고 바꿀 문장으로 고침', g['n'] == 3 and g['like'] and g['like']['line'] == 1 and g['rule'] == '결론을 맨 앞 한 문장으로 쓴다', g)
    say(shop, '또 결론부터가 아니야')
    put(md, ''.join('- %d번째 규칙은 이렇게 길게 적어 둔다 %s\n' % (i, '가' * 120) for i in range(400)))
    p = run('--plan-json', *ex)[1]
    ok('R32', '규칙이 너무 많으면 정한 양까지만 담고 못 보낸 수를 알림', 0 < p['rules'] < p['rules_found'] and len(p['text']) < R.RULES_MAX + 6000, (p['rules'], p['rules_found'], len(p['text'])))
    v = run('--run', '--yes', '--expect', p['digest'], *ex)[1]
    ok('R33', '다 견주지 못했으면 견줬다고 하지 않음', next(g for g in v['groups'] if g['title'] == '결론부터')['compared'] is False, v['groups'])
    # ---------- Claude가 문장을 다듬어 넣은 규칙, 앱이 만든 글
    long_ = '사람에게 보이는 글(답, 질문, 결과 보고)은 보내기 전에 영어 문장이 없는지 확인하고 모두 한국어로 쓴다'
    old = '사람에게 보이는 글(답, 질문, 보고)은 처음부터 끝까지 한국어로 쓴다'
    put(acc, '# 규칙\n'); put(md, '# 규칙\n- %s. 권한은 실제 동작으로 확인한다\n' % old)
    s = json.load(open(store, encoding='utf8'))
    s['groups'] = [dict(s['groups'][0], key='kr', title='한국어', rule=long_, like=dict(file=md, line=2, text='%s. 권한은 실제 동작으로 확인한다' % old, project='shop'), unliked=False, hidden=False, added=None)]
    json.dump(s, open(store, 'w', encoding='utf8'))
    kr = lambda *a: run(*a)[1]['groups'][0]
    a = kr()
    ok('R34', '바꾸기 전의 옛 줄을 넣은 것으로 보지 않음', a['added'] is None and a['near'] is None and a['like']['gone'] is False, a)
    put(md, '# 규칙\n- %s. 권한은 실제 동작으로 확인한다\n' % long_.replace('결과 보고', '보고'))
    b = kr()
    ok('R35', '문장을 조금 다듬어 넣었고 뒤에 다른 문장이 있어도 넣은 것으로 알아보고, 어디에 어떻게 들어갔는지 앎', b['added'] and b['file'] == md and b['near'] and b['near']['line'] == 2 and b['near']['project'] == 'shop' and '권한은' in b['near']['text'], b)
    c, d = kr('--unlike', 'kr'), kr('--like', 'kr')
    ok('R36', '"이 규칙이 아님"이라고 하면 넣은 것으로 보지 않고, 되돌리면 다시 알아봄', c['added'] is None and c['near'] is None and d['added'] and d['near'], (c, d))
    o1 = b['only']; put(md, '- %s\n' % long_); o2 = kr()['only']; put(acc, '- %s\n' % long_); o3 = kr(); put(acc, '# 규칙\n')
    ok('R42', '넣은 규칙을 어디에서 읽는지: 한 프로젝트 문서면 그 이름(다듬어 넣었어도), 계정 문서에도 있으면 모든 프로젝트', o1 == o2 == ['shop'] and o3['only'] is None and o3['added'], (o1, o2, o3['only']))
    # 넣은 뒤 짧게 고친 규칙(0.19.3): 넣은 날을 잃지 않는다
    setg = lambda **k: (lambda s: (s['groups'][0].update(k), json.dump(s, open(store, 'w', encoding='utf8'))))(json.load(open(store, encoding='utf8')))
    day = '2026-12-01T00:00:00+00:00'
    put(md, '- %s\n' % long_); setg(added=day); kr()
    put(md, '# 규칙\n- 짧게 쓴다 언제나 그렇게\n- 보이는 글은 모두 한국어로 쓴다\n'); x = kr()
    ok('R43', '넣은 규칙을 짧게 고쳐도 넣은 날이 그대로이고, 지금 줄을 보임(셀 수 있는 규칙은 종류로)', x['added'] == day and x['near'] and x['near']['line'] == 3 and x['only'] == ['shop'], x)
    put(md, '- 짧게 쓴다 언제나 그렇게\n'); x = kr()
    ok('R44', '정말 지우면 넣지 않은 것으로', x['added'] is None and x['file'] is None, x)
    keep_rule = s['groups'][0]['rule']
    put(md, '- 결과나 남은 일을 알릴 때는 첫 줄에 결론을 쓰고, 내부 용어는 쉬운 말로 풀어 쓴다\n'); setg(rule='결과나 남은 일을 알릴 때는 첫 줄에 결론을 쓰고, 내부 용어는 쉬운 말로 풀어 쓴다', added=day); kr()
    put(md, '- 첫 줄에 표를 넣고 내부 문서 번호를 쓴다\n- 알릴 때는 첫 줄에 결론을 쓰고 쉬운 말로 쓴다\n'); x = kr()
    ok('R45', '셀 수 없는 규칙도 옛 문장의 말로 줄인 줄이면 알아봄', x['added'] == day and x['near'] and x['near']['line'] == 2, x)
    put(md, '- 알릴 때는 첫 줄에 결론을 쓰고 말로 푼다\n'); x = kr()
    ok('R46', '줄인 것을 또 줄여도 이어짐', x['added'] == day, x)
    put(md, '- 첫 줄에 표를 넣고 내부 문서 번호를 쓴다\n'); x = kr()
    ok('R47', '낱말만 겹치는 다른 규칙은 이어진 것이 아님', x['added'] is None, x)
    put(md, '- 5분 넘게 걸릴 일은 먼저 알린다 그리고 기다린다\n'); setg(rule='1분 넘게 걸릴 일은 먼저 알린다 그리고 기다린다', added=day, spot=None); x = kr()
    ok('R48', '숫자를 바꾼 것은 이어진 규칙이 아님', x['added'] is None, x)
    setg(rule=keep_rule, added=None, spot=None)
    put(md, '# 규칙\n- 사람에게 보이는 글은 짧게 쓴다\n- 답은 한국어로 쓴다\n- 사람에게 보이는 글(답, 질문, 결과 보고)은 처음부터 끝까지 확인하고 한국어로 쓴다\n')
    ok('R37', '주제나 앞부분만 비슷한 줄은 넣은 것이 아님', kr()['added'] is None, kr())
    s = json.load(open(store, encoding='utf8')); close = long_.replace('결과 보고', '보고'); s['groups'][0]['like'] = dict(file=md, line=1, text=close, project='shop'); json.dump(s, open(store, 'w', encoding='utf8'))
    put(md, '- %s\n' % close)
    x = kr()
    ok('R41', '제안한 문장과 아주 비슷해도, 바꾸려던 바로 그 줄이 그대로면 아직 넣지 않은 것', x['added'] is None and x['like']['gone'] is False, x)
    s = json.load(open(store, encoding='utf8')); s['groups'][0]['rule'] = '1분 넘게 걸릴 명령은 뒤에서 돌리고 그동안 다른 일을 이어 간다'; json.dump(s, open(store, 'w', encoding='utf8'))
    put(md, '- 5분 넘게 걸릴 명령은 뒤에서 돌리고 그동안 다른 일을 이어 간다\n')
    x = kr()
    put(md, '- 1분 넘게 걸릴 명령은 뒤에서 돌리고, 그동안 다른 일을 이어서 한다\n')
    ok('R38', '숫자가 다르면 같은 규칙이 아님', x['added'] is None and kr()['added'], x)
    was = {a['id'] for a in json.load(open(store, encoding='utf8'))['asks']}
    mine = ['~/.claude/CLAUDE.md에 다음 규칙 한 줄을 넣어 줘. 같은 뜻의 규칙이 이미 있으면 새로 넣지 말고 알려 줘. 바꾸기 전에 바뀔 내용을 먼저 보여 줘.\n\n- 아무 규칙',
            '/a/dev.md 파일 16번째 줄의 규칙이 잘 지켜지지 않아 더 분명하게 바꾸려고 해. 새로 넣지 말고 그 줄을',
            'mega@m 플러그인을 계정에서는 이미 껐는데 이 프로젝트 설정에는 아직 켜져 있어.',
            'Claude Code에서 내 설정에 넣은 훅이 최근 30일 동안 9번 돌아서 약 14분을 기다렸어.\n1. 어느 훅인지, 무엇을 지키려고 있는 것인지 찾아 줘.',
            '/d/a.md 파일을 읽고, 맨 위 "이 지시서를 받은 AI에게" 규칙대로 해 줘.', '/d/a.md 파일을 읽고, 맨 위 "이 보고서를 받은 AI에게" 규칙대로 항목을 하나씩',
            '아래 진단서를 읽고 "한눈에"의 할 일을 나와 같이 진행해 줘.', '아래 진단서를 읽고 "요약"의 할 일을 나와 같이 진행해 줘.', '~/a/CLAUDE.md 문서를 정리하려고 해. 이 문서의 역할은 "프로젝트 규칙"', 'shop의 문서 3개를 정리하려고 해. 한 문서씩, 아래', '~/a/b.md 문서를 Claude Code가 저절로 읽지 않고 있어. 이', '정리하기 전으로 되돌려 줘. 사본 /a/c.md', '~/a/CLAUDE.md 문서를 정리하면서 사라진 것 같은 규칙이 있어. 다른', '여러 프로젝트에 똑같이 적힌 규칙이 있어. 전역 규칙', '긴 규칙을 나눠 줘.\n\n- 위치: ~/a/CLAUDE.md\n- 까닭: ' + '길다 ' * 300,
            '이 항목을 봐 줘. ' + '자세한 내용 ' * 100 + '그대로 둬도 되는 경우면 그렇다고 말해 줘. 아니면 바뀔 내용을 먼저',
            '- 1분 넘게 걸릴 명령은 뒤에서 돌리고 그동안 다른 일을 이어 간다']
    say(api, '왜 또 안 했어, 다음 규칙 한 줄도 안 지키네', *mine)
    v = run()[1]
    new = [a['text'] for a in json.load(open(store, encoding='utf8'))['asks'] if a['id'] not in was]
    ok('R39', '앱이 만든 글과 앱이 준 규칙을 그대로 붙여 넣은 것은 친 말로 세지 않음. 비슷한 낱말로 직접 친 말은 셈', len(new) == 1 and new[0].startswith('왜 또'), new)
    s = json.load(open(store, encoding='utf8'))
    s['asks'].append(dict(id='app1', at='2026-12-11T00:00:00+00:00', project='shop', text=mine[1][:400])); s['groups'][0]['ids'].append('app1')
    json.dump(s, open(store, 'w', encoding='utf8'))
    v = run()[1]
    ok('R40', '예전 버전이 모아 둔 앱의 글도 뺌(묶음에 들었어도)', not any('16번째' in a['text'] for a in json.load(open(store, encoding='utf8'))['asks']) and not any('16번째' in a['text'] for a in v['groups'][0]['said']), v['groups'][0]['said'])
    shutil.rmtree(root)


def main():
    root = os.path.realpath(tempfile.mkdtemp(prefix='ad-repeats-'))
    cfg, bind, work = (os.path.join(root, x) for x in ('cfg', 'bin', 'work/shop'))
    pd = os.path.join(cfg, 'projects', '-shop')
    for d in (pd, bind, work):
        os.makedirs(d)
    exe = os.path.join(bind, 'claude')
    open(exe, 'w', encoding='utf8').write(FAKE)
    os.chmod(exe, os.stat(exe).st_mode | stat.S_IXUSR)
    mode = lambda m: open(os.path.join(bind, 'mode'), 'w').write(m)
    calls = lambda: len(open(os.path.join(bind, 'calls.txt')).readlines()) if os.path.exists(os.path.join(bind, 'calls.txt')) else 0
    mode('ok')
    log = os.path.join(pd, 'a.jsonl')

    def say(day, content, **k):
        e = dict(type='user', timestamp='2026-12-%02dT01:00:00Z' % day, cwd=work, message=dict(role='user', content=content))
        e.update(k)
        open(log, 'a', encoding='utf8').write(json.dumps(e, ensure_ascii=False) + '\n')
    H = dict(origin=dict(kind='human'))
    say(1, '왜 영어로 답해? 한국어로 해 줘', **H)
    say(2, '또 영어로 답하는데?', **H)
    say(3, '결과는 표로 보여 줘', **H)
    say(4, '열쇠는 ghp_' + 'a' * 36 + ' 이고 메일은 kim@example.com, 비밀번호: qwer1234 폴더는 ' + '/Users/' + 'kimuser/work', **H)
    say(5, '이것 봐 <pasted_content id="1">붙여 넣은 회사 글</pasted_content id="1"> 어때 보여?', **H)
    say(5, '옛 기록에는 표시가 없다')                                                          # origin이 없는 옛 기록: 넣음
    say(6, '자동으로 돌린 말입니다', origin=dict(kind='sdk'))
    say(6, '자동 실행의 옛 표시입니다', promptSource='sdk')
    say(6, '메타 글입니다 아니', isMeta=True)
    say(6, '하위 에이전트에게 간 말', isSidechain=True)
    say(6, [dict(type='tool_result', tool_use_id='t', content='도구 결과 왜 안 돼')], **H)
    say(6, '<system-reminder>시스템 글 왜 안 돼</system-reminder>', **H)
    say(6, '/clear 명령', **H)
    say(6, '승인', **H)
    say(7, '비밀 프로젝트에서 한 말입니다', cwd=os.path.join(root, 'work', 'secret-app'), **H)
    open(log, 'a', encoding='utf8').write('깨진 줄 "user"\n[1, "user"]\n{"type":"user","message":"글"}\n')
    shutil.copy(log, os.path.join(pd, 'b.jsonl'))                                              # 이어서 연 세션의 복사본
    say(1, '오래전에 한 말입니다', timestamp='2026-10-01T00:00:00Z', **H)
    store = os.path.join(root, 'repeats.json')
    env = dict(os.environ, AD_CLAUDE=exe)

    def run(*a, until=UNTIL):
        p = subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'repeats.py'), '--config', cfg, '--store', store, '--until', until] + list(a), capture_output=True, text=True, env=env)
        return p.returncode, (json.loads(p.stdout.strip().splitlines()[-1]) if p.returncode == 0 else None), p.stderr
    cases = []
    ok = lambda i, name, good, got='': cases.append((i, name, bool(good), got))

    c, v, err = run()
    texts = [a['text'] for a in json.load(open(store, encoding='utf8'))['asks']]
    ok('R01', '사람이 친 말만 모음: 자동 실행·메타·하위 에이전트·도구 결과·시스템 글·명령·짧은 승인·기간 밖은 뺌, 복사본은 한 번', c == 0 and v['asks'] == 7 and len(texts) == 7
       and not any(x in ' '.join(texts) for x in ('자동', '메타', '하위', '도구 결과', '시스템', 'clear', '승인', '오래전')), (err, texts))
    masked = next((t for t in texts if t.startswith('열쇠')), '')
    ok('R02', '키·이메일·비밀번호·홈 경로는 저장할 때부터 가림, 붙여 넣은 글은 뺌', not any(x in ' '.join(texts) for x in ('ghp_', 'example.com', 'qwer1234', 'kimuser', '회사 글')) and '~/work' in masked, masked)
    ok('R03', '동의 없이는 어림 후보만: "왜 영어로"·"또 영어로"는 들고 "표로 보여 줘"는 안 듦, 묶음 없음, claude 안 부름', len(v['hints']) == 2 and v['groups'] == [] and calls() == 0, v['hints'])
    ok('R04', '저장 파일은 나만 읽음', stat.S_IMODE(os.stat(store).st_mode) == 0o600)

    c, p, _ = run('--plan-json')
    ok('R05', '계획: 보낼 수·프로젝트별 수·보낼 글이 있고 보낼 글에 프로젝트 이름 없음, claude 안 부름', c == 0 and p['n'] == 7 and {x['name']: x['n'] for x in p['projects']} == {'shop': 6, 'secret-app': 1}
       and 'secret-app' not in p['text'] and '"P2"' in p['text'] and calls() == 0, p and p['projects'])
    c, q, _ = run('--plan-json', '--exclude', 'secret-app')
    ok('R06', '프로젝트를 빼면 그 말은 보낼 글에서 빠지고 지문이 바뀜, 목록에는 남음', q['n'] == 6 and '비밀 프로젝트' not in q['text'] and q['digest'] != p['digest'] and len(q['projects']) == 2)
    c1, _, e1 = run('--run')
    c2, _, e2 = run('--run', '--yes', '--expect', p['digest'], '--exclude', 'secret-app')
    ok('R07', '동의(--yes --expect) 없이는 거절, 계획과 다르면 종료 코드 3, 둘 다 claude 안 부름', c1 not in (0, 3) and '계획' in e1 and c2 == 3 and calls() == 0, (c1, e1, c2, e2))

    before = open(store, encoding='utf8').read()
    mode('fail')
    c, _, e = run('--run', '--yes', '--expect', q['digest'], '--exclude', 'secret-app')
    mode('junk')
    c2, _, e2 = run('--run', '--yes', '--expect', q['digest'], '--exclude', 'secret-app')
    ok('R08', 'claude 실패·못 읽는 답: 까닭을 말하고 보낸 것으로 치지 않음', c and 'Not logged in' in e and c2 and '읽지 못' in e2 and open(store, encoding='utf8').read() == before and calls() == 2, (e, e2))
    mode('ok')
    c, v, e = run('--run', '--yes', '--expect', q['digest'], '--exclude', 'secret-app')
    got = open(os.path.join(bind, 'got.txt'), encoding='utf8').read()
    ok('R09', '계획에 보인 글을 그대로 보냄', c == 0 and got == q['text'] and calls() == 3, e)
    g = v['groups'][0] if v and v['groups'] else {}
    ok('R10', '묶음은 2번 이상 말한 것만, 보내지 않은 번호·한 마디를 두 묶음에 넣은 것·이상한 값은 버림', len(v['groups']) == 1 and g['n'] == 2 and [x['text'][:5] for x in g['said']] == ['왜 영어로', '또 영어로'], v['groups'])
    p2 = run('--plan-json')[1]
    ok('R11', '보낸 말은 다시 보내지 않고, 뺀 프로젝트의 말만 새 말로 남음', v['new'] == 1 and p2['n'] == 1 and '이미 있는 묶음: [{' in p2['text'])
    ok('R12', '규칙을 아직 안 넣음: 넣은 날·파일 없음', g['added'] is None and g['file'] is None)

    md = os.path.join(work, 'CLAUDE.md')
    open(md, 'w', encoding='utf8').write('# 규칙\n- 사람에게 보이는 답은 **모두 한국어로** 쓴다.\n')
    c, v, _ = run()
    g = v['groups'][0]
    ok('R13', '규칙을 넣으면 알아봄(굵은 글씨·마침표가 달라도), 그 뒤에 확인한 말이 없으면 확인 0개', g['file'] == md and g['added'] == '2026-12-20T00:00:00+00:00' and g['after'] == 0 and g['checked'] == 0, g)
    say(21, '왜 다시 영어로 답해?', **H)
    say(22, '다음 작업을 시작해 줘', **H)
    L = '2026-12-25T00:00:00Z'
    c, v, _ = run(until=L)
    ok('R14', '넣은 뒤 새 말은 묶기 전이라 아직 확인 안 됨(잘 지켜진다고 하지 않음)', v['groups'][0]['checked'] == 0 and v['new'] == 3 and v['groups'][0]['added'].startswith('2026-12-20'), v['groups'][0])
    p = run('--plan-json', until=L)[1]
    c, v, _ = run('--run', '--yes', '--expect', p['digest'], until=L)
    g = v['groups'][0]
    ok('R15', '다시 묶으면 같은 묶음에 더하고, 넣은 뒤 또 말한 1번을 셈', len(v['groups']) == 1 and g['n'] == 3 and g['after'] == 1 and g['checked'] == 2 and v['new'] == 0, g)
    c, _, e = run('--run', '--yes', '--expect', run('--plan-json', until=L)[1]['digest'], until=L)
    ok('R16', '보낼 말이 없으면 보내지 않음', c and '보낼 말이 없습니다' in e and calls() == 4, e)
    v = run('--hide', g['key'], until=L)[1]
    w = run('--show', g['key'], until=L)[1]
    ok('R17', '숨기기와 되돌리기', v['groups'][0]['hidden'] and not w['groups'][0]['hidden'])
    os.unlink(md)
    ok('R18', '규칙을 지우면 다시 "아직 안 넣음"', run(until=L)[1]['groups'][0]['added'] is None)
    shutil.rmtree(pd)
    v = run(until='2027-12-01T00:00:00Z')[1]
    ok('R19', '대화 기록이 지워져도 묶음에 든 말은 남고, 나머지 오래된 말은 지움', v['asks'] == 3 and v['groups'][0]['n'] == 3, v['asks'])
    open(store, 'w').write('{깨짐')
    v = run()[1]
    ok('R20', '저장 파일이 깨졌거나 기록 폴더가 없어도 빈 결과', v == dict(at=None, made=v.get('made'), asks=0, new=0, hints=[], groups=[]) and v['made'][:4].isdigit(), v)
    a = [dict(id=str(i), at='2026-12-01T00:00:00', project='p', text='가' * R.ASK_MAX) for i in range(200)]
    s, later = R.pick(dict(asks=a, sent=[]))
    ok('R21', '너무 많으면 새 말부터 담고 나머지 수를 알림', s[-1]['id'] == '199' and len(s) + later == 200 and later > 0 and sum(len(x['text']) for x in s) <= R.SEND_MAX, (len(s), later))

    shutil.rmtree(root)
    rules_case(ok)
    bad = [x for x in cases if not x[2]]
    for i, name, good, got in cases:
        print('%s %s %s%s' % ('✓' if good else '✗', i, name, '' if good else '\n    나온 것: %s' % (got,)))
    print('%d/%d' % (len(cases) - len(bad), len(cases)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
