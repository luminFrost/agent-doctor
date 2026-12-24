#!/usr/bin/env python3
"""진단서(report.py) 시험: 답을 아는 가짜 PC 결과(구조 시험이 만든 것)로 진단서를 그려 숫자가 결과와 같은지, 기준(docs/plan/criteria.html)대로인지 본다.
B1 부른 기록과 저절로 돈 기록을 나눔 · B2 결론 순서는 매번 실리는 글자로만(가중치 없음) · B7 사분면은 매번 실리는 문서·기억만 · Q1 만든 기록 없는 skill 표시 ·
Q2 토큰은 실측 때만 · V6 진단서 숫자 = 결과 값 · 빈 PC·글 이스케이프.
  python3 tests/run_report.py   → 하나라도 틀리면 종료 코드 1"""
import copy, html, json, os, re, subprocess, sys, tempfile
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
    cases.append(('R21', '읽는 사람: 낱말 풀이(토큰·세션·플러그인·skill·훅·MCP), 효과가 무엇으로 이어지나, "매번 실리는 문서" 합은 여러 곳의 합이라는 설명',
                  all(x in h for x in ('낱말 풀이', '토큰', '훅', 'MCP')) and '대화 공간' in h and '여러 폴더' in h))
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
    cases.append(('R24', '구성(사람 결정): 맨 위 "한눈에"(결론·할 일·효과·믿을 근거) → 부록(개선안 자세히·믿을 근거·내 문서·구조…)',
                  all(x >= 0 for x in pos) and pos == sorted(pos) and '할 일' in h[pos[0]:pos[1]] and '믿을 근거' in h[pos[0]:pos[1]] and 'recount' in h[pos[3]:pos[4]] and h.count('class="one"') == 1))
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
    cases.append(('R34', '"할 일" 줄마다 잃는 것과 되돌리기', summ.count('잃는 것') >= 1 and summ.count('되돌리기') >= 1 and all(('잃는 것' in li and '되돌리기' in li) for li in re.findall(r'<li><a href="#opt\d">.*?</li>', summ))))
    gl = re.search(r'<details class="gl"[^>]*>.*?</details>', h, re.S).group(0)
    cases.append(('R35', '낱말 풀이에 앱 기록·중앙값·실측·사분면, 결론에 1위 플러그인의 설명', all(x in gl for x in ('앱 기록', '중앙값', '실측', '사분면')) and '시험용 플러그인 설명' in h))
    pr = re.search(r'<pre id="ho">(.*?)</pre>', h, re.S).group(1)
    cases.append(('R36', '붙여 넣을 글은 실제 절 이름("한눈에")과 실제 개선안 개수', '한눈에' in pr and '"결론"' not in pr and ('개선안 1·2' not in pr if len(re.findall(r'id="opt\d"', h)) < 2 else True)))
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
    cases.append(('R56', '진단서를 만들면 앱 홈에 보일 결론 한 줄·할 일 목록을 글자만으로 냄(태그 없음, 결론은 진단서의 한눈에 첫 줄과 같은 뜻)',
                  bool(sm.get('one')) and '<' not in sm.get('one', '<') and isinstance(sm.get('todo'), list) and len(sm['todo']) >= 2 and all('<' not in t for t in sm['todo']) and any('바꾸는 법' in t for t in sm['todo'])))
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
    o61 = h6 if 'h6' in dir() else report.render(R6, out)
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
    cases.append(('R66', '순서: "한눈에"가 맨 위(쓰는 이유 상자·낱말 풀이보다 앞)', 0 <= h.find('id="sum"') < h.find('이 진단서를 쓰는 이유') and h.find('id="sum"') < h.find('낱말 풀이')))
    f67 = first(h51b)
    cases.append(('R67', '실측이 있으면 맨 위 큰 칸은 실측 "첫 답 전 토큰 −N%"(● 실측), 효과 네 줄(사용량·기다림·끊김·잃는 것), 목록 막대는 "효과가 아니라 몫"(옛 "효과" 막대 제목 없음)',
                  '<div class="kv">−30%</div>' in f67 and '● 실측' in f67 and all(('<b>%s</b>' % x) in f67 for x in ('사용량', '기다림', '끊김', '잃는 것'))
                  and '효과가 아니라 몫' in f67 and '— 세션마다 Claude가 읽는 skill·명령 목록 글자 수(중앙값), 주황' not in h51b))
    f68 = first(h)
    cases.append(('R68', '실측이 없으면 큰 칸은 "잰 값 없음"과 실측으로 확인하는 곳(숫자를 지어내지 않음), 상한 말은 상한에 걸렸을 때만', 'class="kpi none"' in f68 and (('상한 때문에' in f68) == bool(((R['scan'].get('start_size') or {}).get('cap') or {}).get('hit'))) and '잰 값 없음' in f68 and '끈 효과 실측' in f68))
    st69 = R['scan']
    w69 = D_.judge('start_tokens', st69.get('start_median'))
    cases.append(('R69', '"지금 상태" 칸마다 판정 낱말(엔진 기준표대로), 부록에 판정 기준표 다섯 줄을 그대로 공개',
                  'class="tiles4"' in f68 and (w69 is None or ('>%s<' % w69) in f68) and all(j['rule'] in h for j in D_.judge_table()) and '판정 기준' in h))
    cases.append(('R70', '건네기 전 경고 상자: 혼자 보는 판이고 무엇이 함께 가는지(친 글·막힌 명령·사용자 이름이 든 경로·세션 번호·기억) 구체적으로',
                  'class="share"' in h and '혼자 보는 판' in h and all(x in h for x in ('친 글', '경로', '세션 번호'))))
    toc = re.search(r'<nav class="toc">(.*?)</nav>', h, re.S)
    ids71 = re.findall(r'href="#([\w-]+)"', toc.group(1)) if toc else []
    cases.append(('R71', '부록 머리에 목차(개선안·믿을 근거·내 문서·1~4절·낱말 풀이), 목차 앵커가 모두 문서에 있음, 낱말 풀이는 맨 끝(4절 뒤)',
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
                  and '<figure class="ch c1">' not in h))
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
    lis = re.findall(r'<li>.*?</li>', sm77[sm77.find('<div class="sh">할 일</div>'):], re.S)
    cases.append(('R77', '할 일 문구(라이터 안): 1번은 "(권장)"과 끄는 길(/plugin → 이름 → 끄기), 2번은 "(선택)"과 맨 위 수에서 1번을 뺀 까닭, 내 문서는 "(개인용, 선택)"',
                  len(lis) >= 3 and '(권장)' in lis[0] and '/plugin → pl → 끄기' in lis[0] and '(선택)' in lis[1] and '개선안 1의' not in lis[1] and any('(개인용, 선택)' in x for x in lis)
                  and '(맨 위 2개에서 개선안 1의 pl을 뺀 수)' in (lambda d: d[d.find('할 일</div>'):d.find('class="apx"')])(h77)))
    nums78 = re.search(r'아래 숫자 (\d+)개\(([^)]*(?:\([^)]*\)[^)]*)*)\)는 직접 세어 볼 수 있습니다', sm77)
    cases.append(('R78', '믿을 근거: "직접 세어 볼 수 있는 숫자"가 무엇인지 이름과 값을 적음(세어 볼 수 있는 수와 같은 개수)',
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
    cases.append(('R80', '실측 줄이 다른 플러그인을 잰 것이면 이 플러그인의 효과로 쓰지 않음(큰 칸 "잰 값 없음", 그림 ① 없음, 할 일에 실측 % 없음)',
                  'class="kpi none"' in f80 and '<div class="kv">−30%</div>' not in f80 and '<figure class="ch c1">' not in h80 and '−30%</b>(실측)' not in f80))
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
                  and '개선안 1를' not in h74 and '할 일를' not in h74 and '&quot;한눈에&quot;의 개선안 1을 나와' in report.render(dict(copy.deepcopy(R), rx=[x for x in R['rx'] if x['kind'] != 'idle']), out)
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
    cases.append(('R45', '알려진 한계(보지 못하는 것)에 이번에 남긴 한계들이 보임', all(x in h for x in ('상대 경로', '옛 꼴 기록', '분류는 확인하지 않습니다'))))
    fails = 0
    for cid, desc, ok in cases:
        print(('통과' if ok else '실패'), cid, desc)
        fails += not ok
    print('%d/%d 통과' % (len(cases) - fails, len(cases)))
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
