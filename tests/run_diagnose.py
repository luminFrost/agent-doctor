#!/usr/bin/env python3
"""진단 정답 시험: 답을 아는 가짜 대화 기록·플러그인 폴더를 만들어 diagnose가 정확히 세는지 본다.
실제로 틀렸던 길(한 줄에 막힘 두 개, 내 글 속 hook 이름, 목록에만 나온 도구, 사람이 친 /명령)을 함정으로 넣는다.
  python3 tests/run_diagnose.py   → 하나라도 틀리면 종료 코드 1"""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import diagnose as D

UNTIL = '2026-12-21T12:00:00Z'
IN = '2026-12-20T10:00:00.000Z'     # 기간 안
OLD = '2026-10-01T10:00:00.000Z'    # 기간 밖(30일 전보다 앞)
GATE = 'PreToolUse:Write hook error: [Gate Keeper] Before creating x, present these facts'


def w(p, s):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w', encoding='utf8').write(s)


def jl(p, rows):
    w(p, '\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n')


def asst(ts, tools=(), usage=None, text=None, side=False):
    c = [{'type': 'tool_use', 'id': i, 'name': n, 'input': inp} for i, n, inp in tools]
    if text:
        c.append({'type': 'text', 'text': text})
    m = {'role': 'assistant', 'content': c}
    if usage:
        m['usage'] = usage
    return {'type': 'assistant', 'timestamp': ts, 'isSidechain': side, 'message': m}


def res(ts, *items):  # items: (tool_use_id, 결과 글, is_error)
    return {'type': 'user', 'timestamp': ts, 'message': {'role': 'user', 'content': [
        {'type': 'tool_result', 'tool_use_id': i, 'content': t, 'is_error': er} for i, t, er in items]}}


def user(ts, text):
    return {'type': 'user', 'timestamp': ts, 'message': {'role': 'user', 'content': text}}


def att(ts, a):
    return {'type': 'attachment', 'timestamp': ts, 'attachment': a}


U = lambda n: {'input_tokens': 3, 'cache_creation_input_tokens': n - 3, 'cache_read_input_tokens': 0}
LISTS = [
    att(IN, {'type': 'skill_listing', 'content': '- gp:helper: 돕는 skill\n- used:thing: 쓴 skill\n- mine: 내 skill'}),
    att(IN, {'type': 'agent_listing_delta', 'addedTypes': ['ag:planner', 'Explore']}),
    att(IN, {'type': 'deferred_tools_delta', 'addedNames': ['mcp__srv__do', 'mcp__usedsrv__go', 'mcp__plugin_pm_x__run', 'Monitor']}),
    att(IN, {'type': 'mcp_instructions_delta', 'addedNames': ['instsrv', 'my-srv', 'claude.ai Canva'], 'addedBlocks': ['## instsrv\n안내', '## my-srv', '## Canva']}),
    att(IN, {'type': 'deferred_tools_delta', 'addedNames': ['mcp__ccd_app__x', 'mcp__my-srv__go']}),
]


def build(root):
    P = os.path.join(root, 'projects')
    # s1: 막힘 두 개가 한 줄(동시 호출) + 일반 실패 + 내 글·사람 글 속 hook 이름 + 목록 + 첫 응답 토큰 1000
    jl(f'{P}/-u-alpha/s1.jsonl', [user(IN, '시작')] + LISTS + [
        asst(IN, [('t1', 'Write', {'file_path': '/a/x.py'}), ('t2', 'Edit', {'file_path': '/a/y.md'})], usage=U(1000)),
        res(IN, ('t1', GATE, True), ('t2', GATE.replace('Write', 'Edit'), True)),
        asst(IN, [('t3', 'Bash', {'command': 'npm test'})], text='[Gate Keeper]가 막았다. PreToolUse:Write hook error 이라고 내가 적음'),
        res(IN, ('t3', 'Exit code 1 FAIL tests', True)),
        user(IN, '사람이 붙여 넣음: PreToolUse:Bash hook error: [Gate Keeper] 이건 사람 글'),
        asst(IN, [('t4', 'Skill', {'skill': 'used:thing'})]),
        asst(IN, [('t5', 'mcp__usedsrv__go', {})]),
        res(IN, ('t5', 'mcp__srv__do 와 gp:helper 를 언급만 함', False)),
        asst(IN, [('t7', 'mcp__my-srv__go', {})]),
        # API 요청 사본 줄: 같은 막힘이 들어 있어도 세지 않는다(실제로 450 대 396으로 틀렸던 길)
        {'type': 'api-request-blob', 'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 't1', 'content': GATE, 'is_error': True}]}},
    ])
    # s1b: 이어 연 세션 — 앞 기록(막힘 t1, skill t4, /명령 메시지)을 복사해 둔다: 한 번만 센다
    jl(f'{P}/-u-alpha/s1b.jsonl', [dict(user(IN, '<command-name>/typed:go</command-name>'), uuid='m-typed'),
        asst(IN, [('t1', 'Write', {'file_path': '/a/x.py'})], usage=U(1000)),
        res(IN, ('t1', GATE, True)),
        asst(IN, [('t4', 'Skill', {'skill': 'used:thing'})])])
    # s2: 사람이 친 /명령, 하위 에이전트(isSidechain) 첫 응답은 시작 토큰이 아님, 시작 토큰 3000
    jl(f'{P}/-u-alpha/s2.jsonl', [dict(user(IN, '<command-name>/typed:go</command-name>'), uuid='m-typed'),
        att(IN, {'type': 'skill_listing', 'content': '- typed:go: 사람이 친 명령'}),
        asst(IN, usage=U(99999), side=True),
        asst(IN, usage=U(3000)),
        asst(IN, [('t6', 'Agent', {'subagent_type': 'ag:planner'})]),
    ])
    # s3: 기간 밖(옛 기록) — 막힘·사용·세션 모두 세지 않음
    jl(f'{P}/-u-beta/s3.jsonl', [user(OLD, '옛날')] + [dict(x, timestamp=OLD) for x in LISTS] + [
        asst(OLD, [('o1', 'Write', {'file_path': '/b/z.py'})], usage=U(5000)), res(OLD, ('o1', GATE, True)),
        asst(OLD, [('o2', 'Skill', {'skill': 'gp:helper'})])])
    # s4: 다른 프로젝트, 이름(제목) 없는 hook의 막힘, 플러그인 MCP 도구 사용, 시작 토큰 2000
    jl(f'{P}/-u-beta/s4.jsonl', [user(IN, '베타'), asst(IN, [('b1', 'Bash', {'command': 'git push origin main'})], usage=U(2000)),
                                res(IN, ('b1', 'PreToolUse:Bash hook error: main으로 push 막힘', True)),
                                asst(IN, [('b2', 'mcp__plugin_pm_x__run', {})])])
    # 하위 에이전트 기록: 사용은 세되 세션·시작 토큰은 아님
    jl(f'{P}/-u-beta/s4/subagents/a1.jsonl', [asst(IN, [('c1', 'mcp__srvsub__q', {})], usage=U(7777))])
    # 플러그인 폴더: Gate Keeper 문구가 gp 플러그인 hook 스크립트에 있음(다른 플러그인 시험 폴더의 같은 글은 무시)
    C = os.path.join(root, 'cache')
    w(f'{C}/mkt/a-other/1.0/tests/gate.test.js', "'Gate Keeper'\n")
    w(f'{C}/mkt/gp/1.0/scripts/hooks/gate.js', "const T='[Gate Keeper]';\n")
    w(f'{C}/mkt/a-other/1.0/hooks/x.js', "// PreToolUse hook 예시\n")
    w(f'{C}/mkt/guard/1.0/hooks/push.sh', "echo 'main으로 push 막힘' >&2\n")
    st = os.path.join(root, 'settings.json')
    w(st, json.dumps({'enabledPlugins': {'gp@mkt': True, 'ag@mkt': True, 'off@mkt': False}}))
    cj = os.path.join(root, 'claude.json')
    w(cj, json.dumps({'mcpServers': {'srv': {}, 'usedsrv': {}}, 'projects': {'/a': {'mcpServers': {'instsrv': {}, 'my-srv': {}}}}}))
    return P, C, st, cj


def main():
    root = tempfile.mkdtemp(prefix='ad-diag-')
    P, C, st, cj = build(root)
    calls = []

    def runner(settings):  # 가짜 claude -p: 지금 설정 10000, gp를 끄면 7000, srv를 끄면 9000
        calls.append(settings)
        v = 10000
        if (settings.get('enabledPlugins') or {}).get('gp@mkt') is False:
            v = 7000
        if any(d.get('serverName') == 'srv' for d in settings.get('deniedMcpServers') or []):
            v = 9000
        return '\n'.join([json.dumps({'type': 'system', 'subtype': 'init'}),
                          json.dumps({'type': 'assistant', 'message': {'usage': U(v)}}),
                          json.dumps({'type': 'assistant', 'message': {'usage': U(v + 500)}}),
                          json.dumps({'type': 'result', 'usage': U(v * 2)})])

    R = D.run(P, C, st, days=30, until=UNTIL, do_measure=True, runner=runner, claude_json=cj)
    S = R['scan']
    blocks = S['blocks']
    rx = R['rx']
    rxs = {(r['kind'], r.get('source') or r.get('title')): r for r in rx}
    unk = rxs.get(('block', 'main으로 push 막힘'), {})
    cases = [
        ('D01', '한 줄에 막힘 두 개(동시 호출)를 둘 다 센다', sum(1 for b in blocks if b[4] == 'Gate Keeper') == 2),
        ('D02', 'Claude·사람 글 속 hook 이름·일반 실패는 막힘이 아님', len(blocks) == 3 and S['errors_other'] == 1),
        ('D03', '기간 밖 기록은 세지 않음', all(b[0] == IN for b in blocks) and 'plugin:gp' not in S['uses']),
        ('D04', 'hook 이름으로 플러그인을 찾음(시험 폴더의 같은 글 무시)', R['owners'].get('Gate Keeper') == 'gp'),
        ('D05', '제목 없는 hook은 막을 때 낸 글로 주인을 찾음(일반 낱말로 찾지 않음)', unk.get('owner') == 'guard' and unk.get('count') == 1),
        ('D06', 'Claude가 부른 skill은 사용', S['uses'].get('plugin:used') == 1),
        ('D07', '사람이 친 /명령은 사용', S['uses'].get('plugin:typed') == 1),
        ('D08', 'agent 호출은 사용', S['uses'].get('plugin:ag') == 1),
        ('D09', 'MCP 도구 호출은 사용(일반·플러그인·하위 에이전트)', S['uses'].get('mcp:usedsrv') == 1 and S['uses'].get('plugin:pm') == 1 and S['uses'].get('mcp:srvsub') == 1),
        ('D10', '목록·글에 이름만 나온 것은 사용 아님', 'plugin:gp' not in S['uses'] and 'mcp:srv' not in S['uses']),
        ('D11', '실림: 목록에 오른 주 세션 수(기간 밖 제외)', S['loaded'].get('plugin:gp') == 1 and S['loaded'].get('mcp:srv') == 1 and S['loaded'].get('mcp:instsrv') == 1 and S['loaded'].get('plugin:typed') == 1),
        ('D12', '세션 수·시작 토큰 중앙값(첫 주 응답만, 하위 에이전트·기간 밖 제외)', S['sessions'] == 4 and S['start_median'] == 1500 and D.scan(P, 30, UNTIL)['starts'] == [1000, 1000, 3000, 2000]),
        ('D13', '안 쓰는 실린 것만 끄기 처방, 쓴 것은 처방 없음', ('unused', 'plugin:gp') in rxs and ('unused', 'mcp:srv') in rxs and not any(k in rxs for k in [('unused', 'plugin:used'), ('unused', 'plugin:ag'), ('unused', 'mcp:usedsrv'), ('unused', 'plugin:typed')])),
        ('D14', '막힌 플러그인과 안 쓰는 플러그인을 한 처방으로 이음', rxs.get(('unused', 'plugin:gp'), {}).get('also_blocks') is True and rxs.get(('unused', 'mcp:srv'), {}).get('also_blocks') is False),
        ('D15', '끈 효과 실측: 첫 응답 값으로, 지금 설정 앞뒤 두 번', R['measure']['stable'] and R['measure']['base_runs'] == [10000, 10000] and rxs.get(('unused', 'plugin:gp'), {}).get('saved') == 3000 and rxs.get(('unused', 'mcp:srv'), {}).get('saved') == 1000 and rxs.get(('unused', 'plugin:gp'), {}).get('conf_saved') == '실측'),
        ('D16', '끄는 설정: 플러그인은 설정의 전체 이름, MCP는 서버 이름', {'enabledPlugins': {'gp@mkt': False}} in calls and {'deniedMcpServers': [{'serverName': 'srv'}]} in calls and calls[0] == {} and calls[-1] == {}),
        ('D17', '처방 순서: 막힘 많은 것 먼저, 그다음 줄어드는 양 큰 것', [r['kind'] for r in rx[:2]] == ['block', 'block'] and rx[0]['count'] > rx[1]['count'] and len(rx) > 2 and rx[2].get('source') == 'plugin:gp'),
    ]
    cases += [
        ('D20', 'MCP 서버 이름: 하이픈은 그대로, "claude.ai X"는 claude_ai_X', S['uses'].get('mcp:my-srv') == 1 and S['loaded'].get('mcp:my-srv') == 1 and 'mcp:my_srv' not in S['loaded'] and ('unused', 'mcp:my-srv') not in rxs and ('unused', 'mcp:claude_ai_Canva') in rxs),
        ('D21', '이어 연 세션의 복사본·API 요청 사본은 한 번만(막힘·skill·/명령)', len(blocks) == 3 and S['uses'].get('plugin:used') == 1 and S['uses'].get('plugin:typed') == 1),
        ('D22', '끌 수 없는 것(Claude 앱이 넣는 도구·켜지 않은 플러그인)은 처방하지 않음', ('unused', 'mcp:ccd_app') not in rxs and 'mcp:ccd_app' in S['loaded'] and not any(c.get('enabledPlugins', {}).get('typed@mkt') is False for c in calls)),
    ]
    seq = iter([10000, 7000, 11000])
    shaky = lambda st: json.dumps({'type': 'assistant', 'message': {'usage': U(next(seq))}})
    M = D.measure(['plugin:gp'], {'gp': 'gp@mkt'}, shaky)
    cases.append(('D18', '지금 설정이 2% 넘게 흔들리면 줄어든 양을 내지 않음', M['stable'] is False and M['rows'][0]['saved'] is None))
    R2 = D.run(P, C, st, days=30, until=UNTIL, do_measure=True, runner=runner, claude_json=cj)
    cases.append(('D19', '다시 돌려도 같은 결과', json.dumps(R2, sort_keys=True) == json.dumps(R, sort_keys=True)))
    bad = 0
    for cid, desc, ok in cases:
        print(('통과' if ok else '실패'), cid, desc)
        bad += not ok
    if bad:
        print(json.dumps(dict(blocks=blocks, uses=S['uses'], loaded=S['loaded'], sessions=S['sessions'], start=S['start_median'], owners=R['owners'], measure=R['measure'], rx=[(r['kind'], r.get('source') or r.get('title')) for r in rx]), ensure_ascii=False, indent=1))
    print(f'{len(cases) - bad}/{len(cases)} 통과')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
