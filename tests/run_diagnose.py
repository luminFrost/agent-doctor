#!/usr/bin/env python3
"""진단 정답 시험: 답을 아는 가짜 Claude 설정 폴더(대화 기록·입력 기록·플러그인·설정)를 만들어 diagnose가 정확히 세고,
사람을 잘못 이끌지 않는지 본다. 실제로 틀렸던 길과 독립 검증자 8명(2회)이 재현한 길을 함정으로 넣는다.
결정(docs/plan/diagnose-decisions.md): hook 주인은 후보와 근거만, 끄기는 확실할 때만, 실측은 기본 끔·동의 뒤·hook 끄고.
  python3 tests/run_diagnose.py   → 하나라도 틀리면 종료 코드 1"""
import itertools, json, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import diagnose as D

UNTIL = '2026-12-21T12:00:00Z'
IN = '2026-12-20T10:00:00.000Z'      # 기간 안
IN2 = '2026-12-20T11:00:00.000Z'
EARLY = '2026-12-19T09:00:00.000Z'   # 기간 안, 더 이른 시작
OLD = '2026-10-01T10:00:00.000Z'     # 기간 밖
GATE = 'PreToolUse:Write hook error: [Gate Keeper] Before creating x, present these facts'
_uid = itertools.count(1)


def w(p, s):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w', encoding='utf8').write(s)


def jl(p, rows):
    sid = os.path.splitext(os.path.basename(p))[0]
    rows = [dict(r, sessionId=r.get('sessionId') or sid) if r.get('type') in ('user', 'assistant', 'attachment') else r for r in rows]
    w(p, '\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n')
    return rows


def L(d, uid=None, entry='cli', cwd=None):
    d = dict(d, uuid=uid or 'u%d' % next(_uid), entrypoint=entry)
    if cwd:
        d['cwd'] = cwd
    return d


def asst(ts, tools=(), usage=None, text=None, side=False, **k):
    c = [{'type': 'tool_use', 'id': i, 'name': n, 'input': inp} for i, n, inp in tools]
    if text:
        c.append({'type': 'text', 'text': text})
    m = {'role': 'assistant', 'content': c}
    if usage is not None:
        m['usage'] = usage
    return L({'type': 'assistant', 'timestamp': ts, 'isSidechain': side, 'message': m}, **k)


def res(ts, *items, **k):
    return L({'type': 'user', 'timestamp': ts, 'message': {'role': 'user', 'content': [
        {'type': 'tool_result', 'tool_use_id': i, 'content': t, 'is_error': er} for i, t, er in items]}}, **k)


def user(ts, text, **k):
    return L({'type': 'user', 'timestamp': ts, 'message': {'role': 'user', 'content': text}}, **k)


def att(ts, a, **k):
    return L({'type': 'attachment', 'timestamp': ts, 'attachment': a}, **k)


U = lambda n: {'input_tokens': 3, 'cache_creation_input_tokens': n - 3, 'cache_read_input_tokens': 0}
SKILLS = ['gp:helper', 'used:thing', 'plain:x', 'inv:r', 'watchx:watchx', 'quiet:q', 'oldp:o', 'offp:z', 'histp:go',
          'twa:review', 'twb:review', 'my.tool:t', 'docsp:d', 'typed:go', 'syncp:s']
LISTS = lambda ts, **k: [
    att(ts, {'type': 'skill_listing', 'content': '\n'.join('- %s: 설명' % s for s in SKILLS) + '\n- mine: 내 skill\n- review2: 내 명령'}, **k),
    att(ts, {'type': 'agent_listing_delta', 'addedTypes': ['ag:planner', 'Explore']}, **k),
    att(ts, {'type': 'deferred_tools_delta', 'addedNames': ['mcp__srv__do', 'mcp__usedsrv__go', 'mcp__plugin_my_plug_srv__run', 'mcp__ccd_app__x',
                                                           'mcp__my-srv__go', 'mcp__projsrv__p', 'mcp__notes__daily', 'mcp__srv2__r', 'mcp__mentioned__m',
                                                           'mcp__claude_ai_Drive__s', 'Monitor']}, **k),
    att(ts, {'type': 'mcp_instructions_delta', 'addedNames': ['claude.ai Canva', 'claude.ai Notion (beta)', 'docs'], 'addedBlocks': ['a', 'b', 'c']}, **k),
]


def build(root):
    C = os.path.join(root, '.claude')
    P = os.path.join(C, 'projects')
    H = os.path.join(root, 'home')
    PROJ = os.path.join(root, 'proj')
    PROJ2 = os.path.join(root, 'proj2')
    os.environ['AD_TEST_HOME'] = H
    s1 = [user(IN, '시작', cwd=PROJ)] + LISTS(IN) + [
        asst(IN, [('t1', 'Write', {'file_path': '/a/x.py'}), ('t2', 'Edit', {'file_path': '/a/y.md'})], usage=U(1000), uid='s1-a1'),
        res(IN, ('t1', GATE, True), ('t2', GATE.replace('Write', 'Edit'), True), uid='s1-r1'),
        asst(IN, [('t3', 'Bash', {'command': 'python3 tests/x.py'})], text='[Gate Keeper]가 막았다. PreToolUse:Write hook error 라고 내가 적음'),
        res(IN, ('t3', 'Exit code 1\nFAIL: PreToolUse:Write hook error: [Gate Keeper] 를 출력함', True)),
        user(IN, '사람이 붙여 넣음: PreToolUse:Bash hook error: [Gate Keeper] 이건 사람 글'),
        user(IN, 'Below is a conversation log: <command-name>/plain:x</command-name> 를 인용'),
        asst(IN, [('t4', 'Skill', {'skill': 'used:thing'}), ('t5', 'mcp__usedsrv__go', {}), ('t6', 'Agent', {'subagent_type': 'ag:planner'}),
                  ('t7', 'mcp__my-srv__go', {}), ('t8', 'mcp__plugin_my_plug_srv__run', {}), ('t9', 'mcp__claude_ai_Notion_beta__search', {}),
                  ('t10', 'ReadMcpResourceTool', {'server': 'docs', 'uri': 'x'}), ('t11', 'ReadMcpResourceTool', {'server': 'plugin:docsp:kb', 'uri': 'y'})]),
        res(IN, ('t5', 'mcp__srv__do 와 gp:helper 와 plain:x 를 언급만 함', False)),
        att(IN, {'type': 'invoked_skills', 'skills': [{'name': 'inv:r', 'path': 'plugin:inv:r', 'content': '…'}, '문자열 항목(이상한 모양)']}),
        att(IN, {'type': 'hook_additional_context', 'content': ['시작 글'], 'hookKinds': ['PluginHookText quiet@mkt']}),
        att(IN, {'type': 'deferred_tools_delta', 'addedNames': 5}),   # 모양이 틀린 줄
        user(IN, '<command-name>/mcp__notes__daily</command-name>'),
        user(IN, '<command-name>/srv2:review</command-name>'),
        user(IN, '<command-name>/review</command-name>'),
        asst(IN, [('h1', 'Bash', {'command': 'tmux'}), ('h2', 'Bash', {'command': 'x'}), ('h3', 'Bash', {'command': 'git push'}),
                  ('h4', 'Bash', {'command': 'rm -rf a'}), ('h5', 'Bash', {'command': 'y'}), ('h6', 'Edit', {'file_path': '/a/z'}),
                  ('h7', 'Bash', {'command': 'cd /a && git push origin main'}), ('h8', 'Bash', {'command': 'w'}), ('h9', 'Bash', {'command': 'v'}),
                  ('h10', 'Bash', {'command': 'u'}), ('h11', 'Bash', {'command': 't'}),
                  ('h12', 'Bash', {'command': 'cd /a && git push origin main'}), ('h13', 'Bash', {'command': 's'}), ('h14', 'Bash', {'command': 'r'}),
                  ('h15', 'Write', {'file_path': '/a/f0.py'}), ('h16', 'Write', {'file_path': '/a/f1.py'}), ('h17', 'Write', {'file_path': '/b/f2.md'})], usage={'input_tokens': 'n/a'}),
        res(IN, ('h1', 'PreToolUse:Bash hook error: [Hook] tmux 안에서 실행하세요', True),
            ('h2', 'PreToolUse:Bash hook error: Blocked by hook', True),
            ('h3', 'PreToolUse:Bash hook error: [%s/guard.sh]: main으로 push 금지' % H, True),
            ('h4', 'PreToolUse:Bash hook error: rm 금지. 대신 [trash] 명령을 쓰세요', True),
            ('h5', 'Hook PreToolUse:Bash denied this tool', True),
            ('h6', 'PostToolUse:Edit hook error: [Lint Note] 고친 뒤 알림', True),
            ('h7', 'PreToolUse:Bash hook error: 조합된 push 막힘 문구', True),
            ('h8', 'PreToolUse:Bash hook error: [No Main Push] main 금지', True),
            ('h9', 'PreToolUse:Bash hook error: [Proj Rule] 프로젝트 규칙', True),
            ('h10', 'PreToolUse:Bash hook error: [Home Rule] 홈 규칙', True),
            ('h11', 'PreToolUse:Bash hook error: [Twin Rule] 둘 다 가진 글', True),
            ('h12', 'PreToolUse:Bash hook error: main branch 직접 push는 막혀 있습니다. 대신 PR', True),
            ('h13', 'PreToolUse:Bash hook error: [Inline Guard] 막음', True),
            ('h14', 'PreToolUse:Bash hook error: [Push Guard] main 금지', True),
            ('h15', 'PreToolUse:Write hook error: [Path Gate] Before creating /a/f0.py, present facts (denial #3 this session)', True),
            ('h16', 'PreToolUse:Write hook error: Before creating /a/f1.py, present facts (denial #4 this session)', True),
            ('h17', 'PreToolUse:Write hook error: Before creating /b/f2.md, present facts', True)),
        att(IN, {'type': 'hook_blocking_error', 'hookName': 'Stop', 'hookEvent': 'Stop', 'blockingError': {'blockingError': '한국어로 다시 쓰세요. 이유', 'command': '한국어 답인지 확인'}}),
        res(IN, ('t1', GATE, True)),                                   # 같은 호출 id의 막힘을 다른 줄에 또
        dict(res(IN, ('nt1', GATE, True)), timestamp=None),           # 시각 없는 줄
        {'type': 'api-request-blob', 'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 'zz', 'content': GATE, 'is_error': True}]}},
    ]
    s1 = jl(f'{P}/-u-alpha/s1.jsonl', s1)
    # 이어 연 세션: 이름이 원본보다 앞에 정렬되고, 맨 앞에 새 안내 줄(isMeta)이 있음 — 그래도 복사본으로 알아봐야 한다
    jl(f'{P}/-u-0fork/0fork.jsonl', [dict(user(IN2, '안내'), isMeta=True), s1[1], s1[5], s1[6]] +
       [user(IN2, '<command-name>/watchx</command-name>'), asst(IN2, usage=U(50000))])
    # s2: 사람이 친 명령, 하위 에이전트 첫 응답·합성 응답(0)은 시작 아님 → 시작 3000
    jl(f'{P}/-u-alpha/s2.jsonl', [user(IN, '<command-message>typed:go</command-message>\n<command-name>/typed:go</command-name>')] + LISTS(IN)[:1] + [
        asst(IN, usage=U(99999), side=True), asst(IN, usage={'input_tokens': 0}), asst(IN, usage=U(3000))])
    # s3: 기간 밖 — oldp 사용(마지막 사용일만), 막힘 안 셈
    jl(f'{P}/-u-beta/s3.jsonl', [user(OLD, '옛날'), asst(OLD, [('o1', 'Skill', {'skill': 'oldp:o'}), ('o2', 'Write', {})], usage=U(5000)), res(OLD, ('o2', GATE, True))])
    # s4: 기간 전에 열어 기간 안까지 이어진 세션 — 세션·실림으로는 세되 시작 토큰은 아님(목록은 기간 전에만)
    jl(f'{P}/-u-beta/s4.jsonl', [user(OLD, '오래 연 세션')] + LISTS(OLD) + [asst(OLD, usage=U(7000)), user(IN, '이어서'), asst(IN, usage=U(180000))])
    # s5: 새 세션, 시작 2000 + 시각 없는 응답(무시) + 하위 에이전트 기록(사용은 셈)
    jl(f'{P}/-u-beta/s5.jsonl', [user(EARLY, '베타'), dict(asst(EARLY, usage=U(4444)), timestamp=None), asst(EARLY, usage=U(2000))])
    # 하위 에이전트 기록: 줄이 부모 세션 id(s5)를 지님 — 복사본이 아니다. 사용·막힘은 셈
    jl(f'{P}/-u-beta/s5/subagents/a1.jsonl', [dict(asst(IN, [('c1', 'mcp__srvsub__q', {}), ('c2', 'Write', {})], usage=U(7777)), sessionId='s5'),
                                             dict(res(IN, ('c2', GATE, True)), sessionId='s5')])
    jl(f'{P}/-u-beta/agent-old.jsonl', [asst(IN, usage=U(8888))])          # 옛 꼴 하위 에이전트 기록
    # 프로그램이 띄운 세션 ①: 요약 — sdk 2번 + 데스크톱 앱 1번, 첫 글이 같음(3번)
    for i, ent in enumerate(['sdk-cli', 'sdk-cli', 'claude-desktop']):
        jl(f'{P}/-u-beta/auto{i}.jsonl', [dict(user(IN, 'Summarize this conversation log <command-name>/plain:x</command-name>', entry=ent), promptSource='sdk')] +
           [dict(x, entrypoint=ent) for x in LISTS(IN)] + [asst(IN, usage=U(64000), entry=ent)])
    # 사람이 같은 요청을 세 번 직접 친 세션: 사람 세션(promptSource typed)
    for i in range(3):
        jl(f'{P}/-u-gamma/same{i}.jsonl', [dict(user(IN, '같은 요청을 다시'), promptSource='typed'), asst(IN, usage=U(4000 + i))])
    # 데스크톱 앱에서 사람이 친 세션: promptSource는 sdk지만 origin이 사람 → 사람 세션
    jl(f'{P}/-u-gamma/desk.jsonl', [dict(user(IN, '데스크톱에서 직접', entry='claude-desktop'), promptSource='sdk', origin={'kind': 'human'})])
    # 옛 꼴(promptSource 없음): 같은 /명령을 인자만 바꿔 세 번 시작 → 사람 세션(명령으로 시작한 글은 반복 기준에서 뺌)
    for i in range(3):
        jl(f'{P}/-u-gamma/cmd{i}.jsonl', [user(IN, '<command-message>aif:work</command-message>\n<command-name>/aif:work</command-name>\n<command-args>task-%d</command-args>' % i)])
    # 빈 세션·관리 명령만 친 세션: 사람 세션으로 세지 않음
    jl(f'{P}/-u-gamma/empty1.jsonl', [att(IN, {'type': 'hook_success'})])
    jl(f'{P}/-u-gamma/empty2.jsonl', [user(IN, '<command-name>/mcp</command-name>')])
    jl(f'{P}/-u-gamma/empty3.jsonl', [user(IN, '<command-name>/plugin</command-name>\n<command-message>plugin</command-message>'),     # 관리 명령과 그 출력 줄만(실제 기록 꼴)
                                      user(IN, '<local-command-stdout>플러그인 목록…</local-command-stdout>'), user(IN, '<local-command-stderr>x</local-command-stderr>')])
    # 다른 프로젝트(PROJ2): 거기 설정의 hook은 PROJ에서 일어난 막힘에 걸리지 않음, 거기서만 끈 플러그인은 PROJ에선 켜짐
    jl(f'{P}/-u-p2/s6.jsonl', [user(IN, '두 번째 프로젝트', cwd=PROJ2), asst(IN, usage=U(1500), cwd=PROJ2)])
    # 프로그램이 띄운 세션 ②: 사람이 맡긴 무인 작업 — 실제 사용·막힘은 센다
    jl(f'{P}/-u-beta/job.jsonl', [user(IN, '무인 실행: 대시보드 고쳐', entry='sdk-cli'), asst(IN, [('j1', 'mcp__srvauto__go', {}), ('j2', 'Write', {})], usage=U(30000), entry='sdk-cli'),
                                 res(IN, ('j2', GATE, True), entry='sdk-cli')])
    # 읽을 수 없는 기록 파일
    bad = f'{P}/-u-beta/locked.jsonl'
    jl(bad, [user(IN, '잠김')])
    os.chmod(bad, 0)
    # 입력 기록: histp를 /명령으로 쓴 흔적, "mentioned" 서버 이름을 말한 흔적
    w(os.path.join(C, 'history.jsonl'), '\n'.join(json.dumps(x, ensure_ascii=False) for x in [
        {'display': '/histp:go 해 줘', 'timestamp': 1790000000000}, {'display': 'mentioned 를 써서 분석해', 'timestamp': 1791000000000},
        {'display': '그냥 글', 'timestamp': 1792000000000}, {'display': '/plugin install plain@mkt', 'timestamp': 1793000000000}]) + '\n')
    # 플러그인 설치
    pre = lambda m, extra=None: json.dumps({'hooks': {'PreToolUse': [dict({'matcher': m, 'hooks': [{'type': 'command', 'command': 'node ${CLAUDE_PLUGIN_ROOT}/h.js'}]}, **(extra or {}))]}})
    cache = os.path.join(C, 'plugins', 'cache')
    paths, plugin_json = {}, {}
    spec = {
        'gp': {'scripts/hooks/gate.js': "const T='[Gate Keeper]';", 'hooks/hooks.json': pre('Write|Edit'), 'x.js': '// [Hook] 머리말, Blocked by hook'},
        'plain': {'skills/x/SKILL.md': '없음'},
        'used': {}, 'ag': {}, 'inv': {}, 'watchx': {}, 'oldp': {}, 'my_plug': {}, 'histp': {}, 'twa': {}, 'twb': {}, 'my.tool': {}, 'docsp': {},
        'quiet': {'scripts/start.sh': 'echo 시작'},
        'sumr': {'hooks/hooks.json': json.dumps({'hooks': {'SessionEnd': [{'hooks': [{'type': 'command', 'command': 'node ${CLAUDE_PLUGIN_ROOT}/lib/sum.js'}]}],
                                                         'Stop': [{'hooks': [{'type': 'command', 'command': 'node ${CLAUDE_PLUGIN_ROOT}/stop.js'}]}]}}),
                 'lib/sum.js': "const P='Summarize this conversation log';"},
        'comp': {'plugin/hooks/hooks.json': json.dumps({'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'if': 'Bash(git push*)', 'command': 'node', 'args': ['${CLAUDE_PLUGIN_ROOT}/b.mjs', 'guard']}]}]}),
                 'b.mjs': "const a='조합된 push'; const m=a+' 막힘 문구';"},
        'never': {'hooks/hooks.json': json.dumps({'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'if': 'Bash(rm *)', 'command': 'x'}]}]})},
        'tw1': {'hooks/hooks.json': pre('Bash'), 'a.js': 'Twin Rule // [Hook] 예', 'tests/t.js': "'Proj Rule'"}, 'tw2': {'hooks/hooks.json': pre('Bash'), 'b.js': 'Twin Rule'},
        'copyp': {'notes.js': "'[No Main Push] main 금지' 'Proj Rule' 'Home Rule'"},
        'aaa': {'tests/gate.test.js': "'Gate Keeper'"},
        'offp': {'hooks/hooks.json': pre('*'), 'g.js': "'main으로 push 금지' 'Gate Keeper'"},
        'tool@a': {}, 'tool@b': {},
        'colon': {'hooks/hooks.json': json.dumps({'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'if': 'Bash(git push:*)', 'command': 'node x.js'}]}]}),
                  'x.js': "const a='main branch 직접 push'; m=a+'는 막혀 있습니다'"},
        'inl': {'g.js': "'[Inline Guard] 막음'"},
        'realg': {'hooks/hooks.json': json.dumps({'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': "echo '[Push Guard] main 금지' >&2; exit 2"}]}]})},
        'projoff': {'hooks/hooks.json': pre('Bash')}, 'projon': {'hooks/hooks.json': pre('Bash')},
    }
    plugin_json['inl'] = {'name': 'inl', 'hooks': {'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'node ${CLAUDE_PLUGIN_ROOT}/g.js'}]}]}}
    plugin_json['comp'] = {'name': 'comp', 'hooks': './plugin/hooks/hooks.json'}
    for name, files in spec.items():
        pid = name if '@' in name else name + '@mkt'
        base = os.path.join(cache, pid.split('@')[1], pid.split('@')[0], '1.0')
        w(os.path.join(base, '.keep'), '')
        for rel, txt in files.items():
            w(os.path.join(base, rel), txt)
        if name in plugin_json:
            w(os.path.join(base, '.claude-plugin', 'plugin.json'), json.dumps(plugin_json[name]))
        paths[pid] = base
    w(os.path.join(C, 'plugins', 'installed_plugins.json'), json.dumps({'version': 2, 'plugins': {pid: [{'scope': 'user', 'installPath': p}] for pid, p in paths.items()}}))
    w(os.path.join(H, 'guard.sh'), "echo 'main으로 push 금지'")
    w(os.path.join(H, 'guard2.sh'), "echo '[Home Rule] 홈 규칙'")
    en = {pid: True for pid in paths}
    en['offp@mkt'] = False
    en['projon@mkt'] = False
    w(os.path.join(C, 'settings.json'), json.dumps({'enabledPlugins': en, 'hooks': {
        'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'bash %s/guard.sh' % H},
                                                     {'type': 'command', 'command': "jq . && { echo '[No Main Push] main 금지' >&2; exit 2; }"},
                                                     {'type': 'command', 'command': 'bash $AD_TEST_HOME/guard2.sh'}]}],
        'Stop': [{'hooks': [{'type': 'command', 'command': 'python3 k.py', 'statusMessage': '한국어 답인지 확인'}, {'type': 'command', 'command': 'other'}]}]}}))
    w(os.path.join(C, 'settings.local.json'), json.dumps({'enabledPlugins': ['모양이 틀린 값']}))
    w(os.path.join(PROJ, '.claude', 'settings.json'), json.dumps({'enabledPlugins': {'projon@mkt': True}, 'hooks': {'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'bash ${CLAUDE_PROJECT_DIR}/rule.sh'}]}]}}))
    w(os.path.join(PROJ, 'rule.sh'), "echo '[Proj Rule] 프로젝트 규칙'")
    w(os.path.join(PROJ2, '.claude', 'settings.json'), json.dumps({'enabledPlugins': {'projoff@mkt': False},
        'hooks': {'PreToolUse': [{'matcher': '*', 'hooks': [{'type': 'command', 'command': 'echo p2'}]}]}}))
    w(os.path.join(C, 'plugins', 'synced', 'acct', 'x1', '.claude-plugin', 'plugin.json'), json.dumps({'name': 'histp'}))
    w(os.path.join(C, 'plugins', 'synced', 'acct', 'x2', '.claude-plugin', 'plugin.json'), json.dumps({'name': 'syncp'}))   # 설치 기록에 없는 claude.ai 플러그인
    w(os.path.join(root, '.claude.json'), json.dumps({'pluginUsage': {'quiet@mkt': {'usageCount': 5, 'lastUsedAt': 1796000000000}, 'quiet@inline': {'usageCount': 2, 'lastUsedAt': 1e20}},
                                                      'mcpServers': {'srv': {}, 'usedsrv': {}, 'docs': {}, 'notes': {}, 'srv2': {}, 'mentioned': {}},
                                                      'projects': {'/a': {'mcpServers': {'my-srv': {}, 'projsrv': {}}}}}))
    return C, bad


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
    root = os.path.realpath(tempfile.mkdtemp(prefix='ad-diag-'))
    C, bad = build(root)
    calls = []
    runner = fake_runner(calls, {'"plain@mkt": false': 7000, 'claude.ai Canva': 9000, '"srv"': 9900})
    st = [os.path.join(C, 'settings.json'), os.path.join(C, 'settings.local.json'), os.path.join(root, 'proj', '.claude', 'settings.json'), os.path.join(root, 'proj2', '.claude', 'settings.json')]
    R = D.run(C, days=30, until=UNTIL, do_measure=True, runner=runner, settings=st)
    S = R['scan']
    B = S['blocks']
    rx = R['rx']
    rxs = {(r['kind'], r.get('source') or r.get('title')): r for r in rx}
    blk = {r['title']: r for r in rx if r['kind'] == 'block'}
    by_title = {}
    for b in B:
        by_title[b[4]] = by_title.get(b[4], 0) + 1
    kinds = {r.get('source'): r['kind'] for r in rx if r.get('source')}
    notes = lambda s: ' '.join(rxs.get(('idle', s), {}).get('notes', []))
    facts = lambda s: ' '.join(rxs.get(('idle', s), {}).get('facts', []))
    offd = os.path.join(tempfile.mkdtemp(prefix='ad-offx-'), 'offx')
    w(os.path.join(offd, 'hooks', 'gate.js'), "console.log('꺼진 표식 글')")
    OFFP = {'offx': dict(enabled=False, paths=[offd]), 'onx': dict(enabled=True, paths=[offd])}
    cases = [
        # 막힘
        ('B01', '한 줄의 동시 막힘을 모두 셈(Gate Keeper: 동시 2 + 무인 작업 1 + 하위 에이전트 1)', by_title.get('Gate Keeper') == 4),
        ('B02', '명령 출력·Claude 글·사람 글 속 hook 글, 실행 뒤(PostToolUse) 알림은 막힘 아님', len(B) == 20 and 'Lint Note' not in by_title),
        ('B03', 'API 요청 사본·같은 호출 id의 재기록·시각 없는 줄·이어 연 세션 복사본은 다시 세지 않음', sum(1 for b in B if b[4] == 'Gate Keeper' and b[1] == '-u-alpha') == 2),
        ('B04', '등록된 hook 목록·글이 든 파일: 꺼진 플러그인·tests 폴더는 넣지 않음', 'plugin:offp' not in blk['Gate Keeper']['registered'] and not any('offp' in p or '/tests/' in p for p in blk['Gate Keeper']['found_in'])),
        ('B31', '켜 둔 곳에는 없고 꺼 둔 플러그인 파일에만 있는 막힘 글은 그 플러그인 이름을 따로 남김(켜 둔 곳에도 있으면 남기지 않음)', D.off_plugins_with('꺼진 표식 글', '꺼진 표식 글', OFFP, {}) == ['offx'] and blk['Gate Keeper']['off_in'] == [] and all('off_in' in r for r in rx if r['kind'] == 'block')),
        ('B05', '막을 때 나온 글이 든 파일을 보여 줌(도구가 달라도 제목별 항목 하나)', [p.split('/')[-1] for p in blk['Gate Keeper']['found_in']] == ['gate.js'] and sum(1 for r in rx if r.get('title') == 'Gate Keeper') == 1 and dict(blk['Gate Keeper']['by_tool']).get('Write') == 3),
        ('B06', '흔한 제목([Hook]·Blocked by hook)은 파일을 찾지 않음(아무 데나 걸림)', blk['Hook']['found_in'] == [] and blk['Blocked by hook']['found_in'] == [] and 'plugin:gp' not in blk['Hook']['registered']),
        ('B07', '"[명령]: 글" 꼴은 그 명령이 적힌 설정 파일을 보여 줌', any(p.endswith(os.path.join('.claude', 'settings.json')) for p in blk['main으로 push 금지']['found_in'])),
        ('B08', '설정에 직접 쓴 hook 명령의 글: 설정 파일과 같은 글을 가진 플러그인 파일을 모두 보여 줌(단정 없음)', any(p.endswith('settings.json') for p in blk['No Main Push']['found_in']) and any(p.endswith('notes.js') for p in blk['No Main Push']['found_in'])),
        ('B09', '등록된 hook: if(Bash(git push*))가 맞는 것은 넣고, 안 맞는 것(never)은 뺌', 'plugin:comp' in blk['조합된 push 막힘 문구']['registered'] and 'plugin:never' not in blk['조합된 push 막힘 문구']['registered']),
        ('B10', '$변수·${CLAUDE_PROJECT_DIR}로 적은 hook 스크립트 안의 글도 찾음(플러그인 tests 폴더는 아님)', any(p.endswith('guard2.sh') for p in blk['Home Rule']['found_in']) and any(p.endswith('rule.sh') for p in blk['Proj Rule']['found_in']) and not any('/tests/' in p for p in blk['Proj Rule']['found_in'])),
        ('B11', '같은 글이 두 플러그인에 있으면 둘 다 보여 줌', sorted(p.split('/')[-1] for p in blk['Twin Rule']['found_in']) == ['a.js', 'b.js']),
        ('B12', 'JSON으로 막은 hook도 막힘, 글 뒤쪽 [괄호]는 제목 아님', by_title.get('') == 1 and by_title.get('rm 금지') == 1),
        ('B13', '단정하는 처방(끄기·유력 주인)이 없음', not any('act' in r or 'likely' in r for r in rx) and not any(r['kind'] in ('unused', 'check') for r in rx)),
        ('B14', '답을 다시 쓰게 한 hook: statusMessage가 적힌 설정 파일을 보여 줌', any(p.endswith('settings.json') for p in rxs.get(('answer_block', '한국어 답인지 확인'), {}).get('found_in', []))),
        ('B15', '기간 밖 막힘은 세지 않음', all(b[0] == IN for b in B)),
        # 사용
        ('U01', 'skill·agent·MCP(일반·하이픈·하위 에이전트) 호출은 사용', all(S['uses'].get(k) == 1 for k in ['plugin:used', 'plugin:ag', 'mcp:usedsrv', 'mcp:my-srv', 'mcp:srvsub'])),
        ('U02', '사람이 맨 앞에 친 /명령은 사용, 붙여 넣은 기록 속 명령은 아님', S['uses'].get('plugin:typed') == 1 and 'plugin:plain' not in S['uses']),
        ('U03', '밑줄 든 플러그인 이름의 MCP는 그 플러그인으로', S['uses'].get('plugin:my_plug') == 1),
        ('U04', 'claude.ai 연결 이름 바꾸기가 Claude Code와 같음', S['uses'].get('mcp:claude_ai_Notion_beta') == 1 and S['loaded'].get('mcp:claude_ai_Notion_beta')),
        ('U05', 'MCP 자료 읽기(일반 서버·플러그인 서버)도 사용', S['uses'].get('mcp:docs') == 1 and S['uses'].get('plugin:docsp') == 1),
        ('U06', '불린 기록(invoked_skills)이 있으면 사용(이상한 모양 항목에도 멈추지 않음)', 'plugin:inv' not in kinds and S['invoked'].get('plugin:inv') == 1),
        ('U07', '접두 없이 친 /명령: 주인이 하나면 사용, 여럿이면 "사용됐을 수도"를 주의에 적음', S['uses'].get('plugin:watchx') == 1 and kinds.get('plugin:twa') == 'idle' and '/review' in notes('plugin:twa')),
        ('U08', 'MCP 명령(/mcp__서버__…, /서버:…)은 그 서버의 사용', S['uses'].get('mcp:notes') == 1 and S['uses'].get('mcp:srv2') == 1),
        ('U11', '입력 기록의 설치·관리 명령(/plugin install)은 쓴 흔적 아님', '입력 기록' not in facts('plugin:plain')),
        ('U09', '목록·글에 이름만 나온 것은 사용 아님', all(k not in S['uses'] for k in ['plugin:gp', 'mcp:srv', 'plugin:plain'])),
        ('U10', '점(.) 든 플러그인 이름: 목록·설치가 같은 키', S['loaded'].get('plugin:my_tool') and kinds.get('plugin:my_tool') == 'idle'),
        # 세션
        ('S01', '프로그램이 띄운 세션: sdk든 앱이든 같은 첫 글 3번이면 따로, 무인 작업의 실제 사용·막힘은 셈', sum(S['auto_sessions'].values()) == 4 and S['uses'].get('mcp:srvauto') == 1 and '같은 요청을 다시' not in S['auto_sessions']),
        ('S02', '사람 세션 수(하위·옛 꼴 agent-*·프로그램 제외, 기간에 걸친 세션 포함, 이어 연 세션 포함)', S['sessions'] == 13),
        ('S03', '시작 토큰: 기간 안에서 새로 시작한 세션의 첫 진짜 응답만(이어 연 세션은 이름 순서와 무관하게 제외)', sorted(S['starts']) == [1000, 1500, 2000, 3000, 4000, 4001, 4002] and S['start_median'] == 3000),
        ('S04', '실림: 사람 세션 수(기간 전에만 실린 목록도 그 세션이 기간 안이면 셈, 복사된 목록은 안 셈)', S['loaded'].get('plugin:gp') == 3 and S['loaded'].get('mcp:srv') == 2),
        ('S05', '같은 첫 글로 뜬 세션: 그 글이 든 파일을 보여 줌', any(r['kind'] == 'auto' and any(p.endswith('sum.js') for p in r['found_in']) and r['count'] == 3 for r in rx)),
        ('S06', '읽을 수 없는 기록 파일은 건너뛰고 세어 알림, 이상한 줄은 건너뜀', (S['coverage']['files_failed'] >= 1 or os.geteuid() == 0) and S['coverage']['lines_skipped'] >= 1),
        # 처방
        ('R01', 'hook 있는 플러그인·시작 글을 넣는 플러그인: 주의에 적음', 'hook 있음' in notes('plugin:gp') and '시작 글' in notes('plugin:quiet')),
        ('R02', '부른 기록 없는 켜진 플러그인·사용자 MCP·claude.ai 연결은 사실만(부른 0번·실린 세션 수)', all(kinds.get(k) == 'idle' and rxs[('idle', k)]['uses'] == 0 and rxs[('idle', k)]['sessions_loaded'] for k in ['plugin:plain', 'mcp:srv', 'mcp:claude_ai_Canva']) and facts('plugin:plain') == ''),
        ('R08', '앱이 남긴 사용 기록(~/.claude.json)·claude.ai에서 받은 같은 이름 플러그인을 사실·주의로', 'quiet@mkt): 5번' in facts('plugin:quiet') and 'quiet@inline): 2번' in facts('plugin:quiet') and 'claude.ai에서 받은 같은 이름' in notes('plugin:histp')),
        ('S07', '데스크톱 앱 사람 세션(origin 사람)·같은 /명령으로 시작한 세션은 사람 세션', '데스크톱에서 직접' not in str(S['auto_sessions']) and 'aif:work' not in str(S['auto_sessions'])),
        ('S08', '가장 이른 기록 날짜와 그것이 기간을 덮는지 알림', S['coverage']['earliest_log'].startswith('2026-10-01') and S['coverage']['window_covered'] is True),
        ('N01', '빈 세션·관리 명령만 친 세션은 사람 세션 아님(따로 셈) — 관리 명령의 출력 줄(local-command-stdout)도 대화가 아님', S['empty_sessions'] == 3),
        ('N02', '다른 프로젝트 설정의 hook은 그 막힘의 등록 목록에 없음, 거기서만 끈 플러그인은 이 프로젝트에선 있음', not any('proj2' in o for o in blk['Hook']['registered']) and 'plugin:projoff' in blk['Hook']['registered'] and 'plugin:projon' in blk['Hook']['registered']),
        ('N03', '조각을 이어 만든 글: 앞 낱말이 든 파일을 따로 보여 줌', blk['main branch 직접 push는 막혀 있습니다']['found_in'] == [] and blk['main branch 직접 push는 막혀 있습니다']['found_prefix'] and any(p.endswith('x.js') for p in blk['main branch 직접 push는 막혀 있습니다']['found_prefix_in'])),
        ('N04', 'if의 "git push:*" 꼴도 접두로 맞춤', 'plugin:colon' in blk['main branch 직접 push는 막혀 있습니다']['registered']),
        ('N05', 'plugin.json에 바로 적은 hook도 등록 목록에', 'plugin:inl' in blk['Inline Guard']['registered'] and any(p.endswith('g.js') for p in blk['Inline Guard']['found_in'])),
        ('N06', 'hooks.json 명령에 바로 쓴 글도 찾음', any(p.endswith('hooks.json') and 'realg' in p for p in blk['Push Guard']['found_in'])),
        ('N07', '제목: 글 속 경로·(denial #N) 꼬리가 달라도 한 항목으로', by_title.get('Path Gate') == 1 and by_title.get('Before creating <경로>, present facts') == 2),
        ('N08', '입력 기록: /명령 흔적과 이름 언급을 나눔', '/명령' in facts('plugin:histp') and '이름이 나옴' not in facts('plugin:histp') and '이름이 나옴' in facts('mcp:mentioned')),
        ('N09', '답 막힘에 등록된 hook·명령 이름', 'plugin:sumr' in rxs[('answer_block', '한국어 답인지 확인')]['registered'] and rxs[('answer_block', '한국어 답인지 확인')]['command'] == '한국어 답인지 확인'),
        ('N10', '알려진 한계·읽은 파일을 결과에 밝힘', R['known_limits'] and R['read']['claude_json'].endswith('.claude.json')),
        ('R09', 'claude.ai에서 받은 플러그인(설치 기록 밖)도 실리는데 부른 기록 0이면 안 부른 것으로, 끄는 곳이 claude.ai라는 주의', kinds.get('plugin:syncp') == 'idle' and 'claude.ai에서 받은 플러그인' in notes('plugin:syncp')),
        ('R03', '끌 수 없는 것(앱 도구·꺼 둔 플러그인)은 처방 없음', 'mcp:ccd_app' in S['loaded'] and 'mcp:ccd_app' not in kinds and 'plugin:offp' not in kinds),
        ('R04', '기간 전에 쓴 것·입력 기록 흔적은 사실로 날짜와 함께', '2026-10-01' in facts('plugin:oldp') and '입력 기록' in facts('plugin:histp') and '입력 기록' in facts('mcp:mentioned')),
        ('R05', 'claude.ai 연결은 웹 사용을 모른다는 주의, 프로젝트 MCP는 그 사실', 'claude.ai 계정' in notes('mcp:claude_ai_Drive') and '프로젝트에만' in notes('mcp:projsrv')),
        ('R06', '모든 항목에 기록으로 알 수 없는 것(의존·관리자 설정·다른 기기) 주의', all(D.CAUTION in r['notes'] for r in rx if r['kind'] == 'idle')),
        ('R07', '순서: 막힘 → 답 막힘 → 부른 기록 없는 것(줄어드는 양 큰 순) → 프로그램 세션', [r['kind'] for r in rx] == sorted([r['kind'] for r in rx], key=['block', 'answer_block', 'idle', 'auto', 'outside_tools'].index) and next(r for r in rx if r['kind'] == 'idle')['source'] == 'plugin:plain'),
        # 실측
        ('M01', '끄는 설정: claude.ai 연결은 원래 이름, 플러그인은 설정의 전체 이름', {'deniedMcpServers': [{'serverName': 'claude.ai Canva'}]} in calls and {'enabledPlugins': {'plain@mkt': False}} in calls),
        ('M02', '실측: 기준 앞뒤 + 출처마다 2번, 0인 응답 건너뜀', calls[0] == {} and calls[-1] == {} and calls.count({'enabledPlugins': {'plain@mkt': False}}) == 2 and rxs[('idle', 'plugin:plain')]['saved'] == 3000 and rxs[('idle', 'plugin:plain')]['conf_saved'] == '실측'),
        ('M03', '흔들림(2%) 안의 차이는 "알 수 없음"과 이유', rxs[('idle', 'mcp:srv')]['saved'] is None and rxs[('idle', 'mcp:srv')]['measure_note'] == '흔들림보다 작은 차이'),
    ]
    PSx = {'per_source': {'plugin:mid': dict(chars=500), 'plugin:big': dict(chars=900), 'plugin:proj': dict(chars=5000), 'plugin:man': dict(chars=8000), '(접두 없음)': dict(chars=9999), 'mcp:x': dict(chars=0, tools=99)}}
    PLx = {'big': dict(ids=['big@m'], user_on=True, enabled_by=['/u/settings.json']), 'mid': dict(ids=['mid@m'], user_on=True, enabled_by=['/u/settings.json']),
           'proj': dict(ids=['proj@m'], user_on=False, enabled_by=['/p/.claude/settings.json']), 'man': dict(ids=['man@m'], user_on=True, enabled_by=[D.MANAGED[0]] if D.MANAGED else [])}
    tops = D.measure_top(dict(start_size=PSx), PLx)
    cases.append(('M08', '실측 대상(기준 Q3): 사용자 범위로 켠 플러그인 중 세션마다 목록 글자가 가장 큰 것 하나(프로젝트·관리자 범위·접두 없는 것 제외)',
                  tops == (['plugin:big'] if D.MANAGED else ['plugin:man'])))
    PSu = {'per_source': {'plugin:git': dict(chars=360), 'plugin:mid': dict(chars=9000)}}
    PLu = {n_: dict(ids=[n_ + '@m'], user_on=True, enabled_by=['/u/settings.json']) for n_ in ('git', 'mid')}
    cases.append(('M12', '잘 쓰는 작은 플러그인은 재지 않음(큰 것을 끈 뒤 엉뚱한 것을 재지 않게), 쓰더라도 크면 잼',
                  D.measure_top(dict(start_size=dict(per_source={'plugin:git': dict(chars=360)}), uses={'plugin:git': 9}), PLu) == [] and D.measure_top(dict(start_size=PSu, uses={'plugin:git': 9, 'plugin:mid': 3}), PLu) == ['plugin:mid']
                  and D.measure_top(dict(start_size=dict(per_source={'plugin:git': dict(chars=360)}), uses={}), PLu) == ['plugin:git']))
    U2 = lambda v: json.dumps({'type': 'assistant', 'message': {'usage': U(v)}})
    calls2, seq = [], iter([41000, 37000, 47000, 37100, 44000, 36900])
    def alt_runner(st):
        calls2.append(st)
        return U2(next(seq))
    MA = D.measure_alt(['plugin:plain'], {'plain': {'ids': ['plain@mkt']}}, {}, alt_runner, rounds=3)
    row = MA['rows'][0]
    cases.append(('M10', '번갈아 실측(기준 Q3·사람 결정): 지금 설정과 끈 설정을 번갈아 3번씩, 짝마다 줄어든 양의 범위·중앙값(흔들려도 범위로 보임)',
                  calls2 == [{}, {'enabledPlugins': {'plain@mkt': False}}] * 3 and MA['base_runs'] == [41000, 47000, 44000] and row['runs'] == [37000, 37100, 36900]
                  and row['range'] == [4000, 9900] and row['saved'] == 7100 and MA.get('mode') == 'alt'))
    calls3 = []
    D.measure_alt(['plugin:plain'], {'plain': {'ids': ['plain@mkt']}}, {}, lambda st: (calls3.append(st), U2(40000))[1])
    cases.append(('M12', '번갈아 실측의 기본 횟수는 3번씩(사람 결정) — 횟수를 주지 않고 부르는 실제 경로 그대로', len(calls3) == 6))
    seq2 = iter([41000, 0, 47000, 37100, 44000, 36900])
    MB = D.measure_alt(['plugin:plain'], {'plain': {'ids': ['plain@mkt']}}, {}, lambda st: U2(next(seq2)), rounds=3)
    seq3 = iter([41000, 42000, 47000, 47500, 44000, 44100])
    MC = D.measure_alt(['plugin:plain'], {'plain': {'ids': ['plain@mkt']}}, {}, lambda st: U2(next(seq3)), rounds=3)
    cases.append(('M11', '번갈아 실측: 실행 하나라도 실패하면 줄어든 양 없음(이유), 끈 쪽이 줄지 않으면 "줄지 않음"',
                  MB['rows'][0]['saved'] is None and '실패' in MB['rows'][0]['why'] and MC['rows'][0]['saved'] is None and MC['rows'][0]['why'] == '끈 설정에서 줄지 않음'))
    pl = {'plain': {'ids': ['plain@mkt']}}
    s1, s2, s3 = iter([10000, 7000, 7000, 11000]), iter([10000, 7000, 9000, 10000]), iter([10000, 10500, 10500, 10000])
    M1 = D.measure(['plugin:plain'], pl, {}, lambda st: U2(next(s1)))
    M2 = D.measure(['plugin:plain'], pl, {}, lambda st: U2(next(s2)))
    M3 = D.measure(['plugin:plain'], pl, {}, lambda st: U2(next(s3)))
    cases += [('M04', '기준이 흔들리면·끈 두 번이 다르면·음수면 줄어든 양을 내지 않음', M1['rows'][0]['saved'] is None and M2['rows'][0]['saved'] is None and M3['rows'][0]['saved'] is None)]
    cases += [('M09', '못 잰 이유는 실제 까닭대로: 기준 실행이 흔들림 / 끈 실행이 흔들림 / 흔들림보다 작은 차이(음수 포함)',
               M1['rows'][0]['why'] == '기준 실행 두 번이 2% 넘게 다름' and M2['rows'][0]['why'] == '끈 실행 두 번이 2% 넘게 다름' and M3['rows'][0]['why'] == '흔들림보다 작은 차이')]
    # 실제 claude 실행기: hook 끈 설정, 감싸는 앱 변수 제거, 임시 폴더 삭제, claude 없으면 빈 결과
    seen = {}
    real_run, real_which = D.subprocess.run, D.shutil.which

    def spy(cmd, **k):
        seen['cmd'], seen['env'], seen['cwd'] = cmd, k.get('env') or {}, k.get('cwd')
        return subprocess.CompletedProcess(cmd, 0, U2(5000), '')
    os.environ['ORCA_PANE_KEY'] = 'x'
    D.subprocess.run, D.shutil.which = spy, (lambda n: '/usr/bin/claude')
    try:
        out = D.claude_runner({'enabledPlugins': {'plain@mkt': False}})
    finally:
        D.subprocess.run, D.shutil.which = real_run, real_which
        os.environ.pop('ORCA_PANE_KEY', None)
    stj = json.loads(seen['cmd'][seen['cmd'].index('--settings') + 1])
    cases.append(('M05', '실측 실행: hook 모두 끔·기록 안 남김·감싸는 앱 변수 없음·임시 폴더 지움', stj.get('disableAllHooks') is True and stj['enabledPlugins'] == {'plain@mkt': False}
                  and '--no-session-persistence' in seen['cmd'] and 'ORCA_PANE_KEY' not in seen['env'] and not os.path.exists(seen['cwd']) and D.first_usage(out) == 5000))
    # 글만 보내고 답을 받는 실행은 MCP를 잇지 않는다(이으면 MCP가 켜는 앱의 창이 열린다). 실측은 MCP가 쓰는 양까지 재야 하므로 그대로 잇는다
    mcmd = seen['cmd']
    D.subprocess.run, D.shutil.which = spy, (lambda n: '/usr/bin/claude')
    try:
        D.review_runner('글')
    finally:
        D.subprocess.run, D.shutil.which = real_run, real_which
    cases.append(('M05b', 'AI 리뷰·분석 실행은 MCP를 하나도 잇지 않고, 실측 실행은 평소처럼 이음', '--strict-mcp-config' in seen['cmd'] and '--mcp-config' not in seen['cmd'] and '--strict-mcp-config' not in mcmd))
    called = []
    D.shutil.which, D.subprocess.run = (lambda n: None), (lambda *a, **k: called.append(a))
    os.environ['AD_CLAUDE'] = os.path.join(root, 'no-claude')   # 이 PC의 ~/.local/bin/claude를 찾지 않게
    try:
        cases.append(('M06', 'claude가 없으면 실행하지 않고 빈 결과', D.claude_runner({}) == '' and not called))
    finally:
        D.shutil.which, D.subprocess.run = real_which, real_run
        os.environ.pop('AD_CLAUDE', None)
    env = dict(os.environ, CLAUDE_CONFIG_DIR=C)
    o = os.path.join(root, 'out.json')
    p = subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'diagnose.py'), '--measure', '--until', UNTIL, '--out', o], capture_output=True, text=True, env=env)
    cases.append(('M07', '--measure만 주면 실행 계획만 보이고 동의(--yes) 전에는 실행하지 않음', '실측 계획' in p.stdout and '--yes' in p.stdout and not os.path.exists(o)))
    # 그 밖
    two = D.installed_plugins(os.path.join(C, 'plugins', 'installed_plugins.json'), st)['tool']
    only_root = tempfile.mkdtemp()
    def only_case(user, proj):      # 계정과 한 프로젝트의 설정을 다르게
        pj = os.path.join(only_root, 'shop'); inst = os.path.join(only_root, 'inst', 'gate')
        w(os.path.join(inst, 'hooks', 'gate.js'), 'console.error("사실부터 적어 주세요")')
        w(os.path.join(inst, 'hooks', 'hooks.json'), json.dumps({'hooks': {'PreToolUse': [{'matcher': '*', 'hooks': [{'type': 'command', 'command': 'node ${CLAUDE_PLUGIN_ROOT}/hooks/gate.js'}]}]}}))
        w(os.path.join(only_root, 'installed.json'), json.dumps({'plugins': {'gate@m': [{'scope': 'user', 'installPath': inst}]}}))
        w(os.path.join(only_root, 'settings.json'), json.dumps({'enabledPlugins': user}))
        w(os.path.join(pj, '.claude', 'settings.local.json'), json.dumps({'enabledPlugins': proj}))
        fs_ = [os.path.join(only_root, 'settings.json'), os.path.join(pj, '.claude', 'settings.local.json')]
        ps_ = D.installed_plugins(os.path.join(only_root, 'installed.json'), fs_)
        hs_, _ = D.registered_hooks(ps_, fs_, [pj])
        t_ = '사실부터 적어 주세요'
        return pj, ps_['gate'], D.text_found_in(t_, ps_, hs_, {}), D.off_plugins_with(t_, t_, ps_, {}), hs_
    pj_, o1, f1, g1, h1 = only_case({'gate@m': False}, {'gate@m': True})
    cases.append(('X20', '계정에서 끈 플러그인을 한 프로젝트가 다시 켬: 그 프로젝트 이름을 남기고, 지금 켜 둔 것으로 세지 않으며, 막힘은 끈 플러그인의 것(전제: 훅은 그 프로젝트에 등록돼 있음)',
                  bool(h1) and o1['enabled'] and o1.get('only') == [pj_] and not D.live(o1) and f1 == [] and g1 == ['gate']))
    _, o2, f2, g2, _ = only_case({'gate@m': True}, {'gate@m': True})
    _, o3, f3, g3, _ = only_case({}, {'gate@m': True})
    _, o4, _, g4, _ = only_case({'gate@m': False}, {'gate@m': False})
    cases.append(('X21', '계정에서 켰거나, 처음부터 프로젝트에만 켠 것은 켜 둔 것 그대로. 모두 끈 것은 꺼진 것', D.live(o2) and D.live(o3) and not o2['only'] and not o3['only'] and f2 and f3 and not g2 and not g3 and not D.live(o4) and not o4['only'] and g4 == ['gate']))
    cases.append(('X01', '이름이 같은 플러그인 둘: 끌 때 둘 다, 처방은 확인', D.off_settings('plugin:tool', {'tool': two}, {}) == {'enabledPlugins': {'tool@a': False, 'tool@b': False}}))
    try:
        D.scan(os.path.join(C, 'projects'), 30, '어제')
        bad_until = False
    except ValueError as ex:
        bad_until = '기준 시각' in str(ex)
    cases.append(('X02', '잘못된 기준 시각은 알아들을 수 있는 오류', bad_until))
    ts = [D.parse_ts(x) for x in ['2026-12-20T10:00:00.1Z', '2026-12-20T10:00:00.123456789Z', '2026-12-20T19:00:00+09:00', '2026-12-20T10:00:00']]
    cases.append(('X03', '시각 여러 꼴을 파이썬 판과 무관하게 같은 순간으로', all(t is not None for t in ts) and ts[2] == ts[3]))
    outs = []
    for seed in ('1', '2'):
        code = 'import json,sys;sys.path.insert(0,%r);import diagnose as D;print(json.dumps(D.run(%r,30,%r,settings=%r),sort_keys=True,ensure_ascii=False,default=str))' % (ROOT, C, UNTIL, st)
        outs.append(subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True, env=dict(os.environ, PYTHONHASHSEED=seed)).stdout)
    cases.append(('X04', '해시 순서가 달라도 같은 결과', bool(outs[0]) and outs[0] == outs[1]))
    only = os.path.join(root, 'only-sdk', 'projects')
    jl(os.path.join(only, '-u-x', 'a.jsonl'), [user(IN, '앱이 연 세션', entry='sdk-ts'), asst(IN, usage=U(100), entry='sdk-ts')])
    cases.append(('X05', '모든 세션이 프로그램 세션이면 "사람 세션을 구별 못 함" 표시', D.scan(only, 30, UNTIL)['all_program'] is True))
    mini = os.path.join(root, 'mini', '.claude')
    jl(os.path.join(mini, 'projects', '-u-m', 'm.jsonl'), [user(IN, '목록 없는 옛 기록'), asst(IN, usage=U(100))])
    w(os.path.join(mini, '.claude.json'), json.dumps({'mcpServers': {'insidesrv': {}}}))
    Rm = D.run(mini, 30, UNTIL)
    cases.append(('N11', '시작 목록 기록이 없으면 맨 위에 "알 수 없음" 알림, 부른 기록 없는 항목을 내지 않음', any('시작 목록' in h for h in Rm['notices']) and not any(r['kind'] == 'idle' for r in Rm['rx'])))
    cases.append(('N12', '설정 폴더 안의 .claude.json을 먼저 읽음(--config·CLAUDE_CONFIG_DIR)', Rm['read']['claude_json'] == os.path.join(mini, '.claude.json')))
    try:
        D.run(os.path.join(root, '없는폴더'), 30, UNTIL)
        nolog = False
    except ValueError as ex:
        nolog = '대화 기록이 없습니다' in str(ex)
    cases.append(('N13', '기록이 없는(틀린) 설정 폴더는 "문제 없음"이 아니라 오류', nolog))
    os.chmod(bad, 0o600)
    fails = 0
    for cid, desc, ok in cases:
        print(('통과' if ok else '실패'), cid, desc)
        fails += not ok
    if fails:
        print(json.dumps(dict(blocks=[(b[4], b[6], b[2]) for b in B], blk={k: (v['registered'], v['found_in']) for k, v in blk.items()},
                              uses=S['uses'], loaded=S['loaded'], sessions=S['sessions'], auto=S['auto_sessions'], starts=S['starts'],
                              kinds=kinds, notes={r['source']: (r['facts'], r['notes'][:-1]) for r in rx if r['kind'] == 'idle'}, calls=calls[:6], cov=S['coverage'],
                              answer=[(r['title'], r['found_in']) for r in rx if r['kind'] == 'answer_block']), ensure_ascii=False, indent=1, default=str))
    print(f'{len(cases) - fails}/{len(cases)} 통과')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
