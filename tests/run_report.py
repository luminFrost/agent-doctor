#!/usr/bin/env python3
"""진단서(report.py) 시험: 답을 아는 가짜 PC 결과(구조 시험이 만든 것)로 진단서를 그려 숫자가 결과와 같은지, 기준(docs/plan/criteria.html)대로인지 본다.
B1 부른 기록과 저절로 돈 기록을 나눔 · B2 결론 순서는 매번 실리는 글자로만(가중치 없음) · B7 사분면은 매번 실리는 문서·기억만 · Q1 만든 기록 없는 skill 표시 ·
Q2 토큰은 실측 때만 · V6 진단서 숫자 = 결과 값 · 빈 PC·글 이스케이프.
  python3 tests/run_report.py   → 하나라도 틀리면 종료 코드 1"""
import copy, json, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import report


def main():
    tmp = tempfile.mkdtemp(prefix='ad-report-')
    dump = os.path.join(tmp, 'r.json')
    p = subprocess.run([sys.executable, os.path.join(HERE, 'run_structure.py')], env=dict(os.environ, AD_DUMP=dump), capture_output=True, text=True)
    if p.returncode != 0 or not os.path.exists(dump):
        print('실패 전제: 구조 시험이 가짜 PC 결과를 만들지 못함\n' + p.stdout[-2000:] + p.stderr[-2000:])
        sys.exit(1)
    R = json.load(open(dump, encoding='utf8'))
    P = R.pop('_paths')
    out = os.path.join(tmp, 'rx.html')
    h = report.render(copy.deepcopy(R), out)
    text = re.sub(r'<[^>]+>', ' ', h)
    S, T = R['scan'], R['structure']
    cases = []
    cases.append(('R01', '전제: 가짜 PC 결과에 사람 세션·훅·켠 플러그인·안 쓰는 항목이 있음', S['sessions'] == 4 and len(T['hook_list']) == 7 and any(x['kind'] == 'idle' for x in R['rx'])))
    cases.append(('R02', '진단서 숫자 = 결과 값: 사람 세션 수, 훅 수, 플러그인 수, MCP 서버 수',
                  ('사람 세션 %d개' % S['sessions']) in text and ('훅 %d개' % len(T['hook_list'])) in text
                  and ('플러그인 총 %d개' % len(T['plugins'])) in text and ('MCP 서버 총 ' in text)))
    cases.append(('R03', '진단서 경로가 Claude에게 붙여 넣을 글에 들어감', out in h))
    cases.append(('R04', '토큰 어림은 보이지 않음(실측 기록의 "첫 답 전 토큰"만)', '≈' not in h and '어림' not in text.replace('Claude 어림', '')))
    # B2: 막힘이 아주 많지만 목록 글자가 적은 플러그인이 있어도 결론은 목록 글자가 큰 쪽
    R2 = copy.deepcopy(R)
    R2['structure']['plugins'].append(dict(name='zz', on=True, ids=['zz@m'], paths=['/없는/zz'], kinds={'skill': 1}, mcp=0, hooks=0, files={}, mcp_names=[]))
    R2['scan']['start_size']['per_source']['plugin:zz'] = dict(skills=1, agents=0, chars=1, tools=0, sessions=1)
    R2['rx'].append(dict(kind='block', title='막는 글', count=9999, found_in=['/없는/zz/hook.js'], by_tool=[], by_project=[], registered=[], recent=[], note='', limits=''))
    h2 = report.render(R2, out)
    cases.append(('R05', '결론 순서는 매번 실리는 목록 글자로만(막힘에 가중치를 주지 않음)', '가 pl 플러그인입니다' in h2 and 'zz 플러그인입니다' not in h2))
    # B1: 안 쓰는 항목에 "부른 기록"과 "저절로 돈 기록(훅 실행)"을 나눠 보임 — pl은 부른 기록 0, 훅 실행 2(같은 명령이 여러 곳인 실행은 빼고)
    R6 = copy.deepcopy(R)                             # pl보다 목록이 큰 플러그인이 있어 pl이 "안 쓰는 것" 카드로 감
    R6['structure']['plugins'].append(dict(name='big2', on=True, ids=['big2@m'], paths=['/없는/big2'], kinds={'skill': 9}, mcp=0, hooks=0, files={}, mcp_names=[]))
    R6['scan']['start_size']['per_source']['plugin:big2'] = dict(skills=9, agents=0, chars=1000, tools=0, sessions=1)
    m = re.search(r'<tr data-src="plugin:pl">(.*?)</tr>', report.render(R6, out))
    cases.append(('R06', '안 쓰는 항목: 부른 기록 0 · 저절로 돈 기록(훅 실행) 2번', bool(m) and '훅 실행 2번' in m.group(1)))
    # B7: 사분면은 매번 실리는 문서와 기억만 — 계정 곳의 문서 수 = 계정의 매번 실리는 문서 수
    C = P['C']
    docs = R['content']['docs']
    acct = [d for d in docs if d['path'].startswith(C + '/') and '/projects/' not in d['path'] and d['load'] == 'always']
    t = re.search(r'<title>계정\(~?[^—<]*?\) — 문서 (\d+)개', h)
    rest = h.split('부를 때 읽는', 1)[1] if '부를 때 읽는' in h else ''
    cases.append(('R07', '사분면은 매번 실리는 문서·기억만(skill·agent·명령은 "부를 때 읽는" 목록으로 따로)', bool(t) and int(t.group(1)) == len(acct) and 'skills/s1/SKILL.md' in rest))
    s1 = os.path.join(C, 'skills', 's1', 'SKILL.md')
    row = re.search(r'<tr data-doc="%s">(.*?)</tr>' % re.escape(s1), h)
    cases.append(('R08', '만든 기록이 없는 skill도 넣고 "기록 없음" 표시', bool(row) and '기록 없음' in row.group(1)))
    # 빈 PC: 켠 플러그인·훅·안 쓰는 항목·문서가 없어도 그려짐
    R3 = copy.deepcopy(R)
    R3['structure']['plugins'] = []
    R3['structure']['hook_list'] = []
    R3['structure']['mcp_list'] = []
    R3['rx'] = []
    R3['content'] = dict(docs=[], dups=[])
    R3['scan']['start_size']['per_source'] = {}
    try:
        h3 = report.render(R3, out)
        ok3 = '<h1>' in h3
    except Exception as ex:          # 그리다 멈추면 실패
        ok3 = False
        print('빈 PC 그리기 오류:', repr(ex))
    cases.append(('R09', '빈 PC(켠 플러그인·훅·문서 없음)도 진단서가 그려짐', ok3))
    R4 = copy.deepcopy(R)
    R4['review'] = dict(suggestions=[dict(type='merge', title='<script>alert(1)</script>', why='x', change='y', effect='z', quotes=[dict(file=s1, text='<b>굵게</b>')])], dropped=0, dropped_quotes=0, skipped=[])
    h4 = report.render(R4, out)
    cases.append(('R10', 'Claude 제안의 글은 이스케이프(진단서에 스크립트가 들어가지 않음)', '<script>alert' not in h4 and '&lt;script&gt;' in h4))
    R5 = copy.deepcopy(R)
    R5['measure'] = dict(base=10000, base_runs=[10000, 10000], stable=True, rows=[dict(source='plugin:pl', runs=[7000, 7000], saved=3000, why=None)])
    h5 = report.render(R5, out)
    R5['measure'].update(base=44403, base_runs=[41155, 47652], stable=False)
    R5['measure']['rows'][0].update(saved=None, why='기준 실행 두 번이 2% 넘게 다름', runs=[36997, 36999])
    h5b = report.render(R5, out)
    cases.append(('R11', '실측 결과(기준 Q3): 끈 설정의 첫 답 전 토큰 10,000 → 7,000(−3,000)을 실측으로 보이고, 못 잰 것은 이유와 잰 값을 그대로 보임',
                  '10,000' in h5 and '7,000' in h5 and '−3,000' in h5 and '실측' in h5 and '기준 실행 두 번이 2% 넘게 다름' in h5b and '−3,000' not in h5b
                  and all(x in h5b for x in ('41,155', '47,652', '36,997', '36,999'))))
    fails = 0
    for cid, desc, ok in cases:
        print(('통과' if ok else '실패'), cid, desc)
        fails += not ok
    print('%d/%d 통과' % (len(cases) - fails, len(cases)))
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
