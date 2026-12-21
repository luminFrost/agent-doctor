#!/usr/bin/env python3
"""진단 정답 시험: 답을 아는 가짜 대화 기록·플러그인·설정을 만들어 diagnose가 정확히 세고, 사람을 잘못 이끌지 않는지 본다.
실제로 틀렸던 길과 독립 검증자 4명이 재현한 길을 함정으로 넣는다(API 요청 사본·이어 연 세션·자동 실행 세션·붙여 넣은 명령·
흔한 hook 제목·꺼진 플러그인 사본·이름 바꾸기 규칙·hook만 있는 플러그인·기간 밖 사용·흔들리는 실측 등).
  python3 tests/run_diagnose.py   → 하나라도 틀리면 종료 코드 1"""
import itertools, json, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import diagnose as D

UNTIL = '2026-12-21T12:00:00Z'
IN = '2026-12-20T10:00:00.000Z'     # 기간 안
OLD = '2026-10-01T10:00:00.000Z'    # 기간 밖(30일 전보다 앞)
GATE = 'PreToolUse:Write hook error: [Gate Keeper] Before creating x, present these facts'
_uid = itertools.count(1)


def w(p, s):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w', encoding='utf8').write(s)


def jl(p, rows):
    w(p, '\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n')


def L(d, uid=None, entry='cli'):  # 줄마다 고유 uuid·entrypoint(실제 기록처럼)
    return dict(d, uuid=uid or 'u%d' % next(_uid), entrypoint=entry)


def asst(ts, tools=(), usage=None, text=None, side=False, **k):
    c = [{'type': 'tool_use', 'id': i, 'name': n, 'input': inp} for i, n, inp in tools]
    if text:
        c.append({'type': 'text', 'text': text})
    m = {'role': 'assistant', 'content': c}
    if usage is not None:
        m['usage'] = usage
    return L({'type': 'assistant', 'timestamp': ts, 'isSidechain': side, 'message': m}, **k)


def res(ts, *items, **k):  # items: (tool_use_id, 결과 글, is_error)
    return L({'type': 'user', 'timestamp': ts, 'message': {'role': 'user', 'content': [
        {'type': 'tool_result', 'tool_use_id': i, 'content': t, 'is_error': er} for i, t, er in items]}}, **k)


def user(ts, text, **k):
    return L({'type': 'user', 'timestamp': ts, 'message': {'role': 'user', 'content': text}}, **k)


def att(ts, a, **k):
    return L({'type': 'attachment', 'timestamp': ts, 'attachment': a}, **k)


U = lambda n: {'input_tokens': 3, 'cache_creation_input_tokens': n - 3, 'cache_read_input_tokens': 0}
LISTS = lambda ts: [
    att(ts, {'type': 'skill_listing', 'content': '- gp:helper: 돕는 skill\n- used:thing: 쓴 skill\n- plain:x: 아무것도 없는 플러그인\n- inv:r: 불린 기록만 있는 skill\n- watchx:watchx: 접두 없이 치는 명령\n- quiet:q: 시작 글만 넣는 플러그인\n- oldp:o: 오래전에 쓴 플러그인\n- offp:z: 꺼 둔 플러그인\n- mine: 내 skill'}),
    att(ts, {'type': 'agent_listing_delta', 'addedTypes': ['ag:planner', 'Explore']}),
    att(ts, {'type': 'deferred_tools_delta', 'addedNames': ['mcp__srv__do', 'mcp__usedsrv__go', 'mcp__plugin_my_plug_srv__run', 'mcp__ccd_app__x', 'mcp__my-srv__go', 'mcp__projsrv__p', 'Monitor']}),
    att(ts, {'type': 'mcp_instructions_delta', 'addedNames': ['claude.ai Canva', 'claude.ai Notion (beta)', 'docs'], 'addedBlocks': ['a', 'b', 'c']}),
]


def build(root):
    P = os.path.join(root, 'projects')
    H = os.path.join(root, 'home')
    # s1 (alpha): 동시 막힘 2 + 명령 출력 속 hook 글(막힘 아님) + 내 글·사람 글 속 hook 글 + 여러 사용
    s1 = [user(IN, '시작')] + LISTS(IN) + [
        asst(IN, [('t1', 'Write', {'file_path': '/a/x.py'}), ('t2', 'Edit', {'file_path': '/a/y.md'})], usage=U(1000), uid='s1-a1'),
        res(IN, ('t1', GATE, True), ('t2', GATE.replace('Write', 'Edit'), True), uid='s1-r1'),
        asst(IN, [('t3', 'Bash', {'command': 'python3 tests/x.py'})], text='[Gate Keeper]가 막았다. PreToolUse:Write hook error 라고 내가 적음'),
        res(IN, ('t3', 'Exit code 1\nFAIL: PreToolUse:Write hook error: [Gate Keeper] 를 출력함', True)),
        user(IN, '사람이 붙여 넣음: PreToolUse:Bash hook error: [Gate Keeper] 이건 사람 글'),
        user(IN, 'Below is a conversation log: <command-name>/plain:x</command-name> 를 인용'),
        asst(IN, [('t4', 'Skill', {'skill': 'used:thing'}), ('t5', 'mcp__usedsrv__go', {}), ('t6', 'Agent', {'subagent_type': 'ag:planner'}),
                  ('t7', 'mcp__my-srv__go', {}), ('t8', 'mcp__plugin_my_plug_srv__run', {}), ('t9', 'mcp__claude_ai_Notion_beta__search', {}),
                  ('t10', 'ReadMcpResourceTool', {'server': 'docs', 'uri': 'x'})]),
        res(IN, ('t5', 'mcp__srv__do 와 gp:helper 와 plain:x 를 언급만 함', False)),
        att(IN, {'type': 'invoked_skills', 'skills': [{'name': 'inv:r', 'path': 'plugin:inv:r', 'content': '…'}]}),
        att(IN, {'type': 'hook_additional_context', 'content': ['시작 글'], 'hookKinds': ['PluginHookText quiet@mkt']}),
        # 막힘 여러 꼴
        asst(IN, [('h1', 'Bash', {'command': 'tmux'}), ('h2', 'Bash', {'command': 'x'}), ('h3', 'Bash', {'command': 'git push'}),
                  ('h4', 'Bash', {'command': 'rm -rf a'}), ('h5', 'Bash', {'command': 'y'}), ('h6', 'Edit', {'file_path': '/a/z'}),
                  ('h7', 'Bash', {'command': 'z'}), ('h8', 'Bash', {'command': 'w'})]),
        res(IN, ('h1', 'PreToolUse:Bash hook error: [Hook] tmux 안에서 실행하세요', True),
            ('h2', 'PreToolUse:Bash hook error: Blocked by hook', True),
            ('h3', 'PreToolUse:Bash hook error: [%s/guard.sh]: main으로 push 금지' % H, True),
            ('h4', 'PreToolUse:Bash hook error: rm 금지. 대신 [trash] 명령을 쓰세요', True),
            ('h5', 'Hook PreToolUse:Bash denied this tool', True),
            ('h6', 'PostToolUse:Edit hook error: [Lint Note] 고친 뒤 알림', True),
            ('h7', 'PreToolUse:Bash hook error: [Twin Rule] 둘 다 가진 글', True),
            ('h8', 'PreToolUse:Bash hook error: [Gate Keeper] 다시', True)),
        att(IN, {'type': 'hook_blocking_error', 'hookName': 'Stop', 'hookEvent': 'Stop', 'blockingError': {'blockingError': '한국어로 다시 쓰세요. 이유', 'command': '한국어 답인지 확인'}}),
        # 같은 막힘을 다른 줄(다른 uuid)에 다시 적은 것: 호출 id가 같으면 한 번만
        res(IN, ('t1', GATE, True)),
        # 시각 없는 대화 줄(옛 꼴): 기간을 알 수 없어 세지 않음
        dict(res(IN, ('nt1', GATE, True)), timestamp=None),
        # API 요청 사본: 시각 없음
        {'type': 'api-request-blob', 'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 'zz', 'content': GATE, 'is_error': True}]}},
    ]
    jl(f'{P}/-u-alpha/s1.jsonl', s1)
    # s1b: 이어 연 세션 — s1 앞부분을 같은 uuid로 복사 + 새 줄
    jl(f'{P}/-u-alpha/s1b.jsonl', [s1[1], s1[5], s1[6]] + [user(IN, '<command-name>/watchx</command-name>'), asst(IN, usage=U(50000))])
    # s2: 사람이 친 명령, 하위 에이전트 첫 응답·합성 응답(0)은 시작 아님 → 시작 3000
    jl(f'{P}/-u-alpha/s2.jsonl', [user(IN, '<command-message>typed:go</command-message>\n<command-name>/typed:go</command-name>')] + LISTS(IN)[:1] + [
        asst(IN, usage=U(99999), side=True), asst(IN, usage={'input_tokens': 0}), asst(IN, usage=U(3000))])
    # s3: 기간 밖 — oldp 사용(마지막 사용일만 남음), 막힘 안 셈
    jl(f'{P}/-u-beta/s3.jsonl', [user(OLD, '옛날'), asst(OLD, [('o1', 'Skill', {'skill': 'oldp:o'}), ('o2', 'Write', {})], usage=U(5000)), res(OLD, ('o2', GATE, True))])
    # s4: 기간 시작 전에 열어 기간 안까지 이어진 세션 — 세션으로는 세되 시작 토큰은 아님
    jl(f'{P}/-u-beta/s4.jsonl', [user(OLD, '오래 연 세션'), asst(OLD, usage=U(7000)), user(IN, '이어서'), asst(IN, usage=U(180000))])
    # s5: 새 세션, 시작 2000 + 하위 에이전트 기록(사용은 셈)
    jl(f'{P}/-u-beta/s5.jsonl', [user(IN, '베타'), dict(asst(IN, usage=U(4444)), timestamp=None), asst(IN, usage=U(2000))])
    jl(f'{P}/-u-beta/s5/subagents/a1.jsonl', [asst(IN, [('c1', 'mcp__srvsub__q', {})], usage=U(7777))])
    # 옛 꼴 하위 에이전트 기록(프로젝트 폴더 바로 아래 agent-*.jsonl): 세션 아님
    jl(f'{P}/-u-beta/agent-old.jsonl', [asst(IN, usage=U(8888))])
    # 자동 실행 세션 ① 플러그인(sumr)이 세션이 끝날 때마다 띄운 요약용 claude -p — 3번, 첫 글이 같음
    for i in range(3):
        jl(f'{P}/-u-beta/auto{i}.jsonl', [user(IN, 'Summarize this conversation log <command-name>/plain:x</command-name>', entry='sdk-cli')] +
           [dict(x, entrypoint='sdk-cli') for x in LISTS(IN)] + [asst(IN, usage=U(64000), entry='sdk-cli')])
    # 자동 실행 세션 ② 사람이 스크립트로 맡긴 무인 작업: 실제 일이라 사용·막힘은 센다
    jl(f'{P}/-u-beta/job.jsonl', [user(IN, '무인 실행: 대시보드 고쳐', entry='sdk-cli'), asst(IN, [('j1', 'mcp__srvauto__go', {}), ('j2', 'Write', {})], usage=U(30000), entry='sdk-cli'),
                                 res(IN, ('j2', GATE, True), entry='sdk-cli')])
    # 플러그인 설치·설정
    C = os.path.join(root, 'cache')
    paths = {}
    for name, files in {
        'gp': {'scripts/hooks/gate.js': "const T='[Gate Keeper]';", 'hooks/hooks.json': '{}', 'x.js': '// [Hook] 머리말, Blocked by hook'},
        'plain': {'skills/x/SKILL.md': '없음'},
        'used': {}, 'ag': {}, 'inv': {}, 'watchx': {}, 'oldp': {}, 'my_plug': {},
        'quiet': {'scripts/start.sh': 'echo 시작'},
        'sumr': {'hooks/hooks.json': '{}', 'lib/sum.js': "const P='Summarize this conversation log';"},
        'twin1': {'a.js': 'Twin Rule'}, 'twin2': {'b.js': 'Twin Rule'},
        'aaa': {'tests/gate.test.js': "'Gate Keeper'", 'tools/a.js': '// Hook'},
        'offp': {'g.js': "'main으로 push 금지' 'Lint Note' 'Gate Keeper'"},
        'tool@a': {}, 'tool@b': {},
    }.items():
        pid = name if '@' in name else name + '@mkt'
        base = os.path.join(C, pid.split('@')[1], pid.split('@')[0], '1.0')
        w(os.path.join(base, '.keep'), '')
        for rel, txt in files.items():
            w(os.path.join(base, rel), txt)
        paths[pid] = base
    pj = os.path.join(root, 'installed_plugins.json')
    w(pj, json.dumps({'version': 2, 'plugins': {pid: [{'scope': 'user', 'installPath': p}] for pid, p in paths.items()}}))
    w(os.path.join(H, 'guard.sh'), "echo 'main으로 push 금지'")
    st = os.path.join(root, 'settings.json')
    en = {pid: True for pid in paths}
    en['offp@mkt'] = False
    w(st, json.dumps({'enabledPlugins': en, 'hooks': {'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'bash %s/guard.sh' % H}]}]}}))
    cj = os.path.join(root, 'claude.json')
    w(cj, json.dumps({'mcpServers': {'srv': {}, 'usedsrv': {}, 'docs': {}}, 'projects': {'/a': {'mcpServers': {'my-srv': {}, 'projsrv': {}}}}}))
    return P, pj, st, cj


def fake_runner(calls, table):
    def runner(settings):
        calls.append(settings)
        v = 10000
        for key, val in table.items():
            if key in json.dumps(settings, ensure_ascii=False):
                v = val
        return '\n'.join([json.dumps({'type': 'system', 'subtype': 'init'}),
                          json.dumps({'type': 'assistant', 'message': {'usage': {'input_tokens': 0}}}),
                          json.dumps({'type': 'assistant', 'message': {'usage': U(v)}}),
                          json.dumps({'type': 'assistant', 'message': {'usage': U(v + 500)}})])
    return runner


def main():
    root = tempfile.mkdtemp(prefix='ad-diag-')
    P, pj, st, cj = build(root)
    calls = []
    runner = fake_runner(calls, {'"plain@mkt": false': 7000, 'claude.ai Canva': 9000, '"srv"': 9900})
    R = D.run(P, pj, [st], cj, days=30, until=UNTIL, do_measure=True, runner=runner)
    S = R['scan']
    B = S['blocks']
    rx = R['rx']
    rxs = {(r['kind'], r.get('source') or r.get('title')): r for r in rx}
    by_title = {}
    for b in B:
        by_title[b[4]] = by_title.get(b[4], 0) + 1
    own = R['owners']
    kinds = {r.get('source'): r['kind'] for r in rx if r.get('source')}
    cases = [
        # 막힘
        ('B01', '한 줄의 동시 막힘을 모두 셈(Gate Keeper: 동시 2 + 따로 1 + 무인 작업 1)', by_title.get('Gate Keeper') == 4),
        ('B02', '명령 출력·Claude 글·사람 글 속 hook 글은 막힘 아님(명령 출력·실행 뒤 알림은 일반 실패)', S['errors_other'] == 2 and len(B) == 10),
        ('B03', 'API 요청 사본(시각 없음)·이어 연 세션의 복사본은 다시 세지 않음', by_title.get('Gate Keeper') == 4),
        ('B04', '주인: 켜 둔 플러그인 한 곳에만 있을 때(꺼진 플러그인 사본·tests 폴더 무시)', own.get('Gate Keeper') == 'plugin:gp'),
        ('B05', '흔한 제목([Hook]·Blocked by hook)은 주인 모름', own.get('Hook') is None and 'Hook' in own and own.get('Blocked by hook') is None),
        ('B06', '여러 플러그인에 같은 글이면 주인 모름', 'Twin Rule' in own and own['Twin Rule'] is None),
        ('B07', '"[명령]: 글" 꼴: 제목은 글, 주인은 그 명령을 둔 설정 파일', any(k.startswith('main으로 push 금지 | ') for k in own) and str([v for k, v in own.items() if k.startswith('main으로 push 금지')][0]).startswith('설정:')),
        ('B08', 'JSON으로 막은 hook도 막힘, 실행 뒤(PostToolUse) 알림은 막힘 아님', by_title.get('') == 1 and 'Lint Note' not in by_title),
        ('B09', '글 뒤쪽의 [괄호]는 제목이 아님', by_title.get('rm 금지') == 1 and 'trash' not in by_title),
        ('B10', '막힘 처방은 모두 "확인"(플러그인 끄기 아님)', all(r['act'] == '확인' for r in rx if r['kind'] in ('block', 'answer_block'))),
        ('B11', '답을 다시 쓰게 한 hook(Stop)을 따로 셈', rxs.get(('answer_block', '한국어 답인지 확인'), {}).get('count') == 1),
        ('B12', '기간 밖 막힘은 세지 않음', all(b[0] == IN for b in B)),
        # 사용
        ('U01', 'skill·agent·MCP(일반·하이픈·하위 에이전트) 호출은 사용', all(S['uses'].get(k) == 1 for k in ['plugin:used', 'plugin:ag', 'mcp:usedsrv', 'mcp:my-srv', 'mcp:srvsub'])),
        ('U02', '사람이 맨 앞에 친 /명령은 사용, 붙여 넣은 기록 속 명령은 아님', S['uses'].get('plugin:typed') == 1 and 'plugin:plain' not in S['uses']),
        ('U03', '밑줄 든 플러그인 이름의 MCP는 그 플러그인으로', S['uses'].get('plugin:my_plug') == 1 and 'plugin:my' not in S['uses']),
        ('U04', 'claude.ai 연결 이름 바꾸기가 Claude Code와 같음(목록·호출이 같은 키)', S['uses'].get('mcp:claude_ai_Notion_beta') == 1 and S['loaded'].get('mcp:claude_ai_Notion_beta') and ('unused', 'mcp:claude_ai_Notion_beta') not in rxs),
        ('U05', 'MCP 자료 읽기도 그 서버의 사용', S['uses'].get('mcp:docs') == 1 and 'mcp:docs' not in kinds),
        ('U06', 'skill이 불린 기록(invoked_skills)이 있으면 사용', 'plugin:inv' not in kinds),
        ('U07', '접두 없이 친 /명령은 목록에서 하나뿐인 주인으로', S['uses'].get('plugin:watchx') == 1),
        ('U08', '목록·글에 이름만 나온 것은 사용 아님', all(k not in S['uses'] for k in ['plugin:gp', 'mcp:srv', 'plugin:plain'])),
        ('U09', '기간 밖에서만 쓴 것: 사용 0, 마지막 사용일, 처방은 "확인"(끄기 아님)', 'plugin:oldp' not in S['uses'] and S['last_used'].get('plugin:oldp') == OLD and kinds.get('plugin:oldp') == 'stale'),
        # 세션
        ('S01', '자동 실행 세션: 첫 글로 묶어 따로 세고(세션·실림·시작 토큰에 안 섞음), 무인 작업의 실제 사용·막힘은 셈', S['auto_sessions'] == {'Summarize this conversation log <command-name>/plain:x</command-name>'[:60]: 3, '무인 실행: 대시보드 고쳐': 1} and S['uses'].get('mcp:srvauto') == 1 and 'plugin:plain' not in S['uses']),
        ('S05', '같은 첫 글로 3번 넘게 뜬 자동 세션은 그 글을 가진 플러그인을 주인으로', any(r['kind'] == 'auto' and r['owner'] == 'plugin:sumr' and r['count'] == 3 for r in rx)),
        ('S02', '세션 수: 사람이 연 주 세션만(하위 에이전트·옛 꼴 agent-*·자동 제외, 기간에 걸친 세션 포함)', S['sessions'] == 5),
        ('S03', '시작 토큰: 기간 안에서 시작한 새 세션의 첫 진짜 응답만(하위·합성·이어 연·기간 전 시작 제외)', D.scan(P, 30, UNTIL)['starts'] == [1000, 3000, 2000] and S['start_median'] == 2000),
        ('S04', '실림: 사람 세션 수(이어 연 세션의 복사된 목록은 안 셈)', S['loaded'].get('plugin:gp') == 2 and S['loaded'].get('plugin:used') == 2 and S['loaded'].get('mcp:srv') == 1),
        # 처방
        ('R01', 'hook이 있는 플러그인·시작 글을 넣는 플러그인은 "확인"(조용히 일함)', kinds.get('plugin:gp') == 'works_quietly' and kinds.get('plugin:quiet') == 'works_quietly'),
        ('R02', '아무 기능도 안 쓰는 켜진 플러그인·사용자 MCP·claude.ai 연결만 "끄기"', kinds.get('plugin:plain') == 'unused' and kinds.get('mcp:srv') == 'unused' and kinds.get('mcp:claude_ai_Canva') == 'unused'),
        ('R03', '끌 수 없는 것(앱 도구·꺼 둔 플러그인)은 처방 없음', 'mcp:ccd_app' in S['loaded'] and 'mcp:ccd_app' not in kinds and 'plugin:offp' in S['loaded'] and 'plugin:offp' not in kinds),
        ('R04', '처방 순서: 막힘 → 답 막힘 → 끄기(줄어드는 양 큰 순) → 확인', [r['kind'] for r in rx].index('answer_block') > max(i for i, r in enumerate(rx) if r['kind'] == 'block') and rx[[r['kind'] for r in rx].index('unused')].get('source') == 'plugin:plain'),
        # 실측
        ('M01', '끄는 설정: claude.ai 연결은 원래 이름, 플러그인은 설정의 전체 이름', {'deniedMcpServers': [{'serverName': 'claude.ai Canva'}]} in calls and {'enabledPlugins': {'plain@mkt': False}} in calls),
        ('M02', '실측: 기준 앞뒤 2번 + 출처마다 2번, 0인 응답은 건너뜀', calls[0] == {} and calls[-1] == {} and calls.count({'enabledPlugins': {'plain@mkt': False}}) == 2 and rxs[('unused', 'plugin:plain')]['saved'] == 3000 and rxs[('unused', 'plugin:plain')]['conf_saved'] == '실측'),
        ('M03', '흔들림(2%) 안의 차이는 "알 수 없음"', rxs[('unused', 'mcp:srv')]['saved'] is None and rxs[('unused', 'mcp:srv')]['conf_saved'] == '알 수 없음'),
        ('M04', '프로젝트에만 넣은 MCP는 빈 폴더에서 재지 않음', not any('projsrv' in json.dumps(c) for c in calls)),
    ]
    seq = iter([10000, 7000, 7000, 11000])
    M = D.measure(['plugin:plain'], {'plain': {'ids': ['plain@mkt']}}, {}, lambda st: json.dumps({'type': 'assistant', 'message': {'usage': U(next(seq))}}))
    seq2 = iter([10000, 7000, 9000, 10000])
    M2 = D.measure(['plugin:plain'], {'plain': {'ids': ['plain@mkt']}}, {}, lambda st: json.dumps({'type': 'assistant', 'message': {'usage': U(next(seq2))}}))
    seq3 = iter([10000, 10500, 10500, 10000])
    M3 = D.measure(['plugin:plain'], {'plain': {'ids': ['plain@mkt']}}, {}, lambda st: json.dumps({'type': 'assistant', 'message': {'usage': U(next(seq3))}}))
    cases += [
        ('M05', '기준이 흔들리면 줄어든 양을 내지 않음', M['stable'] is False and M['rows'][0]['saved'] is None),
        ('M06', '끈 두 번이 서로 다르면 내지 않음', M2['rows'][0]['saved'] is None),
        ('M07', '음수(오히려 늘어남)는 내지 않음', M3['rows'][0]['saved'] is None),
    ]
    old = os.environ.get('PATH')
    os.environ['PATH'] = '/nonexistent'
    try:
        cr = D.claude_runner({})
    finally:
        os.environ['PATH'] = old
    cases.append(('M08', 'claude가 없으면 실측이 멈추지 않고 빈 결과', cr == ''))
    two = D.installed_plugins(pj, [st])['tool']
    cases.append(('X01', '이름이 같은 플러그인 둘: 끌 때 둘 다', D.off_settings('plugin:tool', {'tool': two}, {}) == {'enabledPlugins': {'tool@a': False, 'tool@b': False}}))
    try:
        D.scan(P, 30, '어제')
        bad_until = False
    except ValueError as ex:
        bad_until = '기준 시각' in str(ex)
    cases.append(('X02', '잘못된 기준 시각은 알아들을 수 있는 오류', bad_until))
    ts = [D.parse_ts(x) for x in ['2026-12-20T10:00:00.1Z', '2026-12-20T10:00:00.123456789Z', '2026-12-20T19:00:00+09:00', '2026-12-20T10:00:00']]
    cases.append(('X03', '시각 여러 꼴을 파이썬 판과 무관하게 같은 순간으로', all(t is not None for t in ts) and ts[2] == ts[3]))
    outs = []
    for seed in ('1', '2'):
        code = 'import json,sys;sys.path.insert(0,%r);import diagnose as D;print(json.dumps(D.run(%r,%r,[%r],%r,30,%r),sort_keys=True,ensure_ascii=False))' % (ROOT, P, pj, st, cj, UNTIL)
        outs.append(subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True, env=dict(os.environ, PYTHONHASHSEED=seed)).stdout)
    cases.append(('X04', '해시 순서가 달라도 같은 결과', outs[0] and outs[0] == outs[1]))
    bad = 0
    for cid, desc, ok in cases:
        print(('통과' if ok else '실패'), cid, desc)
        bad += not ok
    if bad:
        print(json.dumps(dict(blocks=B, owners=own, uses=S['uses'], loaded=S['loaded'], sessions=S['sessions'], auto=S['auto_sessions'],
                              starts=D.scan(P, 30, UNTIL)['starts'], kinds=kinds, errors_other=S['errors_other'], calls=calls,
                              rx=[(r['kind'], r.get('source') or r.get('title'), r.get('saved')) for r in rx]), ensure_ascii=False, indent=1))
    print(f'{len(cases) - bad}/{len(cases)} 통과')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
