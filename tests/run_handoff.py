#!/usr/bin/env python3
"""급한 것 가리기·AI에게 넘기는 지시서·그대로 두기로 한 것 시험: python3 tests/run_handoff.py"""
import json, os, re, shutil, subprocess, sys, tempfile
sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W = os.path.realpath(tempfile.mkdtemp(prefix='ad-handoff-'))
H = os.path.join(W, 'home')
P = os.path.join(H, 'work', 'shop')
RES = []


def ok(i, d, c, note=''):
    RES.append(bool(c))
    print(('통과' if c else '실패'), i, d + ('' if c else f' | {str(note)[:500]}'))


def put(rel, text, base=P):
    f = os.path.join(base, rel)
    os.makedirs(os.path.dirname(f), exist_ok=True)
    open(f, 'w', encoding='utf8').write(text)
    return f


def talk(reads=()):
    """대화 기록: 문서를 읽고, reads에 든 파일은 읽다가 실패한다"""
    T = '2026-12-20T01:00:00.000Z'
    ls = [{'type': 'user', 'cwd': P, 'timestamp': T, 'message': {'role': 'user', 'content': '문서 보고 고쳐 줘'}}]
    for n, f in enumerate([os.path.join(P, 'docs', 'plan.md')] + list(reads)):
        bad = f in reads
        ls.append({'type': 'assistant', 'cwd': P, 'timestamp': T, 'message': {'id': f'm{n}', 'usage': {'input_tokens': 1, 'output_tokens': 1}, 'content': [{'type': 'tool_use', 'id': f't{n}', 'name': 'Read', 'input': {'file_path': f}}]}})
        ls.append({'type': 'user', 'cwd': P, 'timestamp': T, 'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': f't{n}', 'is_error': bad, 'content': 'File does not exist.' if bad else 'ok'}]}})
    d = os.path.join(H, '.claude', 'projects', re.sub(r'[^A-Za-z0-9]', '-', P))
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, 't.jsonl'), 'w', encoding='utf8').write('\n'.join(json.dumps(x, ensure_ascii=False) for x in ls))


def scan(ign=None):
    out = os.path.join(W, 'out')
    shutil.rmtree(out, ignore_errors=True)
    a = [sys.executable, os.path.join(ROOT, 'agent_doctor.py'), '--out', out]
    if ign is not None:
        put('ign.json', json.dumps(ign, ensure_ascii=False), W)
        a += ['--ignore', os.path.join(W, 'ign.json')]
    r = subprocess.run(a, env=dict(os.environ, HOME=H), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.load(open(os.path.join(out, 'plan.json'), encoding='utf8')), open(os.path.join(out, 'ai-report.md'), encoding='utf8').read()


def of(plan, name, kind):
    return next((r for r in plan['rows'] if r['kind'] == kind and r['path'].endswith(name)), {})


LINE = '- 배포 전에는 확인 목록을 본다 (지난번에 %d번 실패했다).\n'
os.makedirs(os.path.join(H, '.claude'))
put('CLAUDE.md', '# 규칙\n- 배포 순서는 `docs/deploy-steps.md`를 본다\n')
put('docs/plan.md', '# 계획\n- 화면 코드는 `src/old-screen.ts`에 있다\n')
put('.claude/rules/short.md', '# 짧은 규칙\n' + LINE % 3)
put('.claude/rules/heavy.md', '# 긴 규칙\n' + ''.join(f'- 규칙 {i}: {"확인할 것을 빠짐없이 적는다 " * 4}(지난번에 {i + 2}번 실패했다).\n' for i in range(15)))
put('package.json', '{"scripts":{}}')
subprocess.run(['git', 'init', '-q', P], check=True)
talk()
p1, am = scan()
rule, doc = of(p1, 'CLAUDE.md', 'missing'), of(p1, 'plan.md', 'missing')
ok('H01', '늘 읽는 규칙이 없는 파일을 가리키면 조치 필요', rule.get('g') == 0, rule.get('g'))
ok('H02', '문서 속 없는 경로가 한 번도 실패한 적이 없으면 참고이고, 실패한 적이 없다고 말함', doc.get('g') == 4 and '실제로 실패한 적은 없습니다' in doc.get('problem', ''), (doc.get('g'), doc.get('problem')))
gone = os.path.join(P, 'src', 'old-screen.ts')
talk([gone])
p2, _ = scan()
d2 = of(p2, 'plan.md', 'missing')
ok('H03', '같은 문서라도 Claude가 실제로 읽다 실패했으면 조치 필요이고, 번호는 그대로', d2.get('g') == 0 and d2.get('fails') == 1 and d2.get('id') == doc.get('id') and '실패한 적은 없습니다' not in d2.get('problem', ''), (d2.get('g'), d2.get('fails')))
sh, hv = of(p1, 'short.md', 'hist'), of(p1, 'heavy.md', 'hist')
ok('H04', '지난 일 기록은 덜어 낼 양이 많을 때만 확인 권장, 몇 줄이면 참고', sh.get('g') == 4 and hv.get('g') == 2 and hv.get('ch') >= 1000, (sh.get('g'), hv.get('g'), hv.get('ch')))
ok('H05', '지시서에는 급한 것·권하는 것만 들어가고 참고로 내려간 것은 빠짐', rule['id'] in am and hv['id'] in am and doc['id'] not in am and sh['id'] not in am)

talk()
kept = lambda r, **k: dict(ids=[r['id']], items=[dict(id=r['id'], by='ai', sig=r['sig'], size=r['size'], **k)])
p3, a3 = scan(kept(hv))
ok('H06', 'Claude가 그대로 두기로 한 것은 다음 검사의 목록과 지시서에서 빠지고 숨긴 것으로 셈', not of(p3, 'heavy.md', 'hist') and hv['id'] not in a3 and p3['ignored_ids'] == [hv['id']] and p3['back_ids'] == [])
f = os.path.join(P, '.claude', 'rules', 'heavy.md')
was = open(f, encoding='utf8').read()
open(f, 'w', encoding='utf8').write(was.replace('# 긴 규칙\n', '# 긴 규칙\n- 관계없는 새 규칙을 한 줄 더한다\n'))
p4, _ = scan(kept(hv))
ok('H07', '그 파일의 다른 줄만 바뀌었으면 여전히 나오지 않음', not of(p4, 'heavy.md', 'hist') and not p4['back_ids'], p4['back_ids'])
open(f, 'w', encoding='utf8').write(was + LINE % 9)
p5, _ = scan(kept(hv))
ok('H08', '같은 문제의 새 줄이 생기면 다시 나오고, 다시 나왔다고 알림', of(p5, 'heavy.md', 'hist').get('id') == hv['id'] and p5['back_ids'] == [hv['id']] and not p5['ignored_ids'], p5['back_ids'])
p6, _ = scan(dict(ids=[hv['id']], items=[dict(id=hv['id'], name='x')]))
ok('H09', '사람이 직접 숨긴 것은 내용이 달라져도 계속 숨김', not of(p6, 'heavy.md', 'hist') and not p6['back_ids'])
open(f, 'w', encoding='utf8').write(was)
talk([gone])
p7, _ = scan(kept(doc))
ok('H10', '그대로 두기로 한 문서를 그 뒤 실제로 읽다 실패하면 다시 나옴', of(p7, 'plan.md', 'missing').get('g') == 0 and p7['back_ids'] == [doc['id']], p7['back_ids'])
put('CLAUDE.md', '# 규칙\n' + ''.join(f'- 규칙 {i}번을 지킨다\n' for i in range(249)))
lg = of(scan()[0], 'CLAUDE.md', 'long')
put('CLAUDE.md', '# 규칙\n' + ''.join(f'- 규칙 {i}번을 지킨다\n' for i in range(255)))
a = scan(kept(lg))[0]
put('CLAUDE.md', '# 규칙\n' + ''.join(f'- 규칙 {i}번을 지킨다\n' for i in range(300)))
b = scan(kept(lg))[0]
ok('H11', '긴 규칙은 몇 줄 늘어난 것으로는 다시 나오지 않고, 열에 하나 넘게 늘면 다시 나옴', lg.get('size') == 250 and not of(a, 'CLAUDE.md', 'long') and of(b, 'CLAUDE.md', 'long').get('size') == 301, (lg.get('size'), a['back_ids'], b['back_ids']))
head = am.split('## 항목')[0]
ok('H12', '지시서 규칙: 한 번만 묻기·허락 전에는 바꾸지 않기·쉬운 말·결과를 이 파일에 적기·커밋하지 않기가 있고, 한 항목씩 승인받으라는 옛 규칙은 없음',
   all(x in head for x in ('한 번만 묻는다', '허락받기 전에는 아무것도 바꾸지 않는다', '쉬운 말로 짧게', '결과를 이 파일에 적는다', '커밋·푸시는 하지 않는다', '추천대로', '더 하실 일')) and '한 항목씩' not in head)
shutil.rmtree(W)
print(f'{sum(RES)}/{len(RES)} 통과')
sys.exit(0 if all(RES) else 1)
