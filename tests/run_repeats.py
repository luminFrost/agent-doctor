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
en = [r['id'] for r in rows if '영어' in r['text']]
g = [{'key': known[0]['key'] if known else '', 'title': '영어로 답함', 'rule': '사람에게 보이는 답은 모두 한국어로 쓴다', 'scope': 'account', 'ids': en + ['nope']}]
if not known:
    g += [{'key': '', 'title': '하나뿐', 'rule': '한 번만 말한 것', 'scope': 'account', 'ids': [r['id'] for r in rows if '표로' in r['text']]},
          {'key': '', 'title': '겹침', 'rule': '이미 다른 묶음에 든 말', 'scope': 'account', 'ids': en}, '이상한 값', {'ids': '글'}]
print(json.dumps({'result': '답입니다 ' + json.dumps({'groups': g}, ensure_ascii=False)}))
'''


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
    bad = [x for x in cases if not x[2]]
    for i, name, good, got in cases:
        print('%s %s %s%s' % ('✓' if good else '✗', i, name, '' if good else '\n    나온 것: %s' % (got,)))
    print('%d/%d' % (len(cases) - len(bad), len(cases)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
