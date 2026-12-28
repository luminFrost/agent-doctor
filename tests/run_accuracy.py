#!/usr/bin/env python3
"""조치 필요의 정확도 시험(실사용 피드백 0.18.4): 없을 수 있는 파일, skill 설명, 지난 결정, 동기화 부작용, 도구가 만든 파일, 버전이 다른 비교, 숨김이 풀리는 기준.
  python3 tests/run_accuracy.py   → 하나라도 틀리면 종료 코드 1"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
res = []


def ok(i, desc, cond, note=''):
    res.append(bool(cond))
    print('%s %s %s%s' % ('✓' if cond else '✗', i, desc, '' if cond else ' | %s' % (str(note)[:900],)))


SKILL = '---\nname: %s\ndescription: %s\n---\n# %s\n%s\n'


def main():
    home = os.path.realpath(tempfile.mkdtemp(prefix='ad-acc-'))
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(HOME=home, GIT_CONFIG_NOSYSTEM='1')
    shop, syn = home + '/w/shop', home + '/.claude/skills/synced/b1'

    def put(p, t):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'w', encoding='utf8').write(t)

    def git(d, *a):
        r = subprocess.run(['git', '-C', d, '-c', 'user.name=n', '-c', 'user.email=n@example.com', *a], capture_output=True, text=True, env=env)
        assert r.returncode == 0, r.stderr
    put(shop + '/.gitignore', 'local.json\n')
    put(shop + '/CLAUDE.md', '# 규칙\n- `docs/really-gone.md`를 먼저 읽는다\n- Create a summary from `docs/source-gone.md` every week\n- 결과는 `docs/made-later.md`에 적어 둔다\n- 개인 설정은 `conf/local.json`에 있다\n' + ''.join('- 규칙 %d번 문장은 서로 다르게 적는다 %s\n' % (i, chr(0xac00 + i * 37) * 6) for i in range(30)))
    long_ = '# 규칙\n' + ''.join('- 긴 규칙 %d번 문장이다 %s\n' % (i, chr(0xac00 + i * 26) * 7) for i in range(420))
    both = 'Always answer with the shop name first and then list every order number in a table.'
    same = 'When the user input is empty stop here and report the error to the user without guessing anything else.'
    body = ('- Check if `.kit/ext.yml` exists in the project root.\n- If the YAML cannot be parsed, tell the user that `.kit/ext.yml` could not be read.\n'
            '- Persist the chosen directory to `.kit/feature.json`.\n- Read `.kit/feature.json` again before the next step.\n%s\n' % same)
    put(shop + '/.claude/skills/kit-plan/SKILL.md', SKILL % ('kit-plan', 'plan work', 'Plan', body))
    put(shop + '/.claude/skills/kit-tasks/SKILL.md', SKILL % ('kit-tasks', 'make tasks', 'Tasks', body))
    put(shop + '/.claude/skills/idle/SKILL.md', SKILL % ('idle', 'never used', 'Idle', '- Open `docs/idle-gone.md` first.\n' + both))
    put(shop + '/.claude/skills/busy/SKILL.md', SKILL % ('busy', 'often used', 'Busy', '- Open `docs/busy-gone.md` first.\n' + both))
    put(shop + '/.kit/integrations/claude.manifest.json', json.dumps(dict(files={'.claude/skills/kit-plan/SKILL.md': 'x', '.claude/skills/kit-tasks/SKILL.md': 'x'})))
    put(shop + '/web/CLAUDE.md', '- 화면은 `.claude/skills/busy/SKILL.md`를 따른다\n')
    put(shop + '/web/a.js', '1\n')
    put(home + '/w/mall/CLAUDE.md', open(shop + '/CLAUDE.md').read().replace('규칙', '약속').replace('`', ''))
    for d in (shop, shop + '/web', home + '/w/mall'):
        git(d, 'init', '-q', '-b', 'main')
    git(home + '/w/mall', 'add', '-A')
    git(home + '/w/mall', 'commit', '-q', '-m', 'a')
    git(home + '/w/mall', 'worktree', 'add', '-q', '-b', 'old', home + '/w/mall-old')
    put(home + '/w/mall-old/CLAUDE.md', long_)
    for n in ('used', 'spare1', 'spare2'):
        put('%s/%s/SKILL.md' % (syn, n), SKILL % (n, 'synced ' + n, n, '본문'))

    def talk(name, cwd, day, skill=None, n=6):
        d = home + '/.claude/projects/' + name
        os.makedirs(d, exist_ok=True)
        with open('%s/%s-%d.jsonl' % (d, name, day), 'w', encoding='utf8') as fh:
            for i in range(n):
                at = '2026-12-%02dT0%d:00:00Z' % (day, i)
                fh.write(json.dumps(dict(type='user', timestamp=at, cwd=cwd, origin=dict(kind='human'), uuid='%s%d-%d' % (name, day, i), message=dict(role='user', content='일해 줘 %d' % i))) + '\n')
                c = [dict(type='text', text='했습니다')] + ([dict(type='tool_use', id='t%s%d%d' % (name, day, i), name='Skill', input=dict(skill=skill))] if skill and i < 3 else [])
                fh.write(json.dumps(dict(type='assistant', timestamp=at, cwd=cwd, uuid='a%s%d-%d' % (name, day, i), message=dict(role='assistant', id='m%s%d%d' % (name, day, i), content=c, usage=dict(input_tokens=10, output_tokens=5)))) + '\n')
    for d in range(10, 18):
        talk('shop', shop, d, 'busy' if d % 2 else 'used')
        talk('old', home + '/w/mall-old', d)
        talk('web', shop + '/web', d)
    n = [0]

    def scan(ignore=None, compare=None):
        n[0] += 1
        out = '%s/out%d' % (home, n[0])
        ig = home + '/ignore.json'
        json.dump(ignore or {}, open(ig, 'w'))
        r = subprocess.run([sys.executable, '-B', ROOT + '/agent_doctor.py', '--out', out, '--ignore', ig, '--until', '2026-12-20T00:00:00Z'] + (['--compare', compare] if compare else []), capture_output=True, text=True, env=env, cwd=home)
        assert r.returncode == 0, r.stderr[-1500:]
        return out, json.load(open(out + '/plan.json', encoding='utf8'))
    out, p = scan()
    rows = p['rows']
    miss = {r['path'].replace(home, ''): r for r in rows if r['kind'] == 'missing'}
    names = json.dumps([r['problem'] for r in miss.values()], ensure_ascii=False)
    ok('Q00', '전제: 정말 없는 파일(읽어서 쓰라는 것 포함)은 여전히 조치 필요로 잡는다', 'docs/really-gone.md' in names and 'docs/source-gone.md' in names and miss['/w/shop/CLAUDE.md']['g'] == 0, names)
    ok('Q01', '조건문에 한 번 나온 경로는 같은 파일의 다른 줄에서도 없어도 되는 파일', '.kit/ext.yml' not in names, names)
    ok('Q02', '만들어 쓰는 파일(Persist … to)은 없는 것이 정상', '.kit/feature.json' not in names and 'made-later' not in names, names)
    ok('Q03', '.gitignore에 걸린 파일은 없는 파일로 지적하지 않는다', 'local.json' not in names, names)
    ok('Q04', '하위 폴더의 지시 문서는 위 폴더의 .claude/skills도 찾는다', 'busy/SKILL.md' not in names, names)
    idle, busy = miss.get('/w/shop/.claude/skills/idle/SKILL.md'), miss.get('/w/shop/.claude/skills/busy/SKILL.md')
    ok('Q05', '안 쓰는 skill의 없는 파일은 참고, 쓰는 skill은 조치 필요', idle and busy and idle['g'] == 4 and busy['g'] == 0, (idle and idle['g'], busy and busy['g']))
    ok('Q06', 'skill 본문을 "대화를 시작할 때마다 읽는 규칙"이라고 하지 않는다', busy and '시작할 때마다' not in busy['problem'] and 'skill을 쓸 때' in busy['problem'] and '시작할 때마다' in miss['/w/shop/CLAUDE.md']['problem'], busy and busy['problem'])
    dup = [r for r in rows if r['kind'] == 'dup']
    ok('Q07', '설치 도구가 만든 파일끼리 겹친 것은 뺀다', not [r for r in dup if 'kit-' in r['show']], [(r['g'], r['show']) for r in dup])
    dup = [r for r in dup if 'shop name first' in r['show']]
    ok('Q07b', '서로 다른 skill의 같은 문장은 지우라고 하지 않고 참고로만', len(dup) == 1 and dup[0]['g'] == 4 and '지우세요' not in dup[0]['todo'] and '지움' not in dup[0]['show'] and '그대로' in ' '.join(dup[0]['steps']), [(r['g'], r['todo'], r['steps'], r['prompt']) for r in dup])
    if '--upto' in sys.argv:
        return
    s = next(r for r in rows if r['kind'] == 'synced')
    ok('Q08', '동기화를 끄면 함께 꺼지는 쓰는 skill을 말하고, 하나씩 끄라고만 권한다', 'used' in s['problem'] and not any('syncClaudeAiSkills' in x and '넣어' in x for x in s['steps']) and 'syncClaudeAiSkills' not in s['prompt'], (s['problem'], s['steps'], s['prompt']))
    lg = next((r for r in rows if r['kind'] == 'long' and 'mall-old' in r['path']), None)
    ok('Q09', '긴 규칙 파일이 옛 작업 폴더의 것이면, 이미 짧은 본 폴더를 알려 준다', lg and '~/w/mall/CLAUDE.md' in lg['problem'] and '35줄' in lg['problem'], lg and lg['problem'])

    keep = lambda r, **k: dict(ids=[r['id']], items=[dict(dict(id=r['id'], name='x', by='ai', why='<필요함>', added='2026-12-18', sig=r['sig'], size=r['size']), **k)])
    m = miss['/w/shop/CLAUDE.md']
    put(shop + '/CLAUDE.md', open(shop + '/CLAUDE.md').read().replace('- 개인', '- `docs/two-gone.md`도 본다\n- 개인'))
    _, p2 = scan()
    m2 = next(r for r in p2['rows'] if r['path'] == m['path'] and r['kind'] == 'missing')
    ok('Q10', '없는 파일이 늘어도 번호는 그 파일의 것 그대로', m2['id'] == m['id'] and len(m2['sig']) == len(m['sig']) + 1, (m['id'], m2['id']))
    _, p3 = scan(keep(m2))
    put(shop + '/docs/two-gone.md', 'x\n')
    _, p4 = scan(keep(m2))
    gone = lambda p, r: r['id'] not in [x['id'] for x in p['rows']]
    ok('Q11', '여럿 가운데 일부만 고쳐도 그대로 두기로 한 나머지는 다시 나오지 않는다', gone(p3, m2) and gone(p4, m2) and not p4['back_ids'], p4['back_ids'])
    os.remove(shop + '/docs/two-gone.md')
    o5, p5 = scan(keep(m))
    ai = open(o5 + '/ai-report.md', encoding='utf8').read()
    ok('Q12', '없는 파일이 새로 늘면 다시 보이고, 지난 결정과 이유를 함께 적는다', p5['back_ids'] == [m['id']] and '2026-12-18에 그대로 두기로 함' in ai and '필요함' in ai, (p5['back_ids'], [l for l in ai.split('\n') if '2026-12-18' in l]))
    _, p5b = scan(dict(keep(m), items=[dict(id=m['id'], sig=m['sig'], size=0, added='2026-12-18')]))
    ok('Q13', '사람이 숨긴 것도 없는 파일이 새로 늘면 다시 보인다', p5b['back_ids'] == [m['id']], p5b['back_ids'])
    lgk = dict(ids=[lg['id'], dup[0]['id']], items=[dict(id=lg['id'], name='x', todo='y', added='2026-12-10'), dict(id=dup[0]['id'], by='ai', added='2026-12-10')])
    try:
        _, p5c = scan(lgk)
    except AssertionError as e:
        p5c = dict(rows=[lg], back_ids=str(e))
    ok('Q13b', '예전 숨김 항목(지문 없음)이 있어도 검사가 멈추지 않고 그대로 숨긴다', gone(p5c, lg) and gone(p5c, dup[0]) and not p5c['back_ids'], p5c['back_ids'])
    old = m2['was_id']
    _, p6 = scan(dict(ids=[old], items=[dict(id=old, by='ai', why='둠', added='2026-12-10', sig=[], size=0)]))
    ok('Q14', '예전 버전의 번호로 숨긴 것도 이어서 숨기고, 새 번호를 알려 준다', gone(p6, m2) and p6['moved_ids'].get(old, {}).get('id') == m2['id'] and p6['moved_ids'][old]['sig'] == m2['sig'], p6.get('moved_ids'))
    _, p7 = scan(keep(s))
    put('%s/spare3/SKILL.md' % syn, SKILL % ('spare3', 'new', 'x', '본문'))
    _, p8 = scan(keep(s))
    ok('Q15', '안 쓰는 동기화 skill이 늘면 다시 보인다', gone(p7, s) and p8['back_ids'] == [s['id']], (p7['back_ids'], p8['back_ids']))
    _, p9 = scan(keep(s, sig=[]))
    ok('Q16', '예전 버전에서 숨긴 동기화 항목은 지금 이름을 기억하기만 한다', gone(p9, s) and p9['moved_ids'].get(s['id'], {}).get('sig'), p9.get('moved_ids'))

    # 버전이 다른 비교
    prev = json.load(open(out + '/plan.json', encoding='utf8'))
    base = dict(prev['rows'][0], g=0, kind='missing')
    prev.update(version='0.1.0', now=time.strftime('%Y-%m-%dT%H:%M', time.localtime(time.time() + 120)))
    prev['rows'] = [dict(base, id='aaaaaaaaaaaa', path=shop + '/web/CLAUDE.md'), dict(base, id='bbbbbbbbbbbb', path=shop + '/no-such.md')]
    json.dump(prev, open(out + '/plan.json', 'w'))
    o10, p10 = scan(compare=out)
    page = open(o10 + '/index.html', encoding='utf8').read()
    ok('Q17', '버전이 바뀌면 손대지 않은 파일의 항목은 고친 것이 아니라 기준이 바뀐 것으로', p10['same_file_ids'] == ['aaaaaaaaaaaa'] and '0.1.0' in page and '판정 기준이 바뀐 것' in page, (p10.get('same_file_ids'), '0.1.0' in page))
    o11, p11 = scan(dict(ids=[r['id'] for r in p10['rows'] if r['g'] <= 2]))
    page = open(o11 + '/index.html', encoding='utf8').read()
    ok('Q18', '급한 것이 없으면 먼저 볼 곳을 억지로 채우지 않는다', '지금 할 일이 없습니다' in page and '먼저 볼 3곳</h2><ol>' not in page)
    shutil.rmtree(home)
    print('%d/%d' % (sum(res), len(res)))
    sys.exit(0 if all(res) else 1)


if __name__ == '__main__':
    main()
