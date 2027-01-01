#!/usr/bin/env python3
"""진단서(report.py) 시험: 답을 아는 가짜 PC 결과(구조 시험이 만든 것)로 진단서를 그려 숫자가 결과와 같은지, 기준(docs/plan/criteria.html)대로인지 본다.
B1 부른 기록과 저절로 돈 기록을 나눔 · B2 결론 순서는 매번 실리는 글자로만(가중치 없음) · B7 사분면은 매번 실리는 문서·기억만 · Q1 만든 기록 없는 skill 표시 ·
Q2 토큰은 실측 때만 · V6 진단서 숫자 = 결과 값 · 빈 PC·글 이스케이프.
  python3 tests/run_report.py   → 하나라도 틀리면 종료 코드 1"""
import copy, html, json, os, re, subprocess, sys, tempfile, time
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
    used_min, report.USED_MIN = report.USED_MIN, 0   # 가짜 PC의 목록은 수십 자라, 그림·비율을 보는 시험은 크기 기준 없이. 기준 자체는 R151이 실제 값으로 봄
    h = report.render(copy.deepcopy(R), out)
    text = re.sub(r'<[^>]+>', ' ', h)
    S, T = R['scan'], R['structure']
    cases = []
    cases.append(('R01', '전제: 가짜 PC 결과에 사람 세션·훅·켠 플러그인·안 쓰는 항목이 있음', S['sessions'] == 4 and len(T['hook_list']) == 8 and any(x['kind'] == 'idle' for x in R['rx'])))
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
    if not any(x.get('source') == 'plugin:pl' for x in R6['rx'] if x['kind'] == 'idle'):   # 가짜 PC에서 pl을 부른 기록이 있으면 그리는 것만 보려고 안 쓰는 항목으로 넣음
        tmpl = copy.deepcopy(next(x for x in R6['rx'] if x['kind'] == 'idle'))
        tmpl['source'] = 'plugin:pl'
        R6['rx'].append(tmpl)
    m = re.search(r'<tr data-src="plugin:pl">(.*?)</tr>', report.render(R6, out))
    want6 = sum(h['runs']['runs'] for h in R['structure']['hook_list'] if h['plugin'] == 'pl' and h['runs'].get('shared', 1) == 1)
    cases.append(('R06', '안 쓰는 항목: 부른 기록 0 · 저절로 돈 기록(훅 실행, 같은 명령이 여러 곳인 실행은 뺌) %d번' % want6, want6 == 4 and bool(m) and ('훅 실행 %d번' % want6) in m.group(1)
                  and ('−%s자' % format(R['scan']['start_size']['per_source']['plugin:pl']['chars_all'], ',')) in m.group(1)))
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
    # ── 검증 1회차 지적
    R12 = copy.deepcopy(R)
    R12['scan']['start_median'] = None
    for k in ('skills_median', 'docs_median', 'doc_chars_median', 'skill_chars_median', 'agents_median', 'tools_median'):
        R12['scan']['start_size'][k] = None
    try:
        h12 = report.render(R12, out)
        ok12 = '<h1>' in h12
    except Exception as ex:
        ok12 = False
        print('값 없는 기록 그리기 오류:', repr(ex))
    cases.append(('R12', '기록에 첫 답 전 토큰·목록 중앙값이 없어도(옛 기록·모두 프로그램 세션) 그려짐', ok12))
    R13 = copy.deepcopy(R)
    R13['structure']['hook_list'][0]['event'] = '<img src=x onerror=alert(1)>'
    R13['scan']['hook_async'] = {'<svg onload=alert(4)>': 1}
    h13 = report.render(R13, out)
    cases.append(('R13', '설정·기록에서 온 훅 때 이름도 이스케이프', '<img src=x' not in h13 and '<svg onload' not in h13))
    R14 = copy.deepcopy(R)
    R14['notices'] = ['읽지 못한 설정 파일: /x/settings.json']
    h14 = report.render(R14, out)
    cases.append(('R14', '엔진 알림(읽지 못한 설정 등)을 진단서 맨 위에 보임', '읽지 못한 설정 파일: /x/settings.json' in h14.split('결론')[0]))
    R15 = copy.deepcopy(R)
    R15['scan']['days'] = 7
    h15 = report.render(R15, out)
    cases.append(('R15', '이 PC 전용 문구 없음: Fact-Forcing·"이 PC 결과"·(ecc …)·30일 고정·계정(~/.claude) 고정',
                  all(x not in h15 for x in ('Fact-Forcing', '이 PC 결과', '(ecc ', '30일', '계정(~/.claude)')) and '7일' in h15))
    # 직접 세어 보기: 진단서에 적힌 명령을 그대로 돌리면 진단서의 숫자가 나온다
    cmds = re.findall(r'<pre class="recount" data-want="(\d+)">(.*?)</pre>', h, re.S)
    import html as H_
    got = []
    for want, cmd in cmds:
        q = subprocess.run(['/bin/sh', '-c', H_.unescape(cmd)], capture_output=True, text=True, timeout=60)
        got.append((want, q.stdout.strip()))
    cases.append(('R16', '직접 세어 보기(사람 결정): 큰 숫자 일곱(사람 세션 수·목록 개수·막힘 전체·막힘 1위·답 다시 쓰기·1위 플러그인 훅 실행·부른 기록)마다 명령, 돌리면 진단서 숫자와 같음 — 경로가 든 막힘 글·denied 꼴·시간대 없는 시각·긴 훅 명령·복사본 포함',
                  len(cmds) == 7 and all(a == b for a, b in got) and all(int(a) > 0 for a, _ in got)))
    if len(cmds) != 7 or not all(a == b for a, b in got):
        print('  직접 세어 보기:', got)
    rq = '규칙 파일 만들어 줘'
    vis = re.sub(r'<details class="rq">.*?</details>', '', h, flags=re.S)
    cases.append(('R17', '사람 요청 인용은 기본 숨김(누르면 보임) + 건네기 전 확인 안내', rq in h and rq not in vis and '건네기 전' in h))
    R18 = copy.deepcopy(R)
    R18['rx'].append(dict(kind='block', title='막는 글', count=5, found_in=[os.path.join(P['PL'], 'h.js')], by_tool=[], by_project=[], registered=[], recent=[], note='', limits=''))
    h18 = report.render(R18, out)
    one = re.search(r'<div class="one">(.*?)</div>', h18, re.S).group(1)
    cases.append(('R18', '결론은 막은 주인을 단정하지 않음("막힘 글이 이 플러그인 파일에 있음", 전체 중 몇 번)', '막았' not in one and '파일에 있' in one and ('전체 %d번 중' % sum(x['count'] for x in R18['rx'] if x['kind'] == 'block')) in one))
    R19 = copy.deepcopy(R)
    R19['review'] = dict(suggestions=[dict(type='to_account', title='계정으로', why='w', change='c', effect='e', lose='', undo='u', quotes=[dict(file=s1, text='x')])], dropped=0, dropped_quotes=0, skipped=[])
    h19 = report.render(R19, out)
    cases.append(('R19', '"계정 공통으로" 제안에는 모든 세션에 실려 늘 수 있다는 주의, 잃는 것·되돌리기 칸(비면 "적지 않음")',
                  '모든 세션에 실' in h19 and '잃는 것' in h19.split('계정으로')[1] and '적지 않음' in h19.split('계정으로')[1] and '>u<' in h19.split('계정으로')[1]))
    cases.append(('R20', '머리말이 숫자 성격을 사실대로: 기록·디스크에서 셈 / 계산 / 실측 / Claude 어림', '모든 숫자는' not in h and all(x in h.split('결론')[0] for x in ('계산', '실측', 'Claude 어림'))))
    cases.append(('R21', '읽는 사람: 용어 설명(토큰·세션·플러그인·skill·훅·MCP), 효과가 무엇으로 이어지나, "매번 실리는 문서" 합은 여러 곳의 합이라는 설명',
                  all(x in h for x in ('용어 설명', '토큰', '훅', 'MCP')) and '대화 공간' in h and '여러 폴더' in h))
    R22 = copy.deepcopy(R5)
    h22 = report.render(R22, out)
    cases.append(('R22', '실측 값과 기록 중앙값이 다른 까닭을 적음(빈 폴더에서 잼)', '빈 폴더' in h22))
    # ── 검증 2회차 지적
    MK = '<x-inj onerror=1>'
    ENUM = ('kind', 'load', 'type', 'scope', 'owner', 'key', 'mode', 'source', 'conf', 'conf_saved', 'on', 'copies', 'one_file', 'synced')

    def inj(x, pre=False):
        if isinstance(x, dict):
            return {k: (v if k in ENUM else inj(v, pre)) for k, v in x.items()}   # 값에만 넣음. 엔진이 정하는 분류 값(종류·실리는 방식·출처 이름표 등)은 그대로
        if isinstance(x, list):
            return [inj(v, pre) for v in x]
        if isinstance(x, str):
            return (MK + x) if pre and re.match(r'\d{4}-\d\d-\d\d', x) else x + MK
        return x
    R23 = copy.deepcopy(R)
    for k in ('structure', 'content', 'rx', 'notices', 'known_limits'):
        R23[k] = inj(R23[k])
    R23['scan']['hook_async'] = {'Stop' + MK: 1}
    R23['structure']['mcp_list'].append(dict(name='m' + MK, key='plugin:x', scope='plugin', plugin='p' + MK, on=True, synced=True))
    for f in R23['structure']['files'].values():
        if f.get('ai'):
            f['ai']['first'] = MK + '2026'
    try:
        h23 = report.render(R23, out)
        ok23 = MK not in h23
        if not ok23:
            i = h23.index(MK); print('  이스케이프 빠진 곳:', h23[max(0, i - 120):i + 40].replace('\n', ' '))
    except Exception as ex:
        ok23 = False
        print('  주입 그리기 오류:', repr(ex))
    cases.append(('R23', '결과의 모든 글자(설정·기록·파일·제안·이름·날짜)에 HTML을 넣어도 진단서에 날것으로 들어가지 않음', ok23))
    pos = [h.find(x) for x in ('id="sum"', 'class="apx"', 'id="concl"', 'id="trust"', 'id="docs"', 'id="s1"')]
    cases.append(('R24', '구성(사람 결정): 맨 위 "요약"(결론·할 일·효과·근거) → 부록(개선안·근거·내 문서·구조…)',
                  all(x >= 0 for x in pos) and pos == sorted(pos) and '할 일' in h[pos[0]:pos[1]] and '근거' in h[pos[0]:pos[1]] and 'recount' in h[pos[3]:pos[4]] and h.count('class="one"') == 1))
    R25 = copy.deepcopy(R)
    R25['scan']['start_size']['skill_chars_median'] = 14
    R25['scan']['start_size']['per_source']['plugin:pl'].update(chars=710, chars_all=142)
    h25 = report.render(R25, out)
    pct = [int(x) for x in re.findall(r'(\d+)%가 pl 플러그인', h25)]
    cases.append(('R25', '결론 비율은 100%를 넘지 않음(분자·분모 같은 세션 묶음, 모든 목록 세션 기준)', pct and all(x <= 100 for x in pct)))
    R26 = copy.deepcopy(R18)
    h26 = report.render(R26, out)
    alt = re.search(r'다른 선택지</span><div>(.*?)</div></div>', h26, re.S)
    cases.append(('R26', '"다른 선택지"는 막힘 글이 든 파일을 쓰는 훅이라고만 하고 줄어드는 막힘 수를 단정하지 않음', bool(alt) and '확정할 수 없음' in alt.group(1) and '−5' not in alt.group(1)))
    R27 = copy.deepcopy(R)
    d0 = R27['content']['docs'][0]
    d0['comment_chars'] = 5
    R27['review'] = dict(suggestions=[dict(type='shorten', title='줄이기', why='w', change='c', effect='e', lose='l', undo='u', quotes=[dict(file=d0['path'], text='x')])], dropped=0, dropped_quotes=0, skipped=[])
    h27 = report.render(R27, out)
    cases.append(('R27', 'Claude 제안의 대상 파일 크기는 실리는 글(주석 뺌), "옳고 그름은 확인 안 함" 표시', ('실리는 글 %s자' % format(d0['chars'] - 5, ',')) in h27 and '옳고 그름은 확인하지' in h27))
    R28 = copy.deepcopy(R)
    next(x for x in R28['structure']['plugins'] if x['name'] == 'pl')['on'] = None
    h28 = report.render(R28, out)
    row28 = re.search(r'<tr><td><b>pl</b></td><td>(.*?)</td>', h28)
    cases.append(('R28', '설정을 못 읽어 켜짐을 모르는 플러그인은 그 줄에 "알 수 없음"', bool(row28) and '알 수 없음' in row28.group(1)))
    R29 = copy.deepcopy(R)
    R29['measure'] = dict(mode='alt', rounds=3, base_runs=[41000, 47000, 44000], base=44000, rows=[dict(source='plugin:pl', runs=[37000, 37100, 36900], range=[4000, 9900], saved=7100, why=None)])
    h29 = report.render(R29, out)
    cases.append(('R29', '번갈아 실측은 짝마다 줄어든 양의 범위와 중앙값', '4,000~9,900토큰' in h29 and '중앙값 7,100' in h29))
    St = R['scan']
    tiles = re.findall(r'<b class="tv">([^<]*)</b>', h)
    want_t = [('%.1f만' % (St['start_median'] / 10000)) if St.get('start_median') else '–',
              format(sum(x['count'] for x in R['rx'] if x['kind'] == 'block'), ','), format(sum(x['count'] for x in R['rx'] if x['kind'] == 'answer_block'), ','), str(sum(1 for x in R['rx'] if x['kind'] == 'idle'))]
    ps0 = St['start_size']['per_source']['plugin:pl']
    want_pct = min(100, round(100 * ps0['chars_all'] / St['start_size']['skill_chars_median']))
    runs_pl = sum(hh['runs']['runs'] for hh in R['structure']['hook_list'] if hh['plugin'] == 'pl')
    one = re.search(r'<div class="one-detail">(.*?)</div>', h, re.S).group(1)
    cases.append(('R30', '진단서 숫자 = 결과 값(넓힘): "지금 상태" 칸 넷, 결론 비율·훅 실행 수, 할 일의 줄어드는 글자',
                  tiles == want_t and ('%d%%가 pl' % want_pct) in one and ('훅이 <b>%d번</b>' % runs_pl) in one and ('차지하는 몫 <b>%s자</b>' % format(ps0['chars_all'], ',')) in h.split('id="sum"')[1].split('class="apx"')[0]))
    if tiles != want_t:
        print('  타일:', tiles, want_t)
    # ── 검증 3회차 지적
    R31 = copy.deepcopy(R)
    R31['scan']['use_keys']['plugin:pl'] = R31['scan']['use_keys']['plugin:pl'][:1]       # 열쇠가 모자람(옛 꼴 기록)
    h31 = report.render(R31, out)
    cases.append(('R31', '부른 기록 열쇠가 사용 수보다 적으면 그 세어 보기 명령은 내지 않음(다른 숫자를 내지 않게)', '플러그인을 부른 기록</b>' not in h31 and len(re.findall('class="recount"', h31)) == 6))
    summ = h.split('id="sum"')[1].split('class="apx"')[0]
    cases.append(('R32', '횟수의 범위를 밝힘: 막힘·훅 실행·부른 기록은 프로그램 세션·하위 에이전트까지 모든 기록', '하위 에이전트' in summ and '모든 기록' in summ))
    s29 = h29.split('id="sum"')[1].split('class="apx"')[0]
    cases.append(('R33', '효과를 전체 기준으로(실측: 첫 답 전 토큰 중 몇 %가 줄었나) — 맨 위 큰 칸', ('<div class="kv">−%d%%</div>' % round(100 * 7100 / 44000)) in s29))
    cases.append(('R34', '"할 일" 줄마다 잃는 것과 되돌리기', summ.count('잃는 것') >= 1 and summ.count('되돌리기') >= 1 and all(('잃는 것' in li and '되돌리기' in li) for li in re.findall(r'<li[^>]*><a href="#opt\d">.*?</li>', summ))))
    gl = re.search(r'<details class="gl"[^>]*>.*?</details>', h, re.S).group(0)
    cases.append(('R35', '용어 설명에 앱 기록·중앙값·실측·사분면, 결론에 1위 플러그인의 설명', all(x in gl for x in ('앱 기록', '중앙값', '실측', '사분면')) and '시험용 플러그인 설명' in h))
    pr = re.search(r'<pre id="ho">(.*?)</pre>', h, re.S).group(1)
    cases.append(('R36', '붙여 넣을 글은 실제 절 이름("요약")과 실제 개선안 개수', '요약' in pr and '"결론"' not in pr and ('개선안 1·2' not in pr if len(re.findall(r'id="opt\d"', h)) < 2 else True)))
    R36 = copy.deepcopy(R)
    R36['rx'] = [x for x in R36['rx'] if x['kind'] != 'idle']                               # 개선안이 하나뿐
    pr36 = re.search(r'<pre id="ho">(.*?)</pre>', report.render(R36, out), re.S).group(1)
    cases.append(('R36b', '개선안이 하나뿐이면 붙여 넣을 글도 "개선안 1"(1·2 아님)', '개선안 1' in pr36 and '1·2' not in pr36))
    o1 = re.search(r'id="opt1".*?</div></div></div>', h, re.S)
    cases.append(('R37', '개선안 1의 효과 칩: 막힘은 "막힘 글이 이 플러그인에 있는 것", 훅 시간은 "실제 기다린 시간보다 큼"', bool(o1) and ('훅 실행 시간' not in o1.group(0) or '기다린 시간보다 큼' in o1.group(0))
                  and ('막힘 <b>' not in o1.group(0) or '막힘 글이 있는' in o1.group(0))))
    # ── 검증 4회차 지적
    R38 = copy.deepcopy(R)
    R38['structure']['plugins'].append(dict(name='zz', on=True, ids=['zz@m'], paths=['/없는/zz'], kinds={'skill': 9}, mcp=0, hooks=0, files={}, mcp_names=[]))
    R38['scan']['start_size']['per_source']['plugin:zz'] = dict(skills=9, agents=0, chars=30, chars_all=1, tools=0, sessions=1)   # 한 세션에만 크게
    h38 = report.render(R38, out)
    one38 = (re.search(r'<div class="one">(.*?)</div>', h38[h38.find('id="sum"'):], re.S) or re.search('x', 'x')).group(0)
    cases.append(('R38', '맨 위 결론의 1위는 모든 목록 세션 기준(한 세션에만 큰 것에 흔들리지 않음), 부록 결론도 같은 1위', 'pl 플러그인' in one38 and 'zz' not in one38 and '가 pl 플러그인' in h38))
    PJD = os.path.join(P['C'], 'projects')
    os.makedirs(os.path.join(PJD, 'dir.jsonl', 'x'), exist_ok=True)                     # .jsonl 이름의 폴더
    LK = os.path.join(PJD, '-lock', 'locked.jsonl')
    os.makedirs(os.path.dirname(LK), exist_ok=True)
    open(LK, 'w').write('{}\n')
    os.chmod(LK, 0)                                                                    # 읽을 수 없는 파일
    WD = os.path.join(PJD, '-weird', 'w.jsonl')
    os.makedirs(os.path.dirname(WD), exist_ok=True)
    TS = '2026-12-20T10:00:00.000Z'
    open(WD, 'w', encoding='utf8').write('\n'.join(json.dumps(x) for x in [
        {'type': 'attachment', 'timestamp': TS, 'attachment': '글자'}, {'type': 'user', 'timestamp': TS, 'message': '글자'},
        {'type': 'user', 'timestamp': TS, 'uuid': ['x'], 'message': {'content': [{'type': 'tool_result', 'tool_use_id': ['a'], 'is_error': True, 'content': 'PreToolUse:Bash hook error: 이상'}]}},
        {'type': 'attachment', 'timestamp': TS, 'attachment': {'type': 'hook_blocking_error', 'hookEvent': 'Stop', 'blockingError': '글자'}},
        {'type': 'system', 'subtype': 'stop_hook_summary', 'timestamp': TS, 'hookInfos': '글자'}]) + '\n')
    got39 = []
    for want, cmd in re.findall(r'<pre class="recount" data-want="(\d+)">(.*?)</pre>', h, re.S):
        q = subprocess.run(['/bin/sh', '-c', H_.unescape(cmd)], capture_output=True, text=True, timeout=60)
        got39.append((want, q.stdout.strip(), q.returncode))
    os.chmod(LK, 0o644)
    cases.append(('R39', '직접 세어 보기 명령은 읽을 수 없는 파일·.jsonl 폴더·이상한 꼴 줄에서도 멈추지 않고 같은 숫자', got39 and all(a == b and rc == 0 for a, b, rc in got39)))
    if not all(a == b and rc == 0 for a, b, rc in got39):
        print('  이상한 꼴 세어 보기:', got39)
    R40 = copy.deepcopy(R)
    R40['scan']['use_keys']['plugin:pl'] = []
    R40['scan']['uses']['plugin:pl'] = 0
    h40 = report.render(R40, out)
    cases.append(('R40', '부른 기록 열쇠가 비면(0번) 그 세어 보기 명령을 내지 않음(항상 0이 나오는 명령 없음)', 'K=set([])' not in h40 and 'K=set(' in h))
    trust = h.split('id="trust"')[1]
    cases.append(('R41', '사람 세션 수·부른 기록 세어 보기는 "엔진이 고른 것이 기록에 있는지 확인(분류는 확인 안 함)"이라고 밝힘', trust.count('분류는 확인 안 함') >= 2))
    R42 = copy.deepcopy(R6)
    R42['scan']['injected'] = {'plugin:pl': 5}
    m42 = re.search(r'<tr data-src="plugin:pl">(.*?)</tr>', report.render(R42, out))
    cases.append(('R42', '시작 글 넣은 횟수는 "플러그인 이름이 적힌 기록만" 센 값이라고 밝힘', bool(m42) and '시작 글 넣음 5번' in m42.group(1) and '이름이 적힌 기록만' in m42.group(1)))
    cases.append(('R43', '지금 설정에 없는 옛 명령의 훅 실행은 때별로 따로 보임', ('지금 설정에 없는 명령' in h) and ('도구 쓰기 직전 1번' in h.split('지금 설정에 없는 명령')[1][:200])))
    alw_tbl = h.split('매번 실리는 문서')[1].split('</table>')[0] if '매번 실리는 문서' in h else ''
    ymem = os.path.join(P['C'], 'projects', '-y', 'memory', 'MEMORY.md')
    cases.append(('R44', '이 기간 실리지 않은 기억 색인은 "매번 실리는 문서" 표에 없고 따로 표시, 제안 칸에도 빈 괄호 없음', ymem not in alw_tbl and '사람 세션에 실린 기록이 없는' in h and '자()' not in h))
    css = h.split('<style>')[1].split('</style>')[0]
    body_css = re.search(r'body\{([^}]*)\}', css).group(1)
    cases.append(('R46', '한글은 띄어쓰기에서만 줄이 넘어감(본문 keep-all), 긴 경로는 넘치지 않음(overflow-wrap), 문단 끝 한 낱말 남김 줄임(text-wrap:pretty)', 'word-break:keep-all' in body_css and 'overflow-wrap:break-word' in body_css and 'text-wrap:pretty' in body_css))
    ba = re.findall(r'<div class="ba">.*?</svg>', h)
    figs47 = re.findall(r'<figure class="ch[^"]*">.*?</figure>', h, re.S)
    fsv = [t for f in figs47 for t in re.findall(r'<svg[^>]*>', f) if 'role="img"' in t]   # 본 그림만(범례 견본 같은 작은 꾸밈은 빼고)
    cases.append(('R47', '그림(목록 막대·①②④)은 화면 폭에 맞춰 줄어듦(viewBox·폭 100%), 옆 숫자는 한 줄로 둠', bool(ba or fsv) and all('viewBox=' in b and 'width:100%' in b for b in ba) and bool(fsv) and all('viewBox=' in t and 'width:100%' in t for t in fsv) and re.search(r'\.bv\{[^}]*white-space:nowrap', css) is not None))
    R48 = copy.deepcopy(R4)
    R48['review']['at'] = '2026-12-21 11:05'
    R48['measure'] = dict(base=10000, base_runs=[10000, 10000], stable=True, rows=[dict(source='plugin:pl', runs=[7000, 7000], saved=3000, why=None)], at='2026-12-20 09:30')
    h48 = report.render(R48, out)
    R48b = copy.deepcopy(R4)
    R48b['review'] = dict(suggestions=[], error='claude 명령을 찾지 못했습니다(찾아본 곳: PATH)', skipped=[], at='2026-12-22 08:00')
    h48b = report.render(R48b, out)
    cases.append(('R48', '실측·내용 분석은 받은 날짜·시각을 보이고, 실패하면 그 까닭을 보임',
                  '12월 21일 오전 11:05에 받은' in h48 and '12월 20일 오전 9:30에 잰' in h48 and 'claude 명령을 찾지 못했습니다' in h48b and '12월 22일 오전 8:00' in h48b))
    R49 = copy.deepcopy(R4)
    R49['review'] = dict(at='2026-12-21 11:05', kept=True, recheck=dict(total=2, now=1), dropped_quotes=0, skipped=[], suggestions=[dict(type='merge', title='합치기', why='w', change='c', effect='e', lose='', undo='',
                         quotes=[dict(file=s1, text='남아 있는 인용 문장입니다', now=True), dict(file=s1, text='지워진 인용 문장입니다', now=False)])])
    h49 = report.render(R49, out)
    cases.append(('R49', '이어 쓴 내용 분석: 지금 파일로 다시 확인한 결과(✓·✗ 지금 파일에 없음, 2개 중 1개), "다시 분석을 권합니다", "모두 확인했습니다"라고 단정하지 않음',
                  '지금 파일에 없음' in h49 and '2개 중 1개' in h49 and '다시 분석을 권합니다' in h49 and '근거 인용은 모두 그 파일에 실제로 있는지 확인했습니다' not in h49 and '근거 인용 확인됨' not in h49 and '다시 분석 권함' in h49))
    R50 = copy.deepcopy(R49)
    R50['review']['last_try'] = dict(at='2026-12-23 09:00', error='claude -p가 실패했습니다(종료 코드 1): 로그인이 필요합니다')
    h50 = report.render(R50, out)
    cases.append(('R50', '다시 받은 내용 분석이 실패했으면 그 시각·까닭과, 아래는 앞서 받은 것이라고 밝힘', '12월 23일 오전 9:00' in h50 and '로그인이 필요합니다' in h50 and '12월 21일 오전 11:05' in h50))
    R51 = copy.deepcopy(R4)
    R51['measure'] = dict(mode='alt', rounds=3, base_runs=[None, None, None], base=None, rows=[dict(source='plugin:pl', runs=[None, None, None], range=None, saved=None, why='측정 실행 실패: claude -p 실패(종료 코드 1): 토큰 만료')], at='2026-12-22 10:00', error='claude -p 실패(종료 코드 1): 토큰 만료')
    h51 = report.render(R51, out)
    R51b = copy.deepcopy(R4)
    R51b['measure'] = dict(mode='alt', rounds=3, base_runs=[10000, 10000, 10000], base=10000, rows=[dict(source='plugin:pl', runs=[7000, 7000, 7000], range=[3000, 3000], saved=3000, why=None)], at='2026-12-20 09:30')
    h51b = report.render(R51b, out)
    cases.append(('R51', '실측이 실패했으면 "실측하지 못했습니다"와 까닭(잰 값이라 하지 않음), 성공한 실측의 전체 기준 줄에는 잰 날짜',
                  '실측하지 못했습니다' in h51 and '토큰 만료' in h51 and '에 잰 값' not in h51 and '12월 20일 오전 9:30에 잼' in (re.search(r'<div class="kpi">.*?</div></div>', h51b, re.S) or re.search('x', 'x')).group(0)))
    R52 = copy.deepcopy(R51b)
    R52['measure']['last_try'] = dict(at='2026-12-23 14:10', error='claude -p 실패(종료 코드 1): 토큰 만료')
    R52['measure']['kept'] = True
    h52 = report.render(R52, out)
    cases.append(('R52', '다시 잰 실측이 실패했으면 진단서에도 그 시각·까닭과, 보이는 값은 앞서 잰 것이라고 밝힘', '토큰 만료' in h52 and '12월 23일 오후 2:10' in h52 and '12월 20일 오전 9:30에 잰' in h52))
    R53 = copy.deepcopy(R4)
    R53['scan']['begin'], R53['scan']['end'] = '2026-11-22T20:00:00+00:00', '2026-12-22T20:00:00+00:00'
    os.environ['TZ'] = 'Asia/Seoul'
    import time as _tm
    _tm.tzset()
    h53 = report.render(R53, out)
    cases.append(('R53', '진단서 머리의 기간은 이 PC 날짜로(세계 표준시 20시 = 서울 다음 날 5시)', '2026-11-23 ~ 2026-12-23' in h53))
    R54 = copy.deepcopy(R4)
    R54['review'] = dict(at='2026-12-21 11:05', kept=True, recheck=dict(total=0, now=0), suggestions=[], skipped=[], last_try=dict(at='2026-12-23 09:00', error='로그인이 필요합니다'))
    h54 = report.render(R54, out)
    cases.append(('R54', '앞서 받은 내용 분석이 제안 0개이고 다시 분석이 실패하면, 실패와 함께 앞서 받은 시각·제안 없음도 밝힘', '로그인이 필요합니다' in h54 and '12월 21일 오전 11:05' in h54 and '제안이 없었습니다' in h54))
    R55 = copy.deepcopy(R4)
    R55['scan']['coverage']['earliest_log'] = '2026-12-19T20:00:00+00:00'
    h55 = report.render(R55, out)
    cases.append(('R55', '진단서의 "기록은 ~ 이후" 날짜도 이 PC 날짜', '2026-12-20' in h55 and '2026-12-19' not in h55))
    report.render(R6, out)
    sm = getattr(report.render, 'summary', None) or {}
    cases.append(('R56', '진단서를 만들면 앱 홈에 보일 결론 한 줄·할 일 목록을 글자만으로 냄(태그 없음, 결론은 진단서의 요약 첫 줄과 같은 뜻)',
                  bool(sm.get('one')) and '<' not in sm.get('one', '<') and isinstance(sm.get('todo'), list) and len(sm['todo']) >= 1 and all('<' not in t for t in sm['todo']) and not any('바꾸는 법' in t for t in sm['todo'])))
    o56 = os.path.join(os.path.dirname(out), 'm56', 'index.html')
    os.makedirs(os.path.dirname(o56), exist_ok=True)
    j56 = os.path.join(os.path.dirname(out), 'm56', 'r.json')
    json.dump(R6, open(j56, 'w'), ensure_ascii=False, default=str)
    report.main([j56, o56])
    sj = os.path.join(os.path.dirname(o56), 'summary.json')
    cases.append(('R57', 'report.py를 명령으로 돌리면 진단서 옆에 summary.json(결론·할 일)을 씀', os.path.exists(sj) and json.load(open(sj)).get('one') == sm.get('one')))
    from html.parser import HTMLParser

    class TagCheck(HTMLParser):
        BLOCK = {'main', 'div', 'details', 'summary', 'table', 'tr', 'ul', 'ol', 'section', 'pre', 'h1', 'h2', 'h3'}

        def __init__(self):
            super().__init__()
            self.stack, self.bad, self.outside, self.main_closed = [], [], 0, False

        def handle_starttag(self, tag, attrs):
            if self.main_closed or (not self.stack and tag != 'main' and tag in self.BLOCK):
                self.outside += 1        # <main> 밖(닫힌 뒤)에 놓인 내용
            if tag in self.BLOCK:
                self.stack.append(tag)

        def handle_endtag(self, tag):
            if tag not in self.BLOCK:
                return
            if not self.stack or self.stack[-1] != tag:
                self.bad.append(tag)
                if tag in self.stack:
                    while self.stack and self.stack.pop() != tag:
                        pass
                return
            self.stack.pop()
            if tag == 'main':
                self.main_closed = True
    t58 = TagCheck()
    t58.feed(h.split('<body>', 1)[1] if '<body>' in h else h)
    cases.append(('R58', '진단서 HTML 구조: 닫는 태그(</main></body></html>)는 맨 끝에 한 번, 블록 태그 짝이 맞고 <main> 밖에 놓인 내용이 없음',
                  h.count('</html>') == 1 and h.rstrip().endswith('</main></body></html>') and not t58.bad and t58.outside == 0 and t58.stack == []))
    R59 = copy.deepcopy(R51b)
    R59['measure'].update(kept=True, same_config=False)
    h59 = report.render(R59, out)
    R59b = copy.deepcopy(R51b)
    R59b['measure'].update(kept=True, same_config=True)
    h59b = report.render(R59b, out)
    R59c = copy.deepcopy(R51b)
    R59c['measure'].update(kept=True)
    R59c['measure'].pop('same_config', None)
    h59c = report.render(R59c, out)
    cases.append(('R59', '이어 쓴 실측은 지금과 같은 설정일 때 잰 것인지 밝힘(같음 / 설정이 바뀜 — 다시 재기 권함 / 잰 때 설정을 모름)',
                  '지금과 같은 설정' in h59b and '설정이 바뀐 뒤' in h59 and '다시 재' in h59 and '잰 때 설정을 알 수 없' in h59c))
    R60 = copy.deepcopy(R4)
    base60 = sum(len(x.get('items') or []) for x in R60['rx'] if x.get('kind') == 'outside_tools')
    R60['rx'] = list(R60['rx']) + [dict(kind='outside_tools', items=[dict(source='mcp:easel', sessions_loaded=11), dict(source='mcp:<i>악성</i>', sessions_loaded=3)])]
    h60 = report.render(R60, out)
    s3 = h60.split('<h2 id="s3">3.')[1][:3000] if '<h2 id="s3">3.' in h60 else ''
    cases.append(('R60', '3절에 설정 밖 도구(앱·다른 플러그인이 넣어 끄는 곳을 모름)를 셈에서 뺀 까닭과 이름·실린 세션을 따로 보임(이름은 escape)',
                  ('설정 밖 도구 %d개' % (base60 + 2)) in s3 and 'easel(11세션)' in s3 and '끄는 곳을 몰라' in s3 and '<i>악성</i>' not in h60 and '&lt;i&gt;악성' in s3))
    o61 = h   # 훅이 있는 플러그인(pl)이 개선안 1인 결과
    cases.append(('R61', '훅 개수는 "등록 N개 — 이 기간에 돈 것 M개"로 함께 적어(근거 24개 vs 잃는 것 18개처럼) 어긋나 보이지 않게',
                  bool(re.search(r'훅 \d+개 등록 — 이 기간에 돈 것 \d+개', o61)) and bool(re.search(r'이 기간에 돈 훅 \d+개\(등록 \d+개 중\)', o61))))
    R62 = copy.deepcopy(R6)
    idl = [x['source'] for x in R62['rx'] if x['kind'] == 'idle' and x['source'].startswith('plugin:')]
    hl = R62['structure']['hook_list']
    if idl and hl:
        hl[:] = [h for h in hl if h.get('plugin') != idl[-1][7:]]
        hk62 = dict(copy.deepcopy(hl[0]), plugin=idl[-1][7:], owner=idl[-1], event='SessionStart')
        hk62['runs'] = dict(runs=7, ms=0, out_chars=0, blocked=0, shared=1, days={})
        hl.append(hk62)
    h62 = report.render(R62, out)
    cases.append(('R62', '세션을 열 때만 도는 훅(SessionStart)뿐인 플러그인은 훅 실행 수가 세션 시작 수와 같다고 밝힘(두 플러그인이 같은 수여도 두 번 센 것이 아님)',
                  bool(idl) and '훅 실행 7번(세션을 열 때마다 한 번' in h62))
    c63 = H_.unescape(cmds[0][1]) if cmds else ''
    pdir = os.path.join(os.path.normpath(R['read']['config']), 'projects')
    q63 = subprocess.run(['/bin/sh', '-c', c63.replace(repr(pdir), repr('/nonexistent-agent-doctor/projects'))], capture_output=True, text=True, timeout=60) if c63 else None
    cases.append(('R63', '세어 보기: 다른 PC에서 돌리면(대화 기록 폴더 없음) 0을 내지 않고 "진단서를 만든 PC에서" 오류로 멈춤, 안내는 "같은 숫자" 단정 대신 진단 뒤 기록이 늘면 조금 커질 수 있다고',
                  bool(q63) and q63.returncode != 0 and '진단서를 만든 PC에서' in q63.stderr and q63.stdout.strip() == '' and '진단 뒤에 기록이 더 쓰이면' in h and '진단서와 같은 숫자가 나옵니다' not in h))
    R64 = copy.deepcopy(R6)
    R64['rx'] = list(R64['rx']) + [dict(kind='idle', source='mcp:claude_ai_Canva', title='mcp:claude_ai_Canva', sessions_loaded=3, sessions=4, uses=0, facts=[], notes=[]),
                                   dict(kind='idle', source='mcp:mysrv', title='mcp:mysrv', sessions_loaded=3, sessions=4, uses=0, facts=[], notes=[])]
    h64 = report.render(R64, out)
    rows64 = dict(re.findall(r'<tr data-src="([^"]+)">(.*?)</tr>', h64, re.S))
    cases.append(('R64', '개선안 2 표의 항목마다 끄는 곳: 플러그인 /plugin, MCP /mcp, claude.ai 연결은 claude.ai 설정',
                  'claude.ai 설정' in rows64.get('mcp:claude_ai_Canva', '') and '/mcp' in rows64.get('mcp:mysrv', '') and any('/plugin' in v for k, v in rows64.items() if k.startswith('plugin:'))))
    # ---- 2단계: 첫 화면(시안 A, 사람 결정 2026-12-23)
    import diagnose as D_
    first = lambda doc: doc[doc.find('id="sum"'):doc.find('class="apx"')] if 'id="sum"' in doc and 'class="apx"' in doc else ''
    cases.append(('R66', '순서: "요약"가 맨 위(쓰는 이유 상자·용어 설명보다 앞)', 0 <= h.find('id="sum"') < h.find('진단서의 목적') and h.find('id="sum"') < h.find('용어 설명')))
    f67 = first(h51b)
    cases.append(('R67', '실측이 있으면 맨 위 큰 칸은 실측 "첫 답 전 토큰 −N%"(● 실측), 효과 네 줄(사용량·기다림·끊김·잃는 것), 목록 막대는 "효과가 아니라 몫"(옛 "효과" 막대 제목 없음)',
                  '<div class="kv">−30%</div>' in f67 and '● 실측' in f67 and all(('<b>%s</b>' % x) in f67 for x in ('사용량', '잃는 것')) and (('<b>기다림</b>' in f67) == (sum(hh['runs'].get('ms') or 0 for hh in R51b['structure']['hook_list'] if hh['plugin'] == 'pl') / 60000.0 / (R51b['scan']['days'] or 30) >= 0.05))
                  and '효과가 아니라 몫' in f67 and '— 세션마다 Claude가 읽는 skill·명령 목록 글자 수(중앙값), 주황' not in h51b))
    f68 = first(h)
    cases.append(('R68', '실측이 없으면 큰 칸은 "잰 값 없음"과 실측으로 확인하는 곳(숫자를 지어내지 않음), 상한 말은 상한에 걸렸을 때만', 'class="kpi none"' in f68 and (('상한 때문에' in f68) == bool(((R['scan'].get('start_size') or {}).get('cap') or {}).get('hit'))) and '잰 값 없음' in f68 and '절감 효과 실측' in f68))
    st69 = R['scan']
    w69 = D_.judge('start_tokens', st69.get('start_median'))
    cases.append(('R69', '"지금 상태" 칸마다 판정 낱말(엔진 기준표대로), 부록에 판정 기준표 다섯 줄을 그대로 공개',
                  'class="tiles4"' in f68 and (w69 is None or ('>%s<' % w69) in f68) and all(j['rule'] in h for j in D_.judge_table()) and '판정 기준' in h))
    cases.append(('R70', '건네기 전 경고 상자: 혼자 보는 판이고 무엇이 함께 가는지(친 글·막힌 명령·사용자 이름이 든 경로·세션 번호·기억) 구체적으로',
                  'class="share"' in h and '혼자 보는 판' in h and all(x in h for x in ('친 글', '경로', '세션 번호'))))
    toc = re.search(r'<nav class="toc">(.*?)</nav>', h, re.S)
    ids71 = re.findall(r'href="#([\w-]+)"', toc.group(1)) if toc else []
    cases.append(('R71', '부록 머리에 목차(개선안·근거·내 문서·1~4절·용어 설명), 목차 앵커가 모두 문서에 있음, 용어 설명은 맨 끝(4절 뒤)',
                  bool(toc) and {'concl', 'trust', 'docs', 's1', 's2', 's3', 's4', 'gloss'} <= set(ids71) and all(('id="%s"' % i) in h for i in ids71)
                  and h.find('class="apx"') < h.find('<nav class="toc">') and 0 <= h.find('id="s4"') < h.find('id="gloss"')))
    svgs = re.findall(r'<svg[^>]*>', h) + re.findall(r'<svg[^>]*>', h51b)
    cases.append(('R72', '인쇄: 접힌 칸을 펼치고(beforeprint) 인쇄 스타일이 있음, 모든 그림은 설명(aria-label)이 있거나 꾸밈(aria-hidden)으로 표시',
                  '@media print' in h and 'beforeprint' in h and bool(svgs) and all(('aria-label="' in t and 'role="img"' in t) or 'aria-hidden="true"' in t for t in svgs)
                  and any('aria-label="' in t for t in svgs)))
    # ---- 그림 ①②④⑤ (시각화 시안, 사람 결정 2026-12-23 "추천대로")
    c1 = re.search(r'<figure class="ch c1">.*?</figure>', h51b, re.S)
    c1s = c1.group(0) if c1 else ''
    pcts73 = [int(x) for x in re.findall(r'(\d+)%', re.search(r'aria-label="([^"]*)"', c1s).group(1))] if c1s and 'aria-label="' in c1s else []
    cases.append(('R73', '그림 ①: 실측이 있으면 점마다 한 번(3번), 범위, "효과 아님" 몫 줄, 표로 보기 — 세션 토큰보다 큰 감소는 그리지 않음(100% 넘는 값 없음), 실측이 없으면 그림 없음',
                  bool(c1s) and c1s.count('class="mdot"') == 3 and '효과 아님' in c1s and '<details class="tbl">' in c1s and pcts73 and all(x <= 100 for x in pcts73)
                  and 'class="mdot"' not in (re.search(r'<figure class="ch c1">.*?</figure>', h, re.S) or re.search('x', 'x')).group(0)))
    c2 = re.search(r'<figure class="ch c2">.*?</figure>', h, re.S)
    c2s = c2.group(0) if c2 else ''
    R74 = copy.deepcopy(R)
    R74['scan']['start_size']['cap'] = dict(hit=True, sessions=2, hit_sessions=2, name_only_median=5, chars_min=20, chars_max=31)
    h74 = report.render(R74, out)
    c2b = (re.search(r'<figure class="ch c2">.*?</figure>', h74, re.S) or re.search('x', 'x')).group(0)
    cases.append(('R74', '그림 ②: 실제로 실린 목록(가장 흔한 것·가장 최근 것)의 글자와 날짜, 표로 보기 — 상한에 걸렸을 때만 "끄면(추정)" 줄을 점선(추정)으로, 아니면 없음',
                  bool(c2s) and len(R['scan']['listing_series']) == 2 and all(('%s자' % format(x['chars'], ',')) in c2s for x in R['scan']['listing_series']) and '12-20' in c2s and '<details class="tbl">' in c2s and '추정' not in c2s
                  and '추정' in c2b and 'stroke-dasharray' in c2b and '다시 찰 수 있는 자리' in c2b))
    c4 = re.search(r'<figure class="ch c4">.*?</figure>', h, re.S)
    c4s = c4.group(0) if c4 else ''
    bd = {}
    for b0 in R['scan']['blocks']:
        bd[D_.local_day(b0[0])] = bd.get(D_.local_day(b0[0]), 0) + 1
    top = max(bd.items(), key=lambda kv: (kv[1], kv[0]))
    hk = sum(v for h0 in R['structure']['hook_list'] if h0['plugin'] == 'pl' for v in (h0['runs'].get('days') or {}).values())
    R75 = copy.deepcopy(R)
    R75['scan']['blocks'] = list(R75['scan']['blocks']) + [['2026-12-20T20:30:00.000Z'] + list(R75['scan']['blocks'][0][1:])] * 6   # 이 PC 날짜로는 다음 날일 수 있는 때
    h75 = report.render(R75, out)
    c4b = (re.search(r'<figure class="ch c4">.*?</figure>', h75, re.S) or re.search('x', 'x')).group(0)
    bd5 = {}
    for b0 in R75['scan']['blocks']:
        bd5[D_.local_day(b0[0])] = bd5.get(D_.local_day(b0[0]), 0) + 1
    top5 = max(bd5.items(), key=lambda kv: (kv[1], kv[0]))
    cases.append(('R75', '그림 ④: 날짜별 막힘(가장 많은 날·그날 횟수가 기록과 같음)과 큰 플러그인 훅 시간을 위아래 두 그림으로(축 하나씩), 표로 보기',
                  bool(c4s) and c4s.count('<svg') >= 2 and ('가장 많은 날 %s %d번' % (top[0][5:], top[1])) in c4s and '<details class="tbl">' in c4s
                  and ('%s초' % format(round(hk / 1000.0, 1), 'g')) in c4s and ('가장 많은 날 %s %d번' % (top5[0][5:], top5[1])) in c4b))
    s376 = h.split('<h2 id="s3">')[1].split('<h2')[0] if '<h2 id="s3">' in h else ''
    sq = re.search(r'<svg[^>]*class="sq"[^>]*>(.*?)</svg>', s376, re.S)
    cases.append(('R76', '그림 ⑤: 3절 표에 실린 세션을 네모 칸으로(전체 세션 수만큼, 실린 만큼 채움)',
                  bool(sq) and sq.group(1).count('<rect') == 4 and sq.group(1).count('class="on"') == 1))
    R77 = copy.deepcopy(R)
    R77['rx'] = list(R77['rx']) + [dict(next(x for x in R['rx'] if x['kind'] == 'idle'), source='plugin:pl', title='pl')]
    h77 = report.render(R77, out)
    sm77 = first(h)
    lis = re.findall(r'<li[^>]*>.*?</li>', sm77[sm77.find('<div class="sh">할 일</div>'):], re.S)
    cases.append(('R77', '할 일 문구(라이터 안): 1번은 "(권장)"·"켜 둘지 검토"와 끄는 길(/plugin → 이름 → 끄기), 2번은 "(선택)"과 맨 위 수에서 1번을 뺀 까닭(내 문서는 모을 줄이 있을 때만 — R110)',
                  len(lis) >= 2 and ('(권장)' in lis[0] or '켜 둘지 검토' in lis[0]) and '/plugin → pl → 끄기' in lis[0] and '(선택)' in lis[1] and '개선안 1의' not in lis[1]
                  and '(맨 위 2개에서 개선안 1의 pl을 뺀 수)' in (lambda d: d[d.find('할 일</div>'):d.find('class="apx"')])(h77)))
    nums78 = re.search(r'아래 숫자 (\d+)개\(([^)]*(?:\([^)]*\)[^)]*)*)\)는 직접 세어 볼 수 있습니다', sm77)
    cases.append(('R78', '근거: "직접 세어 볼 수 있는 숫자"가 무엇인지 이름과 값을 적음(세어 볼 수 있는 수와 같은 개수)',
                  bool(nums78) and int(nums78.group(1)) == len(re.findall(r'<pre class="recount"', h)) and ('사람 세션 수 %d' % R['scan']['sessions']) in nums78.group(2)))
    # ---- 검증 5회차: 부록 카드도 몫을 효과처럼 보이지 않음(A), 실측은 그 플러그인을 잰 것만(E)
    R79 = copy.deepcopy(R51b)
    R79['scan']['start_size']['cap'] = dict(hit=True, sessions=2, hit_sessions=2, name_only_median=5, chars_min=20, chars_max=31, chars_median=25)
    h79 = report.render(R79, out)
    apx79 = h79[h79.find('id="concl"'):h79.find('id="trust"')]
    apx0 = h[h.find('id="concl"'):h.find('id="trust"')]
    cases.append(('R79', '상한에 걸리면 부록 개선안 카드에도 "목록 −N자" 대신 "목록 몫 N자(상한 때문에 그만큼 줄지 않음)", 그 플러그인 실측이 있으면 맨 앞에 실측 −N%; 상한이 아니면 "−N자" 그대로',
                  '세션마다 목록 <b>−' not in apx79 and '목록 몫' in apx79 and '그만큼 줄지 않음' in apx79 and '첫 답 전 토큰(실측) <b>−30%</b>' in apx79
                  and '세션마다 목록 <b>−' in apx0))
    R80 = copy.deepcopy(R51b)
    R80['measure']['rows'][0]['source'] = 'plugin:other'
    h80 = report.render(R80, out)
    f80 = first(h80)
    cases.append(('R80', '실측 줄이 다른 플러그인을 잰 것이면 이 플러그인의 효과로 쓰지 않음(큰 칸 "잰 값 없음", 그림 ①에 실측 점 없음, 할 일에 실측 % 없음)',
                  'class="kpi none"' in f80 and '<div class="kv">−30%</div>' not in f80 and 'class="mdot"' not in h80 and '−30%</b>(실측)' not in f80))
    def lum(hx):
        c = [int(hx[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    ratio = lambda a_, b_: (max(lum(a_), lum(b_)) + 0.05) / (min(lum(a_), lum(b_)) + 0.05)
    allh = h + h79 + h51b
    cases.append(('R81', '진단서 안 "복사"는 결과를 기다려 "복사했습니다"/"복사하지 못했습니다"(실패해도 복사됐다고 하지 않음)',
                  'writeText(' in h and '.then(' in h and '복사했습니다' in h and '복사하지 못했습니다' in h and "textContent='복사됨'" not in h))
    tagc = set(re.findall(r'--c:(#[0-9a-fA-F]{6})', allh))
    chipc = set(re.findall(r'class="chip" style="background:(#[0-9a-fA-F]{6});color:(#[0-9a-fA-F]{6})"', allh))
    smallc = set(re.findall(r'fill="(#[0-9a-fA-F]{6})"[^>]*>[^<]', allh)) | set(re.findall(r'<text[^>]*fill="(#[0-9a-fA-F]{6})"', allh))
    bad82 = [c for c in tagc if ratio(c, '#ffffff') < 4.5] + [bg + '/' + fg for bg, fg in chipc if ratio(bg, fg) < 4.5] + [c for c in smallc if ratio(c, '#ffffff') < 4.5]
    cases.append(('R82', '대비: 흰 글자 표시(tag)·칩 글자·그림 글자는 바탕과 4.5:1 이상', bool(tagc) and not bad82))
    if bad82:
        print('  대비 모자람:', bad82)
    svg83 = [t for t in re.findall(r'<svg[^>]*>', allh) if 'viewBox' not in t]
    wide83 = [t for t in svg83 if int((re.search(r'width="(\d+)"', t) or re.search('(0)', '0')).group(1)) > 240]
    tabs83 = re.findall(r'(<div class="tw">)?\s*<table class="(pt|ht)"', allh)
    cases.append(('R83', '좁은 화면: 고정 폭 그림은 240 이하이거나 viewBox로 줄어듦, 줄바꿈 안 하는 넓은 표(pt·ht)는 가로로 밀리는 칸(div.tw) 안에, 본문은 넘치지 않게(main overflow)',
                  not wide83 and bool(tabs83) and all(x[0] for x in tabs83) and '.tw{overflow-x:auto' in allh))
    cases.append(('R84', '인쇄 때 펼치는 것은 숨겨 둔 사람 요청 인용(details.rq)을 빼고', 'querySelectorAll("details:not(.rq)")' in h and 'querySelectorAll("details")' not in h))
    cases.append(('R85', '조사는 이름 끝소리에 맞춤(pl을·pl은·browser를·learning을·hook을·notebook을·understand-anything을·개선안 1을·할 일을)', report.josa('pl', '을', '를') == '을' and report.josa('ecc', '은', '는') == '는' and report.josa('플러그인', '을', '를') == '을'
                  and all(report.josa(w_, '을', '를') == j_ for w_, j_ in (('browser', '를'), ('learning', '을'), ('hook', '을'), ('notebook', '을'), ('understand-anything', '을'), ('개선안 1', '을'), ('할 일', '을'), ('개선안 1·2', '를')))
                  and '개선안 1를' not in h74 and '할 일를' not in h74 and '&quot;요약&quot;의 개선안 1을 나와' in report.render(dict(copy.deepcopy(R), rx=[x for x in R['rx'] if x['kind'] != 'idle']), out)
                  and report.josa('aif', '은', '는') == '는' and '(맨 위 2개에서 개선안 1의 pl을 뺀 수)' in h77))
    f86 = first(h51b)
    one86 = re.search(r'<div class="one">(.*?)</div>', f86, re.S).group(1)
    cases.append(('R86', '첫 문장: 실측이 있으면 "끄면 … 약 N% 줄었습니다(실측)"(몫의 말 "차지" 아님), 그림 번호는 나오는 순서(①②③), 실측이 없으면 "위의 실측으로 보세요"를 쓰지 않음, 상한 글은 "N개 중 M개"',
                  '줄었습니다' in one86 and '차지' not in one86 and [m for m in re.findall(r'<figcaption>([①②③④⑤])', h51b)] == sorted(re.findall(r'<figcaption>([①②③④⑤])', h51b))
                  and '위의 실측으로 보세요' not in h74 and '세션 2개 중 2개에서' in h74 and '모두에서' not in h74))
    R87 = copy.deepcopy(R74)
    R87['structure']['plugins'].append(dict(name='zz', on=True, ids=['zz@m'], paths=['/없는/zz'], kinds={'skill': 1}, mcp=0, hooks=0, files={}, mcp_names=[]))
    R87['scan']['start_size']['per_source']['plugin:zz'] = dict(skills=1, agents=0, chars=4, chars_all=4, tools=0, sessions=2)
    R87['rx'] = list(R87['rx']) + [dict(next(x for x in R['rx'] if x['kind'] == 'idle'), source='plugin:zz', title='zz')]
    for x in R87['scan']['listing_series']:
        x['by_source'] = dict(x['by_source'], **{'plugin:zz': 4})
    h87 = report.render(R87, out)
    c2c = (re.search(r'<figure class="ch c2">.*?</figure>', h87, re.S) or re.search('x', 'x')).group(0)
    leg87 = re.search(r'<div class="leg">(.*?)</div>', c2c, re.S)
    cases.append(('R87', '목록 몫 그림은 색만으로 구별하지 않음: 세 범주가 서로 다른 무늬(채움·점·가로줄)이고 범례에 이름과 같은 무늬',
                  bool(re.search(r'fill="url\(#p2dot\)"><title>안 부른 다른 것', c2c)) and bool(re.search(r'fill="url\(#p2line\)"><title>쓰는 것', c2c)) and bool(leg87) and all(x in leg87.group(1) for x in ('pl', '안 부른 다른 것', '쓰는 것')) and leg87.group(1).count('<svg') == 3))
    svgt73 = re.sub(r'aria-label="[^"]*"', '', c1s)
    lab73 = (re.search(r'aria-label="([^"]*)"', c1s) or re.search('(x)', 'x')).group(1)
    cases.append(('R88', '그림 ①의 "효과 아님"은 그림 글자와 화면 읽기 설명 둘 다에', '효과 아님' in svgt73 and '효과 아님' in lab73))
    R89 = copy.deepcopy(R74)
    for x in R89['scan']['listing_series']:
        x['day'] = None
    try:
        h89 = report.render(R89, out); ok89 = '날짜 모름' in h89 and h89.rstrip().endswith('</html>')
    except Exception as ex:
        ok89 = False; print('  R89 오류:', repr(ex))
    cases.append(('R89', '목록 날짜가 비어 있어도 진단서가 멈추지 않고 "날짜 모름"', ok89))
    # ---- 재검증(6회차) 시험 빈틈
    R90 = copy.deepcopy(R87)
    R90['scan']['start_size']['per_source']['plugin:zz'].update(chars=40, chars_all=40)
    h90 = report.render(R90, out)
    apx90 = h90[h90.find('id="concl"'):h90.find('id="trust"')]
    o2 = apx90[apx90.find('id="opt2"'):] if 'id="opt2"' in apx90 else apx90[apx90.find('안 부른 것'):]
    cases.append(('R90', '상한이면 부록 "안 부른 것 정리" 카드도 "목록 몫 N자(상한 때문에 그만큼 줄지 않음)"·표 머리 "목록 몫"(글자가 0이 아닌 자료로)',
                  '목록 몫 <b>' in o2 and '<th class="n">목록 몫</th>' in o2 and '세션마다 목록 <b>−' not in o2))
    nums91 = re.findall(r'<figcaption>([①②③④⑤])', h51b)
    cases.append(('R91', '그림 번호는 겹치지 않고 ①부터 차례로', nums91 == ['①②③④⑤'[i] for i in range(len(nums91))] and len(nums91) >= 2))
    cases.append(('R92', '목록 몫 그림의 무늬 정의(p2dot·p2line)가 문서에 있음', '<pattern id="p2dot"' in h87 and '<pattern id="p2line"' in h87))
    R93 = copy.deepcopy(R51b)
    R93['review'] = dict(suggestions=[dict(type=t, title='제안 ' + t, why='w', change='c', effect='e', lose='', undo='u', quotes=[]) for t in ('merge', 'to_skill', 'to_account', 'move')], dropped=0, dropped_quotes=0, skipped=[])
    h93 = report.render(R93, out)
    tc93 = set(re.findall(r'--c:(#[0-9a-fA-F]{6})', h93)) | set(re.findall(r'background:(#[0-9a-fA-F]{6});color:#fff', h93))
    cases.append(('R93', 'Claude 제안 종류 칩(합치기·skill로 옮기기 등)도 흰 글자와 4.5:1 이상', '#0e7490' in h93 and all(ratio(c, '#ffffff') >= 4.5 for c in tc93)))
    R94 = copy.deepcopy(R51b)
    R94['measure'].update(kept=True, at=None)
    R94b = copy.deepcopy(R51b)
    R94b['measure'].update(mode='old')
    k94 = (re.search(r'<div class="kpi">.*?</div></div>', report.render(R94, out), re.S) or re.search('x', 'x')).group(0)
    k94b = (re.search(r'<div class="kpi">.*?</div></div>', report.render(R94b, out), re.S) or re.search('x', 'x')).group(0)
    cases.append(('R94', '이어 쓴 실측에 잰 때가 없으면 "지난 진단에서 이어 씀 · 잰 때를 모름", 번갈아 재지 않은 실측은 "N번 잼"(번갈아라고 하지 않음)',
                  '지난 진단에서 이어 씀 · 잰 때를 모름' in k94 and '3번 잼' in k94b and '번갈아' not in k94b))
    R95 = copy.deepcopy(R)
    R95['scan']['blocks'] = [['2026-12-%02dT03:00:00.000Z' % d] + list(R['scan']['blocks'][0][1:]) for d in range(1, 21) for _k in range(3)]   # 60번(30일로 나누면 2.0, 31로 나누면 1.9)
    h95 = report.render(R95, out)
    m95 = re.search(r'날짜별 막힘 횟수\. 하루 평균 ([\d.]+)번', h95)
    cases.append(('R95', '그림의 하루 평균은 진단 기간(일)으로 나눔 — 위 칸과 같은 분모(60번/30일 = 2.0)', bool(m95) and m95.group(1) == '%.1f' % (60.0 / R95['scan']['days'])))
    R96 = copy.deepcopy(R51b)
    R96['measure'].update(base_runs=[50000, 50000, 50000], base=50000)
    R96['measure']['rows'][0].update(runs=[15500, 15500, 50800], saved=34500, range=[-800, 34500])
    c96 = (re.search(r'<figure class="ch c1">.*?</figure>', report.render(R96, out), re.S) or re.search('x', 'x')).group(0)
    dots96 = re.findall(r'<circle class="mdot" cx="([\d.]+)" cy="([\d.]+)"', c96)
    ends96 = [float(t.group(1)) + {'end': 0, 'middle': 3.5}.get(t.group(2), 7.0) * len(html.unescape(t.group(3))) for t in re.finditer(r'<text x="([\d.]+)" y="[\d.]+" font-size="[\d.]+" fill="#[0-9a-f]+" text-anchor="(\w+)"[^>]*>([^<]*)</text>', c96)]
    cases.append(('R96', '그림 ①: 같은 값 점은 비켜 그려 잰 횟수만큼 보이고, 0보다 작은 값은 0 자리에, 오른쪽 글은 그림 폭(640) 안에서 시작',
                  len(dots96) == 3 and len(set(dots96)) == 3 and min(float(x) for x, _ in dots96) >= 200 - 0.01 and bool(ends96) and all(e <= 637 for e in ends96)))
    # ---- 3단계 ①: 공유용 진단서(가린 판, 따로 한 파일) — 민감한 칸마다 표식을 심고 공유용에 하나도 없는지
    def plant(o):
        if isinstance(o, dict):
            for k_, v_ in list(o.items()):
                if k_ == 'prompt' and isinstance(v_, str) and v_:
                    o[k_] = 'MK-PROMPT ' + v_
                else:
                    plant(v_)
        elif isinstance(o, list):
            for v_ in o:
                plant(v_)
    RS = copy.deepcopy(R)
    plant(RS)
    UID = '0a1b2c3d-1111-2222-3333-444455556666'
    for b0 in RS['rx']:
        if b0['kind'] == 'block':
            b0['recent'] = [[x[0], x[1], x[2], 'MK-CMD rm -rf ' + P['PROJ']] + list(x[4:]) for x in b0['recent']]
            b0['title'] = UID + ' ' + b0['title'] + ' ' + P['PROJ']   # 막힘 글에 세션 번호·홈 경로가 들어 있는 경우(앞 40자에 보이게)
    doc0 = next(iter(RS['content']['docs']), None) if RS.get('content') else None
    RS.setdefault('content', {'docs': [], 'dups': []}).setdefault('dups', []).append(dict(copies=False, one_file=False, kind='same', items=[
        dict(path=os.path.join(P['PROJ'], 'CLAUDE.md'), text='MK-DUP 같은 줄 비밀'), dict(path=os.path.join(P['H'], '.claude', 'CLAUDE.md'), text='MK-DUP 같은 줄 비밀')]))
    RS['review'] = dict(suggestions=[dict(type='merge', title='제안 제목', why='MK-WHY 이유', change='MK-WHY 바꿀 것', effect='e', lose='', undo='u',
                                          quotes=[dict(file=(doc0 or {}).get('path') or os.path.join(P['H'], 'CLAUDE.md'), text='MK-QUOTE 기억 속 비밀')])], dropped=0, dropped_quotes=0, skipped=[])
    old_home = os.environ.get('HOME')
    os.environ['HOME'] = P['H']
    try:
        hn = report.render(copy.deepcopy(RS), out)
        hs = report.render(copy.deepcopy(RS), out, share=True)
        info = dict(getattr(report.render, 'share_info', {}) or {})
        hp = report.render(copy.deepcopy(RS), out, share=True, hide_projects=True)
    finally:
        os.environ['HOME'] = old_home
    marks = ('MK-PROMPT', 'MK-CMD', 'MK-QUOTE', 'MK-WHY', 'MK-DUP', UID)
    cases.append(('R97', '공유용: 사람이 친 글·막힌 명령 원문·문서/기억 인용·Claude 제안 글·세션 번호를 하나도 넣지 않음(원본에는 있음 — 표식으로 확인)',
                  all(m_ in hn for m_ in marks) and not any(m_ in hs for m_ in marks)))
    if [m_ for m_ in marks if m_ in hs] or [m_ for m_ in marks if m_ not in hn]:
        print('  R97 공유용에 남은 표식:', [m_ for m_ in marks if m_ in hs], '원본에 없는 표식:', [m_ for m_ in marks if m_ not in hn])
    cases.append(('R98', '공유용: 홈 폴더 경로·사용자 이름이 든 경로를 남기지 않음(원본에는 있음), 진단서 파일 경로·세어 보기 명령도 넣지 않음',
                  P['H'] in hn and P['H'] not in hs and '~/work/proj' in hs and '(사용자)' not in hs and out not in hs and 'class="recount"' not in hs and '<pre id="ho">' not in hs))
    cases.append(('R99', '공유용 맨 위 띠: "공유용"과 가린 것·개수, 원본의 "혼자 보는 판" 경고 상자 없음, 가린 개수를 앱에 넘김(share_info)',
                  'class="shareband"' in hs and '공유용' in hs and 'class="share"' not in hs and info.get('prompts', 0) >= 1 and info.get('commands', 0) >= 1 and info.get('paths', 0) >= 1 and 'sessions' in info))   # 세션 번호를 심은 막힘 글은 이제 통째로 가림(R125)
    pn = os.path.basename(P['PROJ'])
    cases.append(('R100', '다른 프로젝트 이름: 기본은 그대로, 체크하면 "프로젝트 A" 꼴로 바꿈(숫자·플러그인 이름은 그대로)',
                  re.search(r'\b%s\b' % re.escape(pn), re.sub(r'<[^>]+>', ' ', hs)) is not None and re.search(r'\b%s\b' % re.escape(pn), re.sub(r'<[^>]+>', ' ', hp)) is None
                  and '프로젝트 A' in hp and 'pl 플러그인' in hp))
    cases.append(('R101', '공유용도 같은 결론·숫자(사람 세션 수·요약 결론)', ('사람 세션 %d개' % S['sessions']) in hs and 'id="sum"' in hs and hs.count('class="one"') == 1))
    d102 = tempfile.mkdtemp(prefix='ad-share-')
    jr = os.path.join(d102, 'result.json')
    json.dump(RS, open(jr, 'w', encoding='utf8'), ensure_ascii=False)
    env102 = dict(os.environ, HOME=P['H'])
    p102 = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), 'report.py'), jr, os.path.join(d102, 'index.html')], capture_output=True, text=True, env=env102)
    sm102 = json.load(open(os.path.join(d102, 'summary.json'), encoding='utf8')) if os.path.exists(os.path.join(d102, 'summary.json')) else {}
    shf = (sm102.get('share') or {}).get('file') or ''
    shp = os.path.join(d102, shf) if shf else ''
    txt102 = open(shp, encoding='utf8').read() if shp and os.path.exists(shp) else ''
    mt102 = os.stat(os.path.join(d102, 'index.html')).st_mtime_ns
    time.sleep(0.05)
    p102b = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), 'report.py'), '--share-only', '--hide-projects', jr, os.path.join(d102, 'index.html')], capture_output=True, text=True, env=env102)
    sm102b = json.load(open(os.path.join(d102, 'summary.json'), encoding='utf8'))
    txt102b = open(shp, encoding='utf8').read() if shp and os.path.exists(shp) else ''
    cases.append(('R102', '진단서를 만들면 공유용도 따로 한 파일(진단서-공유용-날짜.html)로 쓰고 summary.json에 파일 이름·가린 개수, --share-only --hide-projects로 공유용만 다시(원본은 그대로)',
                  p102.returncode == 0 and re.fullmatch(r'진단서-공유용-\d{4}-\d{2}-\d{2}\.html', shf or '') is not None and 'class="shareband"' in txt102 and not any(m_ in txt102 for m_ in marks)
                  and (sm102.get('share') or {}).get('hidden', {}).get('prompts', 0) >= 1 and (sm102.get('share') or {}).get('hide_projects') is False
                  and p102b.returncode == 0 and (sm102b.get('share') or {}).get('hide_projects') is True and '프로젝트 A' in txt102b and sm102b.get('one') == sm102.get('one')
                  and 'MK-PROMPT' in open(os.path.join(d102, 'index.html'), encoding='utf8').read() and os.stat(os.path.join(d102, 'index.html')).st_mtime_ns == mt102))
    cases.append(('R129', '공유하기 시트에 보일 "가릴 프로젝트 N개: 예…"(summary.json share.projects, 이 기간 작업 폴더 수 이상)',
                  ((sm102.get('share') or {}).get('projects') or {}).get('n', 0) >= len({c for c in RS['scan']['cwds'] if c.startswith(P['H'] + '/')}) >= 1
                  and os.path.basename(P['PROJ']) in (((sm102.get('share') or {}).get('projects') or {}).get('examples') or [])))
    # ---- 회사 PC 진단서에서 찾은 것(2026-12-24): 쓰는 플러그인은 끄기 권장이 아니라 "검토"(사람 결정), 숫자 이름 잘림, 기억 이름 합쳐짐, 빈 효과 줄, 공유용 따로 실행 첫 글
    f103 = first(h)
    li103 = re.findall(r'<li[^>]*>.*?</li>', f103[f103.find('<div class="sh">할 일</div>'):], re.S)
    usedn = R['scan']['uses'].get('plugin:pl', 0)
    cases.append(('R103', '쓰는 플러그인(부른 기록 있음)은 "끄기(권장)"가 아니라 "검토": 몇 번 불렀는지·무엇을 불렀는지, 도움이 되면 그대로라는 말(전제: pl을 부른 기록이 있음)',
                  usedn > 0 and bool(li103) and '(권장)' not in li103[0] and '검토' in li103[0] and ('%d번 부름' % usedn) in li103[0] and 'pl:a' in li103[0] and '도움이 되면 그대로' in li103[0]
                  and '플러그인 끄기 (전부)' not in h))
    R104 = copy.deepcopy(R)
    R104['scan']['uses'] = {k: v for k, v in R104['scan']['uses'].items() if k != 'plugin:pl'}
    R104['scan'].setdefault('use_items', {}).pop('plugin:pl', None)
    for x in R104['structure']['plugins']:
        if x['name'] == 'pl':
            x['uses'] = 0
    h104 = report.render(R104, out)
    f104 = first(h104)
    li104 = re.findall(r'<li[^>]*>.*?</li>', f104[f104.find('<div class="sh">할 일</div>'):], re.S)
    cases.append(('R104', '안 쓰는 플러그인(부른 기록 0)만 "끄기(권장)"', bool(li104) and '(권장)' in li104[0] and '검토' not in li104[0]))
    R105 = copy.deepcopy(R)
    for hh in R105['structure']['hook_list']:
        if hh['plugin'] == 'pl':
            hh['runs'] = dict(hh['runs'], runs=0, ms=0, days={})
    R105['rx'] = [x for x in R105['rx'] if not (x['kind'] == 'block' and any('/pl/' in f for f in x.get('found_in') or []))]
    h105 = report.render(R105, out)
    cases.append(('R105', '훅이 돌지 않은 플러그인이면 효과 줄에 "−0초"·"훅 0개" 같은 빈 줄을 쓰지 않음', '−0초' not in first(h105) and '훅 0개' not in first(h105) and '0.0분' not in first(h105)))
    trust106 = (re.search(r'아래 숫자 \d+개\((.*?)\)는 직접 세어 볼 수 있습니다', h, re.S) or re.search('(x)', 'x')).group(1)
    cases.append(('R106', '근거의 숫자 이름은 따옴표가 짝이 맞고(중간에 안 잘림), 다시 쓰게 한 횟수는 어느 훅인지 이름이 붙음',
                  trust106.count('“') == trust106.count('”') and trust106.count('“') >= 1 and ('다시 쓰게 한 횟수' not in trust106 or re.search(r'“[^”]+” 훅이 답을 다시 쓰게 한 횟수', trust106) is not None)))
    R107 = copy.deepcopy(R)
    cfg = R107['read']['config']
    for nm in ('a-api', 'b-api'):
        cwd = os.path.join(P['H'], 'work', nm)
        enc = re.sub(r'[^A-Za-z0-9]', '-', cwd)
        mp = os.path.join(cfg, 'projects', enc, 'memory', 'MEMORY.md')
        R107['scan']['cwds'] = list(R107['scan']['cwds']) + [cwd]
        R107['content']['docs'].append(dict(path=mp, kind='기억', load='always', chars=50, comment_chars=0, units=0, cond_units=0, cond_chars=0))
        R107['scan']['start_docs'][mp] = dict(type='AutoMem', chars=50, sessions=1)
    h107 = report.render(R107, out)
    cases.append(('R107', '기억 이름은 실제 작업 폴더 이름으로(a-api·b-api가 "api" 하나로 합쳐지지 않음)', '기억 · a-api' in h107 and '기억 · b-api' in h107 and '기억·a-api/MEMORY.md' in h107))
    RS2 = copy.deepcopy(RS)
    RS2['rx'] = list(RS2['rx']) + [dict(kind='auto', title='MK-AUTO 요청 #1 ITSM-1234 회사 API 고쳐 줘', count=7, found_in=[], by_project=[], recent=[], note='', limits='')]
    old_home = os.environ.get('HOME')
    os.environ['HOME'] = P['H']
    try:
        hn2 = report.render(copy.deepcopy(RS2), out)
        hs2 = report.render(copy.deepcopy(RS2), out, share=True)
    finally:
        os.environ['HOME'] = old_home
    cases.append(('R108', '공유용: 프로그램이 Claude에 보낸 "따로 실행 첫 글"도 넣지 않음(원본에는 있음)', 'MK-AUTO' in hn2 and 'MK-AUTO' not in hs2 and any(x['kind'] == 'auto' for x in RS2['rx'])))
    PS109 = R['scan']['start_size']['per_source']; LS109 = R['scan']['start_size'].get('list_sessions') or 0
    part109 = [k for k, v in PS109.items() if v.get('skills') and v.get('sessions', LS109) < LS109]
    s1_109 = h[h.find('어디서 오나'):h.find('어디서 오나') + 3000]
    cases.append(('R109', '1절 "어디서 오나" 막대: 일부 세션에만 실린 출처는 "실린 세션 n/N"을 붙임(전제: 그런 출처가 있음), 막대 기준을 밝힘',
                  bool(part109) and all(('%d/%d 세션' % (PS109[k]['sessions'], LS109)) in s1_109 for k in part109) and '실린 세션에서의 가운데 값' in s1_109))
    R110 = copy.deepcopy(R)
    dd = os.path.join(P['PROJ'], 'CLAUDE.md'); de = os.path.join(P['H'], '.claude', 'CLAUDE.md')
    R110['content']['dups'] = [dict(copies=False, one_file=True, kind='same', items=[dict(path=dd, text='반복 %d' % i), dict(path=dd, text='반복 %d' % i)]) for i in range(3)] + [
        dict(copies=False, one_file=False, kind='same', items=[dict(path=dd, text='겹친 줄'), dict(path=de, text='겹친 줄')])]
    h110 = report.render(R110, out)
    f110 = first(h110)
    cases.append(('R110', '같은 줄: 할 일에는 여러 파일에 걸친 묶음만 세고(1묶음), 한 파일 안 반복(3묶음)은 따로 적음', '같은 줄 1묶음' in f110 and '(개인용, 선택)' in f110 and '한 파일 안 반복 3묶음' in h110))
    report.render(copy.deepcopy(R51b), out)
    sm111 = dict(getattr(report.render, 'summary', {}) or {})
    eff111 = sm111.get('eff') or []
    cases.append(('R111', '앱 홈에 넘길 것: 배지·결론·효과 줄(이름·값·출처, 진단서 첫 화면과 같은 줄)·할 일',
                  sm111.get('badge') in ('정리 권장', '검토할 것', '크게 정리할 플러그인 없음') and bool(sm111.get('one')) and [x.get('k') for x in eff111][:1] == ['사용량']
                  and eff111[-1].get('k') == '잃는 것' and all(x.get('v') for x in eff111) and any('−30%' in x.get('v', '') and x.get('src') == '실측' for x in eff111) and len(sm111.get('todo') or []) >= 1 and not any('바꾸는 법' in t or '찾지 못함' in t for t in sm111['todo'])))
    # ---- 3단계 검증 뒤 고침(사람 승인 기준표 2026-12-24)
    cases.append(('R120', '원본 맨 위 경고 상자: 공유용 파일(진단서-공유용-날짜.html)과 앱 공유하기를 안내, "다음 버전" 말 없음',
                  'class="share"' in h and '진단서-공유용-' in h.split('class="share"')[1][:600] and '앱 › 공유하기' in h and '다음 버전의 공유용' not in h))
    DOT = os.path.join(os.path.dirname(P['H']), 'john.doe')
    enc_ = lambda x: re.sub(r'[^A-Za-z0-9]', '-', x)
    js121 = json.dumps(RS, ensure_ascii=False).replace(enc_(P['H']), enc_(DOT)).replace(P['H'], DOT)
    R121 = json.loads(js121)
    mp121 = os.path.join(DOT, '.claude', 'projects', enc_(os.path.join(DOT, 'work', 'proj')), 'memory', 'MEMORY.md')   # 기억 폴더 이름 꼴(-Users-john-doe-…)
    R121['content']['docs'].append(dict(path=mp121, kind='기억', load='always', chars=50, comment_chars=0, units=0, cond_units=0, cond_chars=0))
    R121['scan']['start_docs'][mp121] = dict(type='AutoMem', chars=50, sessions=1)
    old_home = os.environ.get('HOME'); os.environ['HOME'] = DOT
    try:
        hn121 = report.render(copy.deepcopy(R121), out)
        hs121 = report.render(copy.deepcopy(R121), out, share=True)
    finally:
        os.environ['HOME'] = old_home
    if not ('john.doe' in hn121 and 'john-doe' in hn121 and 'john' not in hs121):
        print('  R121', 'john.doe' in hn121, 'john-doe' in hn121, re.findall(r'.{30}john.{20}', hs121)[:3])
    cases.append(('R121', '사용자 이름에 점이 들어도(john.doe) 공유용에 이름이 남지 않음 — 폴더 이름 꼴(john-doe)도(전제: 원본에는 둘 다 있음)',
                  'john.doe' in hn121 and 'john-doe' in hn121 and 'john' not in hs121))
    tagbal = lambda d: all(len(re.findall(r'<%s[\s>]' % t, d)) == d.count('</%s>' % t) for t in ('div', 'details', 'table', 'section'))
    cases.append(('R122', '공유용·원본 모두 태그 짝이 맞음(div·details·table·section)', tagbal(hs) and tagbal(hn) and tagbal(hp)))
    R123 = copy.deepcopy(RS)
    W = os.path.join(P['H'], 'work')
    R123['scan']['cwds'] = list(R123['scan']['cwds']) + [os.path.join(W, 'MKPROJ', 'docs'), os.path.join(W, 'MKPROJ', 'src'), os.path.join(W, 'main')]
    mp123 = os.path.join(P['H'], '.claude', 'projects', enc_(os.path.join(W, 'MKMEMONLY')), 'memory', 'MEMORY.md')
    dp123 = os.path.join(W, 'MKPROJ', 'docs', 'CLAUDE.md')   # 하위 폴더 세션의 프로젝트 문서(경로가 진단서에 나옴)
    R123['content']['docs'].append(dict(path=dp123, kind='프로젝트', load='always', chars=40, comment_chars=0, units=0, cond_units=0, cond_chars=0))
    R123['scan']['start_docs'][dp123] = dict(type='Project', chars=40, sessions=1)
    R123['content']['docs'].append(dict(path=mp123, kind='기억', load='always', chars=50, comment_chars=0, units=0, cond_units=0, cond_chars=0))
    R123['scan']['start_docs'][mp123] = dict(type='AutoMem', chars=50, sessions=1)
    os.environ['HOME'] = P['H']
    try:
        hs123 = report.render(copy.deepcopy(R123), out, share=True)
        hp123 = report.render(copy.deepcopy(R123), out, share=True, hide_projects=True)
        pinfo123 = dict(getattr(report.render, 'share_info', {}) or {})
    finally:
        os.environ['HOME'] = old_home
    tx123 = re.sub(r'<[^>]+>', ' ', hp123)
    cases.append(('R123', '프로젝트 이름 가리기: 홈 아래 경로를 통째로("~/프로젝트 A/…") — 하위 폴더에서 연 프로젝트(MKPROJ)·기억 폴더에만 있는 것(MKMEMONLY)도, 폴더 이름이 main이어도 태그는 그대로(전제: 기본 공유용엔 이름이 있음)',
                  'MKPROJ' in hs123 and 'MKMEMONLY' in hs123 and 'MKPROJ' not in hp123 and 'MKMEMONLY' not in hp123 and '~/프로젝트 ' in hp123
                  and hp123.count('<main') == hs123.count('<main') and tagbal(hp123) and pinfo123.get('projects', 0) >= 3 and not re.search(r'~/work/main\b', tx123)))
    h124 = report.render(copy.deepcopy(R51b), out)
    sm124 = dict(getattr(report.render, 'summary', {}) or {})
    one124 = re.search(r'<div class="one">.*?</div>', h124, re.S).group(0)
    card124 = h124[h124.find('id="opt1"'):h124.find('id="opt1"') + 4000]
    pr124 = (re.search(r'<pre id="ho">(.*?)</pre>', h124, re.S) or re.search('x', 'x')).group(0)
    cases.append(('R124', '쓰는 플러그인 + 실측: 결론 한 줄(앱 홈 포함)은 끄기를 권하지 않고 "직접 판단", 카드에 부르던 기능·"도움이 되면 그대로", 붙여 넣을 글도 검토, "검토(검토)" 없음(전제: 부른 기록·실측 있음)',
                  R51b['scan']['uses'].get('plugin:pl', 0) > 0 and bool(R51b.get('measure')) and '꺼도 효과가 가장 큽니다' not in one124 and '직접 판단' in one124
                  and '꺼도 효과가 가장 큽니다' not in sm124.get('one', 'x') and '직접 판단' in sm124.get('one', '') and '부르던 기능' in card124 and '도움이 되면 그대로' in card124 and '끄면 줄어드는 것' in card124 and '기대 효과' not in card124[:card124.find('id="opt2"') if 'id="opt2"' in card124 else 4000]
                  and '검토' in pr124 and '검토(검토)' not in h124 and not any('검토(검토)' in t for t in sm124.get('todo') or [])))
    RS125 = copy.deepcopy(RS)
    for hh in RS125['structure']['hook_list']:
        hh['command'] = hh['command'] + ' --key MK-HOOKCMD'
    for x in RS125['rx']:
        if x['kind'] in ('answer', 'answer_block'):
            x['title'] = 'MK-HOOKSAY ' + x['title']; x['sample'] = 'MK-HOOKSAY 예문'
        if x['kind'] == 'block':
            x['title'] = 'MK-HOOKSAY ' + x['title']
    os.environ['HOME'] = P['H']
    try:
        hn125 = report.render(copy.deepcopy(RS125), out)
        hs125 = report.render(copy.deepcopy(RS125), out, share=True)
    finally:
        os.environ['HOME'] = old_home
    kinds125 = {x['kind'] for x in RS125['rx']}
    cases.append(('R125', '공유용: 훅 명령 원문과 훅이 낸 글(막힘 글·다시 쓰게 한 글·예문)을 가림, 원본에는 있음(전제: 막힘·다시 쓰게 함이 있음)',
                  {'block', 'answer_block'} <= kinds125 and 'MK-HOOKSAY 예문' in hn125 and 'MK-HOOKCMD' in hn125 and 'MK-HOOKSAY' in hn125 and 'MK-HOOKCMD' not in hs125 and 'MK-HOOKSAY' not in hs125))
    R126b = copy.deepcopy(R)
    R126b['structure']['plugins'] = [x for x in R126b['structure']['plugins'] if x['name'] == 'pl']
    R126b['structure']['mcp'] = []
    R126b['rx'] = [x for x in R126b['rx'] if x['kind'] != 'idle' or x['source'] == 'plugin:pl']
    report.render(R126b, out)
    sm126 = dict(getattr(report.render, 'summary', {}) or {})
    report.render(copy.deepcopy(R104), out)
    sm126u = dict(getattr(report.render, 'summary', {}) or {})
    cases.append(('R126', '배지: 쓰는 플러그인만 있으면 "검토할 것", 안 쓰는 플러그인이면 "정리 권장"', sm126.get('badge') == '검토할 것' and sm126u.get('badge') == '정리 권장'))
    R126c = copy.deepcopy(R104)   # 안 쓰는 큰 플러그인 하나뿐(다른 안 쓰는 항목 없음)
    R126c['rx'] = [x for x in R126c['rx'] if x['kind'] != 'idle' or x['source'] == 'plugin:pl']
    report.render(R126c, out)
    cases.append(('R138', '배지: 안 쓰는 큰 플러그인 하나만 있어도 "정리 권장"(전제: 다른 안 쓰는 항목이 없음)', dict(report.render.summary).get('badge') == '정리 권장' and not [x for x in R126c['rx'] if x['kind'] == 'idle' and x['source'] != 'plugin:pl']))
    if sm126.get('badge') != '검토할 것':
        print('  R126 배지:', sm126.get('badge'), sm126.get('todo'))
    R127 = copy.deepcopy(R74)
    base127 = copy.deepcopy(R127['scan']['listing_series'][0])
    same127 = []
    for sh_, nn_ in ((10, 5), (20, 7), (60, 30)):   # 같은 날 목록 셋: 몫 10·20·60%, 이름만 5·7·30
        x_ = copy.deepcopy(base127); x_['chars'] = 1000; x_['by_source'] = {'plugin:pl': sh_ * 10}; x_['name_only'] = nn_
        same127.append(x_)
    R127['scan']['listing_series'] = [x_ for x_ in R127['scan']['listing_series'] if x_['day'] != base127['day']] + same127
    import datetime as _dt127
    prev127 = []
    for k_, sh_, nn_ in ((1, 60, 30), (2, 10, 5)):   # 앞의 이웃한 두 날: 목록 하나씩(60%·30개, 10%·5개) — 기간 끝 날에는 목록이 없음
        x_ = copy.deepcopy(same127[0]); x_['day'] = (_dt127.date.fromisoformat(base127['day']) - _dt127.timedelta(days=k_)).isoformat()
        x_['by_source'] = {'plugin:pl': sh_ * 10}; x_['name_only'] = nn_
        prev127.append(x_)
    R127['scan']['listing_series'] = prev127 + same127
    ndays127 = len({x_['day'] for x_ in R127['scan']['listing_series']})
    c5_127 = (re.search(r'<figure class="ch c5">.*?</figure>', report.render(R127, out), re.S) or re.search('x', 'x')).group(0)
    import diagnose as _D127
    end127 = _D127.local_day(R74['scan']['end'])[5:]
    def apart127(c_):   # 점의 지름·네모의 너비만큼 떨어졌나
        ds = sorted((float(x_), 2 * float(r_)) for x_, r_ in re.findall(r'class="sdot" cx="([\d.]+)" cy="[\d.]+" r="([\d.]+)"', c_))
        sq = sorted((float(x_), float(w_)) for x_, w_ in re.findall(r'class="ndot" x="([\d.]+)" y="[\d.]+" width="([\d.]+)"', c_))
        return len(ds), len(sq), all(b_[0] - a_[0] >= a_[1] for g_ in (ds, sq) for a_, b_ in zip(g_, g_[1:]))
    # 점과 선이 값 자리에 있나: 앞 두 날의 점(60%·10%)이 곧 그날 범위 선의 두 끝, 가운데 값(20%·7개)은 그 사이 비율대로
    def placed127(dot, line, frac):
        ys = [y_ for _, y_ in sorted(dot)]; near = lambda a_, b_: abs(a_ - b_) < 0.2
        return len(ys) == 3 and len(line) == 1 and near(min(line[0]), ys[1]) and near(max(line[0]), ys[0]) and near(ys[2], ys[0] - frac * (ys[0] - ys[1])) and ys[0] - ys[1] > 5
    nums = lambda pat: [tuple(float(v_) for v_ in m_) for m_ in re.findall(pat, c5_127)]
    place127 = (placed127(nums(r'class="sdot" cx="([\d.]+)" cy="([\d.]+)"'), nums(r'class="srange" x1="[\d.]+" y1="([\d.]+)" x2="[\d.]+" y2="([\d.]+)"'), 0.2)
                and placed127([(x_, y_ + h_ / 2) for x_, y_, h_ in nums(r'class="ndot" x="([\d.]+)" y="([\d.]+)" width="[\d.]+" height="([\d.]+)"')], nums(r'class="nrange" x1="[\d.]+" y1="([\d.]+)" x2="[\d.]+" y2="([\d.]+)"'), 0.08))
    noend127 = _D127.local_day(R127['scan']['end']) not in {x_['day'] for x_ in R127['scan']['listing_series']}
    R127l = copy.deepcopy(R127); R127l['scan']['begin'] = '2026-09-22T00:00:00.000Z'   # 90일 기간
    l127 = (re.search(r'<figure class="ch c5">.*?</figure>', report.render(R127l, out), re.S) or re.search('x', 'x')).group(0)
    cases.append(('R127', '날짜별 변화 그림: 가로축이 기간 끝 날짜까지, 하루에 점 하나(가운데 값 20%·7개)와 범위 선(10~60%·5~30개), 이웃한 날 점끼리 지름만큼 떨어짐(30일·90일), 표에는 목록마다 한 줄점과 선이 값 자리에 있음(전제: 같은 날 목록 셋, 기간 끝 날에는 목록 없음)',
                  noend127 and place127 and (end127 + '</text>') in c5_127 and ndays127 == 3 and apart127(c5_127) == (ndays127, ndays127, True) and '09-2' in l127 and apart127(l127) == (ndays127, ndays127, True)
                  and '가운데 20%' in c5_127 and '10~60%' in c5_127 and '가운데 7개' in c5_127 and '5~30개' in c5_127 and c5_127.count('class="srange"') == 1 and c5_127.count('class="nrange"') == 1
                  and c5_127.count('<tr>') == 1 + len(R127['scan']['listing_series'])))
    R128 = copy.deepcopy(R)
    R128['scan']['use_items']['plugin:pl'] = dict([('?', 50)] + [('pl:k%d' % i, 10 - i) for i in range(4)])
    h128 = report.render(R128, out)
    cases.append(('R128', '부른 기능 목록은 "?"를 뺀 뒤 3개(pl:k0·k1·k2)', all(('pl:k%d' % i) in first(h128) for i in range(3)) and '? 50번' not in h128))
    # ---- 재검증 1회차 뒤(사람 결정 2026-12-24): 공유용은 그리기 전에 자료에서 가림
    def at_home(base, home, **kw):
        """자료의 홈을 다른 이름으로 바꿔(폴더 꼴 -Users-…도) 그 홈으로 그린다"""
        r_ = json.loads(json.dumps(base, ensure_ascii=False).replace(enc_(P['H']), enc_(home)).replace(P['H'], home))
        fn = kw.pop('fn', None)
        if fn:
            fn(r_, home)
        old = os.environ.get('HOME'); os.environ['HOME'] = home
        try:
            return report.render(copy.deepcopy(r_), out, **kw), r_
        finally:
            os.environ['HOME'] = old

    def add_doc(r_, cwd, doc=None, mem=True):
        r_['scan']['cwds'] = list(r_['scan']['cwds']) + [cwd]
        cfg_ = r_['read']['config']
        for pth, kd, ty in ([(doc or os.path.join(cwd, 'CLAUDE.md'), '지시 문서', 'Project')] + ([(os.path.join(cfg_, 'projects', enc_(cwd), 'memory', 'MEMORY.md'), '기억', 'AutoMem')] if mem else [])):
            r_['content']['docs'].append(dict(path=pth, kind=kd, load='always', chars=50, comment_chars=0, units=0, cond_units=0, cond_chars=0))
            r_['scan']['start_docs'][pth] = dict(type=ty, chars=50, sessions=1)

    plain_ = lambda d: html.unescape(d)
    bad131, pre131 = [], []
    for u131 in ('john.doe', 'kim_lee', 'minsu', '홍길동', 'Hong Gil'):
        def names131(r_, home, u=u131):
            for f_ in (u + '.github.io', u + '-notes', 'my_' + u, u + '2', u.upper() + '-x', re.sub(r'[\W_]', '-', u) + '-old', re.sub(r'[\W_]', '_', u) + 'x', re.sub(r'[\W_]', '', u)):
                add_doc(r_, os.path.join(home, 'work', f_))
        home131 = os.path.join(os.path.dirname(P['H']), u131)
        look = re.compile('[^A-Za-z0-9]?'.join(re.escape(x_) for x_ in re.split(r'[^\w]|_', u131)), re.I)
        o131, _r = at_home(RS, home131, fn=names131)
        if len(look.findall(plain_(o131))) < 10:
            pre131.append(u131)
        for hide_ in (False, True):
            d_, _r = at_home(RS, home131, fn=names131, share=True, hide_projects=hide_)
            left = [plain_(d_)[max(0, m_.start() - 25):m_.end() + 15] for m_ in look.finditer(plain_(d_))]
            if left:
                bad131.append((u131, hide_, left[:3]))
    if bad131 or pre131:
        print('  R131', bad131[:4], '전제 안 됨:', pre131)
    cases.append(('R131', '사용자 이름이 폴더 이름에 섞여도(이름.github.io·이름-notes·my_이름·이름2·대문자·점과 밑줄을 줄표로 바꾼 꼴·붙여 쓴 꼴) 공유용에 남지 않음 — 이름 5가지, 가리기 켬·끔(전제: 원본에는 10곳 이상)', not bad131 and not pre131))

    def shapes132(r_, home):
        w_ = os.path.join(home, 'work')
        add_doc(r_, os.path.join(w_, 'ZSUB', 'packages', 'api'), doc=os.path.join(w_, 'ZSUB', 'CLAUDE.md'))   # 하위 폴더에서 열고 상위 지시 문서가 읽힘
        add_doc(r_, os.path.join(w_, 'R&D-ZAMP')); add_doc(r_, os.path.join(w_, 'Q7')); add_doc(r_, os.path.join(w_, "ZQ'uo te"))
        add_doc(r_, '/Volumes/ZDISK/ZOUT'); add_doc(r_, '/opt/ZOPT/app')
        add_doc(r_, os.path.join(w_, 'ZDEEP'), doc=os.path.join(w_, 'ZDEEP', 'ZINNER', 'ZLEAF', 'CLAUDE.md'))
        for n_ in ('main', 'body', 'table', 'details', 'function', 'color', 'Claude', 'skill', 'docs', 'pl'):
            add_doc(r_, os.path.join(home, n_))
        cfg_ = r_['read']['config']
        r_['content']['docs'].append(dict(path=os.path.join(cfg_, 'skills', 'docs', 'SKILL.md'), kind='skill', load='on_demand', chars=70, comment_chars=0, units=0, cond_units=0, cond_chars=0))
        m_ = os.path.join(cfg_, 'projects', enc_(os.path.join(w_, 'ZDEEP')), 'memory', 'project_ZDEEP_note.md')   # 기억 파일 이름에 프로젝트 이름
        r_['content']['docs'].append(dict(path=m_, kind='기억', load='on_demand', chars=60, comment_chars=0, units=0, cond_units=0, cond_chars=0))
        r_['structure']['files'][m_] = dict(kind='기억', modified='2026-12-01')
        r_['notices'] = list(r_.get('notices') or []) + ['읽지 못한 파일: %s/ZDEEP/x.txt, /Volumes/ZDISK/ZOUT/y.txt, /srv/ZETC/ZDATA/z.txt, /usr/local/bin/toolx' % w_]
    o132, r132 = at_home(RS, P['H'], fn=shapes132)
    s132, _r = at_home(RS, P['H'], fn=shapes132, share=True)
    p132, _r = at_home(RS, P['H'], fn=shapes132, share=True, hide_projects=True)
    names132 = ('ZSUB', 'ZAMP', 'Q7', 'ZQ', 'ZDISK', 'ZOUT', 'ZOPT', 'ZDEEP', 'ZINNER', 'ZLEAF', 'ZETC', 'ZDATA')
    left132 = {n_: plain_(p132)[max(0, plain_(p132).find(n_) - 40):plain_(p132).find(n_) + 20] for n_ in names132 if n_ in plain_(p132)}
    if left132:
        print('  R132', left132)
    cases.append(('R132', '프로젝트 가리기: 상위 폴더·&·따옴표·두 글자·홈 밖(/Volumes·/opt)·하위 폴더·기억 파일 이름·알림 글 어디에도 이름이 없음(title 속성 포함, 전제: 원본에는 모두 있음)',
                  all(n_ in plain_(o132) for n_ in names132) and not left132 and '/usr/local/bin/toolx' in p132))
    block = lambda d, t: re.findall(r'<%s[\s>].*?</%s>' % (t, t), d, re.S)
    svgless = lambda d: re.findall(r'<(?!/)([a-z0-9]+)', d)
    twice = re.findall(r'프로젝트 [A-Z0-9]+[^<"]{0,3}/프로젝트 [A-Z0-9]+', p132)
    c133 = dict(style=block(p132, 'style') == block(o132, 'style'), script=block(p132, 'script') == block(o132, 'script'), h1=block(p132, 'h1') == block(o132, 'h1'),
                h2=block(p132, 'h2') == block(s132, 'h2'), tags=sorted(x_ for x_ in svgless(p132) if x_ != 'text') == sorted(x_ for x_ in svgless(s132) if x_ != 'text'), skill='skills/docs/SKILL.md' in s132 and 'skills/docs/' not in p132, twice=not twice, plug='pl 플러그인' in p132)
    if not all(c133.values()):
        print('  R133', c133, twice[:3])
    cases.append(('R133', '프로젝트 가리기: 폴더 이름이 main·body·details·function·Claude·skill·docs여도 꾸밈·스크립트·제목·태그 수가 그대로, 같은 이름의 플러그인은 그대로(계정 skill skills/docs/는 기본 공유용에서만 그대로), "프로젝트 G/프로젝트 G"처럼 겹치지 않음', all(c133.values())))
    num_ = lambda d: re.findall(r'\d[\d,.]*', re.sub(r'프로젝트 [A-Z0-9]+|폴더 \d+|파일 \d+|이름 \d+|기억 \d+|세션 \d+', '', re.sub(r'<[^>]+>', ' ', d.split('id="sum"')[1].split('부록 — ')[0])))
    cases.append(('R134', '가려도 "요약"의 숫자는 공유용 기본 판과 같고, 문서 줄 수·그림 점 수도 같음(가린 이름이 겹쳐 합쳐지지 않음)',
                  num_(p132) == num_(s132) and len(num_(p132)) > 10 and p132.count('<tr') == s132.count('<tr') and p132.count('<circle') == s132.count('<circle')))

    def hooks135(r_, home):
        hl = r_['structure']['hook_list']
        mine_ = [x_ for x_ in hl if x_['plugin'] == 'pl']
        own_ = [x_ for x_ in hl if not x_['plugin']]
        own_[0].update(command='python3 /opt/h/notify.py SECRETkey123', status='')
        own_[1].update(command='bash /opt/h/ping.sh', status='ZSTATUS 상태 글', matcher='Bash(SECRETcond)')
        own_[2].update(matcher='Edit|Write', event='PreToolUse', command='bash /opt/h/gate.sh --x', status='')
        mine_[0].update(command='node "${CLAUDE_PLUGIN_ROOT}/guard.js" SECRETkey456', status='')
        mine_[0]['runs'] = dict(mine_[0]['runs'], runs=99)
        mine_[1].update(command='SECRETcmd789 --x', status='ZSTATUS2')
        mine_[1]['runs'] = dict(mine_[1]['runs'], runs=98)
        r_['rx'].append(dict(copy.deepcopy(next(x_ for x_ in r_['rx'] if x_['kind'] == 'block')), title='ZBLOCK', found_in=['/opt/h/gate.sh']))
        r_['rx'].append(dict(kind='auto', title='ZAUTO 첫 글', count=7, found_in=[os.path.join(next(x_ for x_ in r_['structure']['plugins'] if x_['name'] == 'pl')['paths'][0], 'a.js')], by_project=[], recent=[], note='', limits=''))
    o135, _r = at_home(RS, P['H'], fn=hooks135)
    left135 = []
    blk135 = [o135.count('막힘 문구가 이 스크립트에 있음')]
    masked135 = report.ShareMask(_r, True, P['H']).apply(_r)['structure']['hook_list']
    left135 += [m_ for m_ in ('SECRET', 'ZSTATUS') if m_ in json.dumps(masked135, ensure_ascii=False)]
    for hide_ in (False, True):
        s135, _r = at_home(RS, P['H'], fn=hooks135, share=True, hide_projects=hide_)
        blk135.append(s135.count('막힘 문구가 이 스크립트에 있음'))
        left135 += [m_ for m_ in ('SECRETkey123', 'SECRETkey456', 'SECRETcmd789', 'SECRETcond', 'ZSTATUS', 'ZAUTO', 'ZBLOCK') if m_ in s135] + ['%s 없음' % m_ for m_ in ('>notify<', 'guard 99번', '>ping<', 'Edit|Write') if m_ not in s135]
    card135 = o135[o135.find('id="opt1"'):o135.find('id="opt2"')]
    if left135 or not blk135[0] or len(set(blk135)) != 1:
        print('  R135', left135, blk135)
    cases.append(('R135', '공유용 훅 이름은 스크립트 파일 이름만: 명령 끝 인자(영문·숫자 열쇠)·사람이 적은 상태 글·조건 글·스크립트 없는 명령·개선안 카드의 따로 실행 첫 글이 없음(전제: 원본의 훅 표와 개선안 카드에는 있음), 훅의 "막힘 문구가 이 스크립트에 있음"은 원본과 같은 수',
                  not left135 and blk135[0] >= 1 and len(set(blk135)) == 1 and all(m_ in o135 for m_ in ('SECRETkey123', 'SECRETkey456', 'SECRETcmd789', 'SECRETcond', 'ZSTATUS')) and 'ZAUTO' in card135 and 'ZSTATUS2' in card135))
    d136 = tempfile.mkdtemp(prefix='ad-share0-')
    j136 = os.path.join(d136, 'result.json'); json.dump(RS, open(j136, 'w', encoding='utf8'), ensure_ascii=False)
    report.main([j136, os.path.join(d136, 'index.html')])
    before136 = {f_: open(os.path.join(d136, f_), encoding='utf8').read() for f_ in os.listdir(d136)}
    real_render = report.render
    def broken(*a_, **k_):
        raise RuntimeError('일부러 낸 그리기 실패')
    err136 = ''
    report.render = broken
    try:
        report.main(['--share-only', '--hide-projects', j136, os.path.join(d136, 'index.html')])
    except RuntimeError as ex_:
        err136 = str(ex_)
    finally:
        report.render = real_render
    after136 = {f_: open(os.path.join(d136, f_), encoding='utf8').read() for f_ in os.listdir(d136)}
    cases.append(('R136', '공유용을 다시 만들다 그리기가 실패하면 있던 파일이 그대로 남음(0바이트가 되지 않음, 전제: 실제로 실패함)', '일부러' in err136 and before136 == after136 and any('공유용' in f_ and len(t_) > 1000 for f_, t_ in before136.items())))

    def memonly(r_, home):
        r_['scan']['cwds'], r_['scan']['session_cwds'] = [], []
        r_['structure']['projects'] = []
        cfg_ = r_['read']['config']
        r_['content']['docs'] = [dict(path=os.path.join(cfg_, 'projects', enc_(os.path.join(home, 'work', n_)), 'memory', 'MEMORY.md'), kind='기억', load='always', chars=50, comment_chars=0, units=0, cond_units=0, cond_chars=0) for n_ in ('m1', 'm2', 'm3', 'm4')]
        r_['structure']['files'] = {}
        r_['scan']['start_docs'] = {}
    _h, r137 = at_home(RS, P['H'], fn=memonly)
    old_home = os.environ.get('HOME'); os.environ['HOME'] = P['H']
    try:
        pj137 = report.share_projects(r137)
        pj129 = report.share_projects(RS)
    finally:
        os.environ['HOME'] = old_home
    want129 = {enc_(c_) for c_ in list(RS['scan']['cwds']) + list(RS['scan'].get('session_cwds') or []) + [q_['cwd'] for q_ in RS['structure']['projects']] if c_ not in (P['H'], '/')}
    want129 |= {m_.group(1) for x_ in list(RS['structure']['files']) + [d_['path'] for d_ in RS['content']['docs']] + list(RS['scan']['start_docs']) for m_ in [re.search(r'/projects/(-[^/]+)/', x_)] if m_ and m_.group(1) != enc_(P['H'])}
    if pj129['n'] != len(want129) or pj137['n'] != 4:
        print('  R137', pj129, len(want129), pj137)
    cases.append(('R137', '가릴 프로젝트 수가 정확히 맞고(많지도 적지도 않게), 기억 폴더에서만 아는 프로젝트도 예가 비지 않음', pj129['n'] == len(want129) >= 1 and pj137['n'] == 4 and pj137['examples'] == ['work-m1', 'work-m2', 'work-m3']))
    # 사람 결정 2026-12-24(재검증 2회차 뒤): 프로젝트 가리기 판에서는 직접 만든 규칙·agent·명령·skill 이름을 비교하지 않고 모두 번호로
    own141 = ['rules/ZR1.md', 'rules/sub/ZR2.md', 'agents/ZA1.md', 'agents/ZA2-bot.md', 'commands/ZC1.md', 'commands/zns/ZC2.md', 'skills/ZS1/SKILL.md', 'skills/ZS2/SKILL.md', 'skills/ZS1/ref/ZREF.md', 'skills/synced/u1/ZSYN/SKILL.md', 'zother/ZO.md', 'worktrees/ZWT/CLAUDE.md']
    def own_docs(r_, home):
        for b_ in (r_['read']['config'], os.path.join(home, 'work', 'ZPROJ', '.claude')):
            for x_ in own141:
                k_ = {'r': '지시 문서', 'a': 'agent', 'c': '명령', 's': 'skill'}.get(x_[0], '지시 문서')
                r_['content']['docs'].append(dict(path=os.path.join(b_, x_), kind=k_, load='always', chars=50, comment_chars=0, units=0, cond_units=0, cond_chars=0))
                r_['structure']['files'][os.path.join(b_, x_)] = dict(kind=k_, modified='2026-12-01')
        r_['scan']['cwds'] = list(r_['scan']['cwds']) + [os.path.join(home, 'work', 'ZPROJ')]
        r_['structure']['projects'].append(dict(copy.deepcopy(r_['structure']['projects'][0]), cwd=os.path.join(home, 'work', 'ZPROJ')))   # 엔진은 문서가 있는 작업 폴더를 여기에도 넣음
        r_['notices'] = list(r_.get('notices') or []) + ['못 읽음: ' + ', '.join(os.path.join(b_, x_) for x_ in own141 for b_ in (r_['read']['config'], os.path.join(home, 'work', 'ZPROJ', '.claude')))]
        r_['structure']['hook_list'][0].update(command='bash ~/.claude/hooks/ZPROJgate.sh', status='')
        r_['structure']['hook_list'][1].update(command='bash ~/.claude/hooks/plainhook.sh', status='')
    o141, r141 = at_home(RS, P['H'], fn=own_docs)
    s141, _r = at_home(RS, P['H'], fn=own_docs, share=True)
    p141, _r = at_home(RS, P['H'], fn=own_docs, share=True, hide_projects=True)
    names141 = ['ZR1', 'ZR2', 'ZA1', 'ZA2', 'ZC1', 'zns', 'ZC2', 'ZS1', 'ZS2', 'ZREF', 'ZSYN', 'zother', 'ZO.md', 'ZWT', 'ZPROJ']
    left141 = {n_: p141[max(0, p141.find(n_) - 50):p141.find(n_) + 20] for n_ in names141 if n_ in p141}
    m141 = report.ShareMask(r141, True, P['H'])
    paths141 = [os.path.join(b_, x_) for x_ in own141 for b_ in (r141['read']['config'], os.path.join(P['H'], 'work', 'ZPROJ', '.claude'))]
    mp141 = [m141.path(x_) for x_ in paths141]
    plug141 = r141['read']['config'] + '/plugins/cache/mkt/pl/1.0/skills/ZKEEP/SKILL.md'
    c141 = dict(pre=all(n_ in o141 for n_ in names141), base=all(n_ in s141 for n_ in names141), left=not left141, uniq=len(set(mp141)) == len(mp141),
                labels=all(re.search(x_, ' '.join(mp141)) for x_ in (r'rules/규칙 \d+\.md', r'agents/agent \d+\.md', r'commands/명령 \d+\.md', r'skills/skill \d+/SKILL\.md', r'skills/synced/u1/skill \d+/SKILL\.md')),
                plug='ZKEEP' in m141.path(plug141), fixed=[m141.path(r141['read']['config'] + x_) for x_ in ('/CLAUDE.md', '/settings.json')] == ['~/.claude/CLAUDE.md', '~/.claude/settings.json'],
                hook='>plainhook<' in p141, band='프로젝트·폴더 이름' in s141.split('class="shareband"')[1][:900] and '직접 만든' in p141.split('class="shareband"')[1][:900] and '직접 만든' not in s141.split('class="shareband"')[1][:900], rows=p141.count('<tr') == s141.count('<tr'))
    if not all(c141.values()):
        print('  R141', c141, left141, sorted(mp141))
    cases.append(('R141', '프로젝트 가리기 판: 직접 만든 규칙·agent·명령·skill(계정·프로젝트·claude.ai에서 받은 것·하위 폴더)과 .claude 안의 모르는 이름은 모두 번호("규칙 1"·"skill 2"), 서로 다른 것은 다르게, 플러그인이 준 이름과 정해진 파일 이름은 그대로, 맨 위 띠에 알림(전제: 원본과 기본 공유용에는 모두 있음)', all(c141.values())))
    # 가린 이름이 겹치지 않음·시험이 놓치던 자리(재검증 2회차 N2~N4): 가리는 함수를 바로 부름
    h140 = os.path.join(os.path.dirname(P['H']), 'john.doe'); w140 = h140 + '/work/ZPROJ'
    r140 = dict(read=dict(config=h140 + '/.claude'), scan=dict(cwds=[w140, h140 + '/.orca/worktrees/ZTREE/sub']), rx=[],
                content=dict(docs=[dict(path=h140 + '/.claude/projects/' + enc_(h140 + '/work/my-john.doe-mem') + '/memory/MEMORY.md')]),
                structure=dict(projects=[], plugins=[], hook_list=[dict(command='bash /x/ZPROJ-gate.sh', event='Stop', status='')]))
    mb140, mh140 = report.ShareMask(r140, False, h140), report.ShareMask(r140, True, h140)
    many140 = [w140 + x_ for x_ in ('/a/x.md', '/a/y.md', '/b/x.md', '/b/c/x.md', '/x.md', '/a', '/b', '/CLAUDE.md', '/a/CLAUDE.md', '/b/CLAUDE.md')] + ['/srv/q/x.md', '/srv/q/y.md', '/srv/r/x.md'] \
        + [h140 + '/.claude/projects/' + enc_(w140) + '/memory/' + x_ for x_ in ('MEMORY.md', 'a.md', 'b.md')] + [h140 + '/.orca/worktrees/' + x_ + '/CLAUDE.md' for x_ in ('ZTREE', 'ZTWO')]
    out140 = [mh140.path(x_) for x_ in many140]
    base140 = [mb140.path(h140 + '/work/' + x_) for x_ in ('john.doe', 'John-Doe', 'john_doe')] + [mb140.path('/Volumes/john.doe/x')]
    mem140 = mb140.path(r140['content']['docs'][0]['path'])
    t140 = mh140.text('기록 %s 과 %s/a/x.md' % (enc_(w140), w140))
    hk140 = mh140.apply(r140)['structure']['hook_list'][0]['share_name']
    f140 = os.path.join(d136, 'keep.txt'); open(f140, 'w').write('있던 글')
    real_replace = os.replace
    def noreplace(*a_):
        raise OSError('일부러 낸 바꾸기 실패')
    os.replace = noreplace
    try:
        report.write_whole(f140, '새 글'); hit140 = False
    except OSError:
        hit140 = True
    finally:
        os.replace = real_replace
    c140 = dict(uniq=len(set(out140)) == len(many140), hidden=not re.search('ZPROJ|ZTREE|ZTWO|john|srv', ' '.join(out140), re.I), base=len(set(base140)) == 4 and not re.search('john', ' '.join(base140), re.I),
                mem='john' not in mem140.lower() and 'MEMORY.md' in mem140, text='ZPROJ' not in t140 and mh140.labels[w140] in t140, hook='ZPROJ' not in hk140 and bool(hk140), keep=hit140 and open(f140).read() == '있던 글')
    if not all(c140.values()):
        print('  R140', c140, out140, base140, mem140, t140, hk140)
    cases.append(('R140', '가린 경로는 서로 다른 것이 서로 다르게 남고(같은 폴더의 파일·기억·홈 밖·작업 트리), 도구 폴더의 작업 트리 이름·기억 폴더와 홈 밖 경로 속 사용자 이름·글 속 폴더 꼴·훅 파일 이름의 프로젝트 이름도 가림, 다 쓴 뒤에만 바꿔 넣음', all(c140.values())))
    RS139 = copy.deepcopy(RS)   # 공유용에 안 보이는 글(Claude 제안)에만 나오는 기억 폴더는 가린 수에 넣지 않음
    RS139['review']['suggestions'][0]['change'] = '%s/projects/%s/memory/ 로 옮김' % (RS139['read']['config'], enc_(os.path.join(P['H'], 'work', 'only-in-text')))
    os.environ['HOME'] = P['H']
    try:
        d139 = report.render(copy.deepcopy(RS139), out, share=True, hide_projects=True); i139 = dict(report.render.share_info); n139 = report.share_projects(RS139)['n']
    finally:
        os.environ['HOME'] = old_home
    cases.append(('R139', '맨 위 띠의 "다른 프로젝트 이름 N개"는 공유하기 시트의 N과 같고, 가린 경로 수는 진단서에 보이는 자리만 셈', i139['projects'] == n139 == pj129['n'] and ('다른 프로젝트 이름 %d개' % n139) in d139
                  and i139['paths'] == len(re.findall(r'~(?=[/<"&])|\(사용자\)|\(홈 밖\)|\(설정 폴더\)', d139.split('class="shareband"')[0] + d139.split('class="shareband"')[1].split('</div></div>', 1)[1])) > 0))
    R130 = copy.deepcopy(RS)
    next(x_ for x_ in R130['structure']['plugins'] if x_['name'] == 'pl')['description'] = '표 ---|--- 선 홍길동의 진단 a-b-c'
    d130, _r = at_home(R130, os.path.join(os.path.dirname(P['H']), '홍길동'), share=True)
    cases.append(('R130', '사용자 이름이 한글이면(폴더 꼴은 ---) 이름만 가리고 문서의 "---"·짧은 줄표는 그대로', '---|---' in d130 and '홍길동' not in d130 and 'a-b-c' in d130))
    # ---- 3단계 ④ 그림 보강
    c5 = (re.search(r'<figure class="ch c5">.*?</figure>', h74, re.S) or re.search('x', 'x')).group(0)
    ser112 = R74['scan']['listing_series']
    R74c = copy.deepcopy(R74)
    for x_ in R74c['scan']['listing_series']:
        x_['cut'], x_['name_only'] = 4, 0
    hc = report.render(R74c, out)
    cases.append(('R182', '설명이 잘린 항목도 이름만 실린 것과 함께 셈: 그림·표·상한 안내가 같은 말을 씀',
                  '이름만 실리거나 설명이 잘린 항목 4/' in hc and '이름만 실리거나 설명이 잘린 항목이 있었고' in hc and '설명 없이 이름만 실린 항목' not in hc))
    R74c['scan']['listing_series'][-1].update(cut=0, items=60)
    hn = report.render(R74c, out)
    cases.append(('R183', '상한 안내: 정리한 효과가 바로 보이게 가장 최근 대화의 수를 함께 말함(그림의 마지막 목록과 같은 수)', '가장 최근 대화에서는 60개 중 0개입니다.' in hn and '가장 최근 대화에서는 %d개 중 4개입니다.' % ser112[-1]['items'] in hc))
    cases.append(('R112', '날짜별 변화 그림: 목록이 실릴 때마다 큰 플러그인 몫(%)과 이름만 실린 항목 수를 날짜 축에(점 = 날 수), 표로 보기',
                  '<figure class="ch c5">' in h74 and c5.count('class="sdot"') == len({x_['day'] for x_ in ser112}) and c5.count('class="ndot"') == len({x_['day'] for x_ in ser112}) and '<details class="tbl">' in c5 and 'role="img"' in c5))
    s3_113 = h87.split('<h2 id="s3">')[1].split('<h2')[0] if '<h2 id="s3">' in h87 else ''
    cases.append(('R113', '3절 표에 "목록 몫"·"MCP 도구 이름" 칸(안 부른 플러그인의 몫 글자가 보임)', '<th>목록 몫</th>' in s3_113 and '<th>MCP 도구 이름</th>' in s3_113 and '4자' in s3_113))
    c2_114 = (re.search(r'<figure class="ch c2">.*?</figure>', h74, re.S) or re.search('x', 'x')).group(0)
    cases.append(('R114', '목록 몫 그림: 상한일 때 목록 합이 머문 범위(가장 작은~큰)를 회색 띠로', 'class="capband"' in c2_114 and '머문 범위' in c2_114))
    R115 = copy.deepcopy(R)
    R115['scan']['blocks'] = [['2026-12-%02dT03:00:00.000Z' % d] + list(R['scan']['blocks'][0][1:]) for d in (1, 1, 1, 2, 2, 3)]   # 막힌 날 3일, 6번
    c4_115 = (re.search(r'<figure class="ch c4">.*?</figure>', report.render(R115, out), re.S) or re.search('x', 'x')).group(0)
    cases.append(('R115', '하루 단위 그림: "막힌 날만 보면 하루 평균 N번(막힌 날 M일)"(6번/3일 = 2번)', '막힌 날만 보면 하루 평균 2번(막힌 날 3일)' in c4_115))
    c1_116 = (re.search(r'<figure class="ch c1">.*?</figure>', h, re.S) or re.search('x', 'x')).group(0)
    cases.append(('R116', '실측이 없어도 그림 ①을 빼지 않고 "잰 값 없음" 빈 칸과 "효과 아님" 몫 줄(전제: 이 자료엔 실측이 없음)', not R.get('measure') and '<figure class="ch c1">' in h and '잰 값 없음' in c1_116 and '효과 아님' in c1_116 and 'class="mdot"' not in c1_116))
    cases.append(('R117', '상한이면 부록 카드의 이름 줄도 "−N개"가 아니라 "목록에서 빠짐(빈자리는 다른 설명이 채움)"', 'skill·명령 이름 <b>−' not in apx79 and '목록에서 빠짐' in apx79))
    cases.append(('R118', '인쇄: 맨 위 요약 칸은 쪽 안에서 나뉠 수 있게(통째로 다음 쪽으로 밀려 1쪽이 비지 않게)', re.search(r'@media print\{[^@]*\.card\.sum\{break-inside:auto', h) is not None))
    cases.append(('R119', '할 일은 카드 모양(한 줄에 하나, 테두리 칸)', h.count('class="todo-card"') == len(re.findall(r'<li class="todo-card">', first(h))) and h.count('class="todo-card"') >= 2 and all(re.search(r'<li class="todo-card"><a href="#opt1">', first(x_)) for x_ in (h, h104))))
    report.USED_MIN = used_min
    # ---- 실사용 후기 1회차(0.8.1): 한 결론 · 전후 · 실제 기간 · 그림 · 빈 칸
    def used(name, chars, uses, on=True, base=None):   # 켠(또는 꺼 둔) 플러그인 하나만 있는 결과
        q = copy.deepcopy(base or R3)
        q['structure']['plugins'].append(dict(name=name, on=on, ids=[name + '@m'], paths=['/없는/' + name], kinds={'skill': 3}, mcp=0, hooks=0, files={}, mcp_names=[]))
        ss = q['scan']['start_size']
        ss['per_source']['plugin:' + name] = dict(skills=3, agents=0, chars=chars, chars_all=chars, tools=0, sessions=1)
        ss['skill_chars_median'] = sum(v['chars_all'] for v in ss['per_source'].values())
        q['scan']['listing_series'] = [dict(day='2026-12-%02d' % d_, chars=ss['skill_chars_median'], items=3, name_only=0, by_source={k: v['chars_all'] for k, v in ss['per_source'].items()}) for d_ in (20, 21, 22)]   # 날마다 같은 목록(옛 자료의 몫 0%가 섞이지 않게)
        q['scan'].setdefault('uses', {})['plugin:' + name] = uses
        q['scan']['uses']['plugin:' + name] = uses
        if not uses and on:
            t_ = copy.deepcopy(next(x for x in R['rx'] if x['kind'] == 'idle')); t_['source'] = 'plugin:' + name; q['rx'].append(t_)
        return q
    draw = lambda q, **k: (report.render(copy.deepcopy(q), out, **k), dict(report.render.summary))
    R3['scan']['coverage']['listings'] = 3
    empty_h, empty_s = draw(R3)
    cases.append(('R150', '개선할 것이 없으면 할 일도 없음(설명을 번호 붙은 할 일로 넣지 않음), 결론은 쉬운 말로 시작', empty_s['todo'] == [] and '지금 할 일이 없습니다' in first(empty_h) and empty_s['one'].startswith('Claude가 시작할 때 쓸데없이 읽는 것이'), ))
    small_h, small_s = draw(used('tiny', 400, 9))
    cases.append(('R151', '잘 쓰는 작은 플러그인(목록 2,000자 미만)은 "가장 많이 차지"·검토 대상으로 올리지 않고, 크면(3,000자) 올림', small_s['badge'] == '크게 정리할 플러그인 없음' and 'tiny' not in small_s['one'] and draw(used('tiny', 3000, 9))[1]['badge'] == '검토할 것'))
    offq = used('mega', 17000, 0, on=False, base=used('git', 3000, 9))
    off_h, off_s = draw(offq)
    cases.append(('R152', '꺼 둔 플러그인은 지금 몫에서 빼고(켠 것만으로 100%), 끄기 전 기록에 있었다고 따로 적음', '100%' in off_s['one'] and '꺼 둔 것' in first(off_h) and 'mega' in first(off_h) and '20,000자' not in first(off_h)))
    only_off = draw(used('mega', 17000, 0, on=False))[0]
    cases.append(('R153', '범례에 이름이 빈 색이 없음(큰 플러그인이 없을 때)', '주황 ·' not in only_off and '주황  ·' not in only_off))
    b1 = draw(used('big', 6300, 0))[0]
    c1_154 = re.search(r'<figure class="ch c1">.*?</figure>', b1, re.S).group(0)
    bar = re.search(r'<rect x="([\d.]+)" y="56" width="([\d.]+)"', c1_154)
    cases.append(('R154', '몫 100% 막대는 0부터 끝까지 채움(오른쪽 끝 조각이 아님)', '목록 중 big 몫 100%' in c1_154 and bool(bar) and float(bar.group(1)) == 200 and float(bar.group(2)) >= 415))
    q5 = used('big', 6300, 0)
    q5['scan']['days'] = 30
    q5['scan']['begin'], q5['scan']['end'] = '2026-11-24T00:00:00+00:00', '2026-12-24T00:00:00+00:00'
    q5['scan']['coverage'].update(window_covered=False, earliest_log='2026-12-09T00:00:00+00:00')
    q5['scan']['blocks'] = [['2026-12-%02dT03:00:00.000Z' % (9 + i)] + list(R['scan']['blocks'][0][1:]) for i in range(16)]
    q5['rx'].append(dict(kind='block', title='막음', count=16, found_in=[], by_tool=[], by_project=[], registered=[], recent=[], note='', limits=''))
    h5, s5 = draw(q5)
    f5 = re.sub(r'<[^>]+>', ' ', first(h5))
    cases.append(('R155', '기록이 16일치면 "16일"로 말하고 16일로 나눔(16번 = 하루 1번), 맨 위 글에 30일이 없음', '16일 동안' in s5['one'] and '30일' not in f5 and '하루 약 1번' in f5 and s5['days'] == 16))
    q5['scan']['coverage'].update(window_covered=True, earliest_log='2026-10-01T00:00:00+00:00')
    cases.append(('R156', '기록이 기간을 다 덮으면 그대로 30일', draw(q5)[1]['days'] == 30))
    q9 = copy.deepcopy(R)
    q9['scan']['start_median'] = 23456
    h9, s9 = draw(q9)
    idle9 = [x['source'].replace('plugin:', '', 1) for x in q9['rx'] if x['kind'] == 'idle']
    q9['scan']['start_median'] = None
    s9n = draw(q9)[1]
    cases.append(('R165', '앱 홈의 숫자(열 때 읽는 양과 판정·막힌 횟수)와 안 부른 것 이름을 요약에 넘기고 진단서 첫 화면과 같음, 기록에 없으면 비움(0이 아님)',
                  s9['start'] == 23456 and s9['start_word'] == '보통' and '2.3만' in first(h9) and isinstance(s9['blocks'], int) and (not s9['blocks'] or format(s9['blocks'], ',') in first(h9))
                  and len(idle9) > 0 and set(s9['idle_names']) <= set(idle9) and len(s9['idle_names']) >= len(idle9) - 1 and s9n['start'] is None and s9n['start_word'] is None))
    app = dict(change='mega 끔 · 개선 항목 3건 → 1건', change_from='2026-12-24T23:05', better=True, red=2, yellow=1, unread=1)
    ha, sa = draw(dict(copy.deepcopy(R3), app=app))
    fa = re.sub(r'<[^>]+>', ' ', first(ha))
    cases.append(('R157', '앱 검사 결과를 받으면 진단서도 같은 결론: 전후 한 줄이 맨 위, 조치 필요 2건·읽지 못한 설정 파일이 할 일에, 초록 배지 없음',
                  'mega 끔' in fa and '3건 → 1건' in fa and '조치 필요 2건' in fa and '읽지 못한 설정 파일 1개' in fa and 'class="badge ok"' not in ha and sa['todo'] == []))
    hs = report.render(dict(copy.deepcopy(R3), app=app), out, share=True)
    cases.append(('R163', '끌 것이 없으면 "잰 값 없음" 상자를 두지 않고, 조치 필요가 있으면 첫 문장이 그것부터', 'class="kpi' not in empty_h.split('<body>')[1] and 'class="kpi' in b1.split('<body>')[1] and re.search(r'<div class="one">(.*?)</div>', ha).group(1).startswith('<b>Claude가 그대로 따라 하면 실패하는 곳이 2건')))
    cases.append(('R158', '공유용에도 전후 한 줄(보고에 쓸 수 있게)', 'mega 끔' in hs and '3건 → 1건' in hs))
    q9 = used('git', 100, 9); q9['scan']['coverage']['listings'] = 0
    q9p = copy.deepcopy(R3); q9p['scan']['coverage']['listings'] = 0
    h9p, s9p = draw(q9p)
    h9_, s9_ = draw(q9)
    cases.append(('R159', '시작 목록 기록이 없으면 안 부른 것을 "0개 없음"이 아니라 "확인 못 함"으로, 앱에도 알림', '확인 못 함' in first(h9_) and s9_['unknown'] is True and empty_s['unknown'] is False and '확인하지 못했습니다' in s9_['one']))
    sec = lambda h_, a_: h_.split('<h2 id="%s">' % a_)[1].split('<h2')[0]
    cases.append(('R160', '빈 절은 빈 상자·머리만 있는 표가 아니라 "없습니다" 한 줄', '없습니다' in sec(empty_h, 's2') and '없습니다' in sec(empty_h, 's3') and '<th>실린 세션</th>' not in sec(empty_h, 's3')))
    cases.append(('R161', '짧은 줄은 세지 않는다고 그 자리에 적음, 안 부른 것은 플러그인·연결 단위라고 적음', '10자' in h.split('id="docs"')[1].split('<h2')[0] and '플러그인·연결 단위' in first(h)))
    # ---- 실사용 후기 2회차(0.8.2)
    cases.append(('R164', '켠 플러그인이 없는 것을 알면 "확인하지 못했습니다"가 아니라 "켜 둔 플러그인이 없어"로 시작', s9p['one'].startswith('켜 둔 플러그인이 없어') and '확인하지 못했습니다' not in s9p['one']))
    cases.append(('R165', '값이 없는 칸은 빈 칸으로 두지 않고 한 줄로 접음', '<b class="tv">–</b>' not in h9_ and '확인 못 함(기록에 없음)' in first(h9_)))
    i_ = lambda h_, x_: h_.split('<body>')[1].find(x_)
    nq = copy.deepcopy(R); nq['notices'] = ['주의 표식 문장']
    hn = report.render(nq, out)
    cases.append(('R166', '진단서는 결론·할 일부터: 주의·숫자 표시 설명·혼자 보는 판 안내는 "할 일" 뒤(전제: 셋 다 있음)', all(i_(hn, x_) > i_(hn, '<div class="sh">할 일</div>') > 0 for x_ in ('주의 표식 문장', 'class="legend2"', 'class="share"'))))
    cases.append(('R167', '공유용은 가린 것을 알리는 띠가 여전히 맨 위', 0 < i_(hs, 'class="shareband"') < i_(hs, 'id="sum"')))
    one_doc = copy.deepcopy(R3); one_doc['content'] = dict(docs=[dict(copy.deepcopy(acct[0]), path=acct[0]['path'])], dups=[])
    ho = draw(one_doc)[0]
    cases.append(('R168', '문서 있는 곳이 1~2곳이면 분포 그림·네 칸 읽는 법을 빼고 표는 둠, 3곳 이상이면 그림', '많고 짧다' not in ho and '<div class="quad"' not in ho and '<th class="n">문서당</th>' in ho and '많고 짧다' in h and ho.count('<div') == ho.count('</div>') and h.count('<div') == h.count('</div>')))
    app2 = dict(red=0, yellow=2, idle=1, unread=0)
    hy = draw(dict(copy.deepcopy(R3), app=app2))[0]
    cases.append(('R169', '앱 홈의 "확인 권장"이 진단서 할 일에도 같은 수로, 안 쓰는 플러그인뿐이면 되풀이하지 않음', '확인 권장 2건' in first(hy) and '플러그인 1개 포함' in first(hy) and '지금 할 일이 없습니다' not in first(hy) and '확인 권장' not in first(draw(dict(copy.deepcopy(R3), app=dict(app2, yellow=1)))[0])))
    blk = lambda name, n_: dict(kind='block', title='막는 글 ' + name, count=n_, found_in=[], off_in=['mega'] if name == 'mega' else [], by_tool=[], by_project=[], registered=[], recent=[], note='', limits='')
    qo = used('mega', 17000, 0, on=False); qo['rx'] += [blk('mega', 60), blk('남의것', 4)]
    qo['measure'] = dict(base=10000, rows=[dict(source='plugin:mega', saved=4100, runs=[5900, 5900])], at='2026-12-24T10:00:00')
    ho_, so_ = draw(qo)
    tile = re.search(r'<div class="tl">훅이 도구를 막음</div>.*?</div><div class="dim">.*?</div>', ho_, re.S).group(0)
    cases.append(('R170', '꺼 둔 플러그인의 막힘(60번)은 지금 상태에서 빼고 뺀 수를 적음, 남은 것(4번)으로 판정', '>4</b>' in tile and '60번은 뺌' in tile and '64번' in tile and 'mega' in tile))
    e_ = next((x for x in so_['eff'] if x['k'] == '끈 효과'), {})
    cases.append(('R171', '끈 뒤에도 실측 효과(−41%)와 끄기 전 막힘이 결론과 앱 홈 줄에 남음, 끈 것이 없으면 그 줄도 없음', '−41%' in e_.get('v', '') and '60번' in e_.get('v', '') and e_.get('src') == '실측' and '끈 효과' in first(ho_) and not any(x['k'] == '끈 효과' for x in empty_s['eff'])))
    hu = draw(dict(copy.deepcopy(R3), app=dict(red=0, yellow=0, idle=0, unread=1)))[0]
    cases.append(('R172', '빨간 배지는 조치 필요일 때만, 정리 권장·읽지 못한 파일은 황토색', 'badge mid">! 읽지 못한' in hu and 'badge mid">! 정리 권장' in b1 and 'badge warn">! 조치 필요' in ha))
    # ---- 실사용 후기 3회차(0.8.3)
    top_ = lambda h_: first(h_).split('<details class="more" id="more">')[0]
    cases.append(('R174', '첫 화면은 결론·근거 숫자 셋까지·할 일만(0은 뺌), 그림·효과·근거는 접은 칸 안', all('<details class="more" id="more">' in first(x_) and top_(x_).count('class="t4"') <= 3 and '<figure' not in top_(x_) and 'class="eff"' not in top_(x_) and '<b class="tv">0</b>' not in top_(x_)
                  and '할 일</div>' in top_(x_) and '근거: 이 PC의 최근' in top_(x_) for x_ in (empty_h, b1, ho_, h)) and '<figure' in first(b1)))
    noh = first(b1) + b1.split('id="concl"')[1].split('id="trust"')[0]
    cases.append(('R175', '0뿐인 문장("훅이 0번"·"훅 0개"·"하루 약 0.0번"), 그림 없는 색 설명, 없는 "개선안 2" 번호가 없음(전제: 훅 없는 플러그인)', not re.search(r'훅이 <b>0번|훅 0개|돈 훅 0개|하루 약 0\.0[번분]|막힘 0번|따로 실행 0번|그 밖 0개', noh) and ('개선안 2' not in noh or 'id="opt2"' in b1) and '초록 안 부른 다른 것' not in first(draw(dict(copy.deepcopy(R3), scan=dict(copy.deepcopy(R3['scan']), listing_series=[], start_size=dict(per_source={}, skill_chars_median=0))))[0])))
    qh = used('big', 6300, 0); qh['structure']['plugins'][-1]['paths'] = ['/없는/big']
    qh['scan']['hook_runs'] = [dict(event='PreToolUse', command='node /없는/big/x.js', cwd='', runs=3, ms=900, days={'2026-12-20': 900})]
    qh['hooks'] = (qh.get('hooks') or []) + [dict(event='PreToolUse', command='node /없는/big/x.js', plugin='big', matcher='', path='/없는/big/hooks.json')]
    hh = first(draw(qh)[0])
    cases.append(('R180', '하루 0.0분으로 보일 만큼 짧은 훅 시간은 "기다림" 줄을 만들지 않음', '하루 약 0.0분' not in hh and '하루 약 0.0분' not in json.dumps(report.render.summary, ensure_ascii=False)))
    cases.append(('R176', '몫(%) 옆에 전체 읽는 양과 판정을 함께(진단서와 앱 홈 요약 모두)', all(re.search(r'모두 합쳐 약 [\d.]+만 토큰으로 (가벼운|보통|무거운)', draw(x_)[1]['one']) for x_ in (used('big', 6300, 0), R3)) and '모두 합쳐 약' in top_(b1)))
    cases.append(('R177', '끈 뒤의 막힘은 사라졌다가 아니라 앞으로의 예상으로 적고, "끄기 전 N일 동안 막힘"으로 끝나지 않음', '껐습니다' in e_.get('v', '') and '예상' in e_.get('v', '') and '−41%(실측)' in e_.get('v', '') and '끄기 전' not in e_.get('v', '')))
    b_s = draw(used('big', 6300, 0))[1]['big']
    cases.append(('R178', '앱에 넘기는 요약에 진단서가 다룬 플러그인(이름·부른 횟수·막힘·훅)이 있음, 없으면 빈 값', b_s and b_s['name'] == 'big' and b_s['uses'] == 0 and set(b_s) == {'name', 'uses', 'blocks', 'hooks', 'days'} and empty_s['big'] is None))
    on_ = used('big', 6300, 0); on_['structure']['plugins'][-1].update(on=False, only=['/w/shop'], ids=['big@m'])
    oh_, os_ = draw(on_)
    cases.append(('R181', '계정에서 끄고 한 프로젝트에만 켜진 플러그인: "끄기"를 권하지 않고 요약에 이름·설정 이름·그 프로젝트를 넘기며, 할 일에는 프로젝트 이름을 밝힘(선택)', os_['big'] is None and os_['only'] == [dict(name='big', id='big@m', uses=0, projects=['/w/shop'])] and not any(t_.startswith('big 끄기') for t_ in os_['todo']) and any('shop' in t_ and '선택' in t_ for t_ in os_['todo']) and 'shop에서만 켜짐' in oh_ and draw(used('big', 6300, 0))[1]['only'] == []))
    dq = copy.deepcopy(R3); it_ = lambda p_: dict(path=p_, line=2, text='따로 여는 규칙 한 줄')
    dq['content'] = dict(docs=[], dups=[dict(kind='same', score=1.0, copies=False, one_file=False, apart=True, items=[it_('/w/a/CLAUDE.md'), it_('/w/b/CLAUDE.md')])])
    dh, ds = draw(dq)
    dq['content']['dups'][0]['apart'] = False
    cases.append(('R179', '따로 여는 프로젝트끼리 같은 줄은 "한 곳으로 모으기" 할 일이 아니라 그대로 둬도 된다고 적음(같은 곳에서 읽히면 할 일)', not any('한 곳으로' in t_ for t_ in ds['todo']) and '그대로 둬도 됩니다' in dh and any('한 곳으로' in t_ for t_ in draw(dq)[1]['todo'])))
    cases.append(('R173', '언제 다시 검사하면 되는지 적음', '다시 검사할 때:' in first(empty_h)))
    figs = lambda h_: re.findall(r'<figcaption>([①②③④⑤])', h_)
    cases.append(('R162', '그림 번호는 보이는 것만 차례로(가운데 것이 없어도 건너뛰지 않음)', all(figs(x) == list('①②③④⑤')[:len(figs(x))] for x in (b1, h5, h, h74)) and len(figs(b1)) >= 1))
    cases.append(('R45', '알려진 한계(보지 못하는 것)에 이번에 남긴 한계들이 보임', all(x in h for x in ('상대 경로', '옛 꼴 기록', '분류는 확인하지 않습니다'))))
    fails = 0
    for cid, desc, ok in cases:
        print(('통과' if ok else '실패'), cid, desc)
        fails += not ok
    print('%d/%d 통과' % (len(cases) - fails, len(cases)))
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
