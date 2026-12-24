#!/usr/bin/env python3
"""구조 절 정답 시험: 문서(지시 문서·skill·agent·명령·hook·MCP)가 어디에 몇 개 있는지, 사람 세션에 실제로 무엇이 실렸는지(기록)를
답을 아는 가짜 폴더로 확인한다. 함정: 숨은 휴지통 폴더, 설정 폴더가 홈 아래(.claude/CLAUDE.md로 다시 잡히면 안 됨), 조건부 규칙(paths),
하위 폴더 CLAUDE.md, 꺼 둔 플러그인, plugin.json의 다른 skill 폴더, 프로그램·하위 에이전트·기간 밖 세션, 다시 보낸 목록.
  python3 tests/run_structure.py   → 하나라도 틀리면 종료 코드 1"""
import json, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import diagnose as D

UNTIL = '2026-12-21T12:00:00Z'
IN = '2026-12-20T10:00:00.000Z'
OLD = '2026-10-01T10:00:00.000Z'
n = [0]


def w(p, s=''):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w', encoding='utf8').write(s)


def jl(p, rows):
    sid = os.path.splitext(os.path.basename(p))[0]
    w(p, '\n'.join(json.dumps(dict(r, sessionId=sid), ensure_ascii=False) for r in rows) + '\n')


def L(d, cwd, entry='cli', side=False):
    n[0] += 1
    return dict(d, uuid='u%d' % n[0], cwd=cwd, entrypoint=entry, isSidechain=side)


def user(ts, t, cwd, **k):
    return L({'type': 'user', 'timestamp': ts, 'message': {'role': 'user', 'content': t}}, cwd, **k)


def asst(ts, cwd, **k):
    return L({'type': 'assistant', 'timestamp': ts, 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': '답'}],
                                                                  'usage': {'input_tokens': 10}}}, cwd, **k)


def att(ts, a, cwd, **k):
    return L({'type': 'attachment', 'timestamp': ts, 'attachment': a}, cwd, **k)


def instr(ts, cwd, files, **k):
    return att(ts, {'type': 'instructions', 'files': [{'path': p, 'type': t, 'content': c} for p, t, c in files]}, cwd, **k)


def lists(ts, cwd, skills, agents, tools):
    return [att(ts, {'type': 'skill_listing', 'content': '\n'.join('- %s: 설명' % s for s in skills)}, cwd),
            att(ts, {'type': 'agent_listing_delta', 'addedTypes': agents}, cwd),
            att(ts, {'type': 'deferred_tools_delta', 'addedNames': tools}, cwd)]


def main():
    root = tempfile.mkdtemp(prefix='ad-struct-')
    H = os.path.join(root, 'home')
    C = os.path.join(H, '.claude')                     # 설정 폴더가 홈 아래: 걸어 올라가다 다시 잡으면 안 됨
    WORK = os.path.join(H, 'work')
    PROJ = os.path.join(WORK, 'proj')
    SUB = os.path.join(PROJ, 'sub')
    # 계정
    w(os.path.join(C, 'CLAUDE.md'), '계정 지시')
    w(os.path.join(C, 'rules', 'a.md'), '늘 실림')
    w(os.path.join(C, 'rules', 'deep', 'b.md'), '---\npaths:\n  - "src/**"\n---\n조건부')
    w(os.path.join(C, 'skills', 's1', 'SKILL.md'), '---\nname: s1\n---')
    w(os.path.join(C, 'skills', 'synced', 'bundle', 's2', 'SKILL.md'), '---\nname: s2\n---')
    w(os.path.join(C, 'skills', '.trash', 'x', 'SKILL.md'), '지운 것')
    w(os.path.join(C, 'agents', 'ag.md'), 'agent')
    w(os.path.join(C, 'commands', 'c.md'), '명령')
    w(os.path.join(C, 'commands', 'sub', 'd.md'), '명령2')
    w(os.path.join(C, 'projects', '-x', 'memory', 'MEMORY.md'), '- [a](a.md)')
    w(os.path.join(C, 'projects', '-x', 'memory', 'note.md'), '기억 하나')
    w(os.path.join(C, 'projects', '-y', 'memory', 'MEMORY.md'), '- [b](b.md)')
    hk = lambda *evs: json.dumps({'hooks': {e: [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'echo %s' % e}]}] for e in evs}})
    w(os.path.join(C, 'settings.json'), json.dumps(dict(json.loads(hk('PreToolUse', 'Stop')), enabledPlugins={'pl@m': True, 'off@m': False})))
    # 플러그인
    PL = os.path.join(C, 'plugins', 'cache', 'm', 'pl', '1')
    OFF = os.path.join(C, 'plugins', 'cache', 'm', 'off', '1')
    w(os.path.join(PL, '.claude-plugin', 'plugin.json'), json.dumps({'name': 'pl', 'description': '시험용 플러그인 설명', 'skills': './extra', 'mcpServers': {'pl2': {}}}))
    for s in ('a', 'b'):
        w(os.path.join(PL, 'skills', s, 'SKILL.md'), s)
    w(os.path.join(PL, 'extra', 'c', 'SKILL.md'), 'c')
    w(os.path.join(PL, 'agents', 'x.md'), 'x')
    w(os.path.join(PL, 'commands', 'y.md'), 'y')
    plh = json.loads(hk('PreToolUse', 'PostToolUse', 'SessionStart'))
    plh['hooks']['Stop'] = [{'hooks': [{'type': 'command', 'statusMessage': '플러그인 검사', 'command': 'echo plstop'}]}]   # 상태 글로 기록되는 Stop 훅
    w(os.path.join(PL, 'hooks', 'hooks.json'), json.dumps(plh))
    w(os.path.join(PL, '.mcp.json'), json.dumps({'mcpServers': {'plsrv': {}}}))
    w(os.path.join(OFF, 'skills', 'o', 'SKILL.md'), 'o')
    w(os.path.join(OFF, '.mcp.json'), json.dumps({'mcpServers': {'offsrv': {}}}))
    w(os.path.join(PL, 'skills', 'node_modules', 'z', 'SKILL.md'), '받아 온 꾸러미 안')
    w(os.path.join(C, 'plugins', 'installed_plugins.json'), json.dumps({'plugins': {'pl@m': [{'scope': 'user', 'installPath': PL}],
                                                                                   'off@m': [{'scope': 'user', 'installPath': OFF}]}}))
    SYN = os.path.join(C, 'plugins', 'synced', 'h1', 'p1')                       # claude.ai에서 받은 플러그인(안에 MCP 서버)
    w(os.path.join(SYN, '.claude-plugin', 'plugin.json'), json.dumps({'name': 'design'}))
    w(os.path.join(SYN, '.mcp.json'), json.dumps({'mcpServers': {'slack': {}, 'figma': {}}}))
    w(os.path.join(H, '.claude.json'), json.dumps({'mcpServers': {'usersrv': {}, 'user2': {}}, 'claudeAiMcpEverConnected': ['claude.ai Canva']}))
    BAD = os.path.join(C, 'plugins', 'synced', 'h2', 'badp')                       # 남이 만든 이상한 플러그인 파일: mcpServers가 리스트
    w(os.path.join(BAD, '.claude-plugin', 'plugin.json'), json.dumps({'name': 'badp', 'mcpServers': './m.json'}))
    w(os.path.join(BAD, 'm.json'), json.dumps({'mcpServers': ['x', 'y']}))
    # 프로젝트
    w(os.path.join(WORK, 'CLAUDE.md'), '상위 폴더 지시')
    w(os.path.join(PROJ, 'CLAUDE.md'), '프로젝트 지시')
    w(os.path.join(PROJ, 'CLAUDE.local.md'), '내 지시')
    w(os.path.join(SUB, 'CLAUDE.md'), '하위 폴더 지시')
    w(os.path.join(SUB, '.mcp.json'), json.dumps({'mcpServers': 5}))                  # 남이 만든 이상한 꼴: 멈추지 않음
    w(os.path.join(PROJ, '.claude', 'rules', 'r.md'), '프로젝트 규칙')
    w(os.path.join(PROJ, '.claude', 'skills', 'ps', 'SKILL.md'), 'ps')
    w(os.path.join(PROJ, '.claude', 'settings.json'), hk('PreToolUse'))
    w(os.path.join(PROJ, '.mcp.json'), json.dumps({'mcpServers': {'projsrv': {}}}))
    # 기록
    P = os.path.join(C, 'projects')
    MEM = os.path.join(C, 'projects', '-x', 'memory', 'MEMORY.md')
    A = [user(IN, '시작', PROJ), instr(IN, PROJ, [(os.path.join(PROJ, 'CLAUDE.md'), 'Project', 'x' * 50), (MEM, 'AutoMem', 'y' * 20)])]
    A += lists(IN, PROJ, ['s1', 'pl:a', 'pl:b'], ['pl:x', 'Explore'], ['mcp__usersrv__a', 'mcp__usersrv__b', 'mcp__plsrv__c', 'Monitor'])
    A += [att(IN, {'type': 'agent_listing_delta', 'addedTypes': ['gone']}, PROJ), att(IN, {'type': 'agent_listing_delta', 'removedTypes': ['gone']}, PROJ)]
    A += [L({'type': 'assistant', 'timestamp': IN, 'message': {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': 'pu1', 'name': 'Skill', 'input': {'skill': 'pl:a'}},
                                                                                       {'type': 'tool_use', 'id': 'pu2', 'name': 'mcp__plugin_pl_plsrv__x', 'input': {}}]}}, PROJ)]   # pl을 두 번 부름
    A += [asst(IN, PROJ), instr(IN, PROJ, [(os.path.join(PROJ, '.aif', 'CLAUDE.md'), 'Project', 'z' * 30)]),   # 세션 중 하위 폴더 문서
          instr(IN, PROJ, [(os.path.join(PROJ, 'CLAUDE.md'), 'Project', 'x' * 50)])]                            # 압축 뒤 다시 실림(한 번만 셈)
    A += lists(IN, PROJ, ['s1', 'pl:a', 'pl:b'], ['pl:x'], ['mcp__usersrv__a'])                                 # 다시 보낸 목록(같은 이름)
    A += [instr(IN, PROJ, [(os.path.join(PROJ, 'side.md'), 'Project', 'q' * 9)], side=True)]                   # 하위 에이전트: 세지 않음
    jl(os.path.join(P, '-proj', 'a.jsonl'), A)
    jl(os.path.join(P, '-sub', 'b.jsonl'), [user(IN, '두 번째', SUB), instr(IN, SUB, [(os.path.join(PROJ, 'CLAUDE.md'), 'Project', 'x' * 40)])]
       + lists(IN, SUB, ['s1'], [], ['Monitor', 'mcp__x__y']) + [att(IN, {'type': 'skill_listing', 'content': '- s1: 긴 설명'}, SUB), asst(IN, SUB)])
    jl(os.path.join(P, '-prog', 'c.jsonl'), [user(IN, '자동', PROJ, entry='sdk-ts'), instr(IN, PROJ, [(os.path.join(PROJ, 'prog.md'), 'Project', 'p')], entry='sdk-ts'),
                                            asst(IN, PROJ, entry='sdk-ts')])
    jl(os.path.join(P, '-old', 'd.jsonl'), [user(OLD, '옛', PROJ), instr(OLD, PROJ, [(os.path.join(PROJ, 'old.md'), 'Project', 'o')]), asst(OLD, PROJ)])
    jl(os.path.join(P, '-none', 'e.jsonl'), [user(IN, '지시 기록 없음', WORK), asst(IN, WORK)])
    jl(os.path.join(P, '-home', 'f.jsonl'), [user(IN, '홈에서 연 세션: 홈의 .claude가 곧 설정 폴더', H), asst(IN, H)])

    PROJ3 = os.path.join(WORK, 'proj3')
    SCR = os.path.join(PROJ3, 'hooks', 'guard.py')
    w(SCR, 'print(1)')
    w(os.path.join(PROJ3, 'CLAUDE.md'), '프로그램만 여는 폴더의 지시 문서입니다')          # 사람 세션이 연 적 없는 폴더(A6)
    w(os.path.join(PROJ3, '.claude', 'settings.json'), json.dumps({'hooks': {'Stop': [{'hooks': [{'type': 'command', 'statusMessage': '가드', 'command': '/bin/sh -c "python3 ' + SCR + '"'}]}]}}))
    jl(os.path.join(P, '-p3', 'p.jsonl'), [user(IN, '자동 실행', PROJ3, entry='sdk-ts'), asst(IN, PROJ3, entry='sdk-ts'),
                                          L({'type': 'system', 'subtype': 'stop_hook_summary', 'timestamp': IN, 'hookInfos': [{'command': '가드', 'durationMs': 7}]}, PROJ3, entry='sdk-ts')])
    # 훅 실행 기록(프로그램 세션이라 사람 세션 수에는 안 듦): 실행 횟수·걸린 시간·Claude에게 보인 글·막은 횟수. 기간 밖·복사본은 세지 않고, Stop은 요약 줄로만(같은 실행이 두 번 적힘)
    hsucc = lambda ev, cmd, ms, out='', ts=IN: att(ts, {'type': 'hook_success', 'hookEvent': ev, 'hookName': ev, 'command': cmd, 'durationMs': ms, 'content': out, 'exitCode': 0}, PROJ)
    STOPSUM = L({'type': 'system', 'subtype': 'stop_hook_summary', 'timestamp': IN, 'hookInfos': [{'command': 'echo Stop', 'durationMs': 50}]}, PROJ)
    K = [user(IN, '훅 기록', PROJ, entry='sdk-ts'), asst(IN, PROJ, entry='sdk-ts'), hsucc('SessionStart', 'echo SessionStart', 100, 'hello'), hsucc('SessionStart', 'echo SessionStart', 100, 'hello'),
         hsucc('SessionStart', 'echo SessionStart', 100, 'hello', ts=OLD), hsucc('PreToolUse', 'echo PreToolUse', 30), hsucc('Stop', 'echo Stop', 50), STOPSUM,
         L({'type': 'system', 'subtype': 'stop_hook_summary', 'timestamp': OLD, 'hookInfos': [{'command': 'echo Stop', 'durationMs': 50}]}, PROJ),
         att(IN, {'type': 'hook_blocking_error', 'hookEvent': 'Stop', 'blockingError': {'command': 'echo Stop', 'blockingError': '다시 써라'}}, PROJ),
         att(IN, {'type': 'async_hook_response', 'hookName': 'PreToolUse:Bash', 'hookEvent': 'PreToolUse', 'stdout': ''}, PROJ),
         L({'type': 'system', 'subtype': 'stop_hook_summary', 'timestamp': IN, 'hookInfos': [{'command': '플러그인 검사', 'durationMs': 3}]}, PROJ),
         hsucc('Stop', 'echo plstop', 3)]                                                                   # 같은 실행이 hook_success로도 적힘(세지 않음)
    K += [att(IN, {'type': 'hook_success', 'hookEvent': 'PreToolUse', 'command': 'echo PreToolUse', 'durationMs': 30, 'content': ''}, WORK),   # 프로젝트(PROJ) 밖에서 돈 실행
          att(IN, {'type': 'hook_success', 'hookEvent': 'PreToolUse', 'command': 'echo old-version', 'durationMs': 5, 'content': ''}, PROJ)]   # 지금 설정에 없는 옛 명령
    OLDSUM = {'type': 'system', 'subtype': 'stop_hook_summary', 'timestamp': IN, 'cwd': PROJ, 'hookInfos': [{'command': '플러그인 검사', 'durationMs': 4}]}   # uuid 없는 옛 꼴
    K.append(OLDSUM)
    jl(os.path.join(P, '-hk', 'k.jsonl'), K)
    jl(os.path.join(P, '-hk', 'k2.jsonl'), [user(IN, '이어 연 세션', PROJ, entry='sdk-ts')] + K[1:4] + [STOPSUM, K[9], OLDSUM])    # 이어 연 세션의 복사본(답 다시 쓰기 줄·uuid 없는 요약 줄 포함)
    # 누가 만들었나: 기간 밖(옛) 기록도 본다. 막힌 쓰기는 세지 않고, 복사본은 한 번, 하위 에이전트 쓰기도 AI
    def tu(i, name, inp, ts=OLD, cwd=PROJ, side=False):
        return L({'type': 'assistant', 'timestamp': ts, 'message': {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': i, 'name': name, 'input': inp}]}}, cwd, side=side)

    def tr(i, text, err=False, ts=OLD, cwd=PROJ, side=False):
        return L({'type': 'user', 'timestamp': ts, 'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': i, 'content': text, 'is_error': err}]}}, cwd, side=side)
    RR = os.path.join(PROJ, '.claude', 'rules', 'r.md')
    G = [user(OLD, '규칙 파일 만들어 줘', PROJ), tu('w1', 'Write', {'file_path': RR, 'content': 'x'}), tr('w1', 'File created successfully at: ' + RR),
         tu('w2', 'Edit', {'file_path': os.path.join(PROJ, 'CLAUDE.md'), 'old_string': 'a', 'new_string': 'b'}), tr('w2', 'The file has been updated successfully.'),
         tu('w3', 'Write', {'file_path': os.path.join(PROJ, 'CLAUDE.local.md'), 'content': 'x'}), tr('w3', 'PreToolUse:Write hook error: 막음', err=True),
         user(OLD, '설정에 훅 넣어 줘', PROJ),
         L({'type': 'user', 'timestamp': OLD, 'message': {'role': 'user', 'content': '옆 갈래의 글(사람 요청 아님)'}}, PROJ, side=True),
         tu('w4', 'Edit', {'file_path': os.path.join(C, 'settings.json'), 'old_string': '{', 'new_string': '"command": "echo Stop"'}), tr('w4', 'The file has been updated successfully.'),
         tu('w7', 'Write', {'file_path': SCR, 'content': 'print(1)'}), tr('w7', 'File created successfully'),
         tu('b1', 'Bash', {'command': "cat > %s/CLAUDE.md <<'E'\n계정 지시\nE" % C}), tr('b1', ''),
         tu('b2', 'Bash', {'command': 'cat %s 2>/dev/null; ls >&2' % os.path.join(C, 'rules', 'a.md')}), tr('b2', '늘 실림'),
         tu('b3', 'Bash', {'command': 'echo x >> %s' % os.path.join(C, 'agents', 'ag.md')}), tr('b3', 'Permission denied', err=True),
         tu('b4', 'Bash', {'command': "python3 - <<'E'\nimport json;p='$HOME/.claude/settings.json';d=json.load(open(p));d['hooks']['PreToolUse']=[{'hooks':[{'command':'echo PreToolUse'}]}];json.dump(d,open(p,'w'))\nE"}), tr('b4', ''),
         tu('b6', 'Bash', {'command': "grep x %s > /tmp/o; python3 - <<'E'\nfor p in ['%s']:\n    print(open(p).read())\nq='%s'\nprint(open(q).read())\nopen('/tmp/r','w').write('x')\nE" % (os.path.join(C, 'rules', 'a.md'), os.path.join(C, 'rules', 'a.md'), os.path.join(C, 'rules', 'a.md'))}), tr('b6', ''),
         tu('b7', 'Bash', {'command': 'cp /tmp/x %s && ls' % os.path.join(C, 'commands', 'sub', 'd.md')}), tr('b7', ''),
         tu('b8', 'Bash', {'command': "B=$HOME/.claude/rules/deep/b.md; cp $B $B.bak && sed 's/a/b/' $B > $B.tmp && mv $B.tmp $B"}), tr('b8', ''),
         tu('b9', 'Bash', {'command': "K=~/.claude/skills/s1/SKILL.md; cp $K /tmp/k.bak; cat $K > /tmp/o"}), tr('b9', ''),
         tu('b5', 'Bash', {'command': 'sed -i "" s/a/b/ ~/.claude/commands/c.md'}), tr('b5', ''),
         tu('w5', 'Write', {'file_path': os.path.join(C, 'rules', 'a.md'), 'content': 'x'}), tr('w5', 'File created successfully at: a.md'),
         L({'type': 'assistant', 'timestamp': OLD, 'message': {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': ['이상한', 'id'], 'name': 'Write', 'input': {'file_path': 7}}]}}, PROJ),
         L({'type': 'user', 'timestamp': OLD, 'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': {'x': 1}, 'content': 3}]}}, PROJ),
         tu('w9', 'MultiEdit', {'file_path': os.path.join(PROJ, 'x.md'), 'edits': 5}), tr('w9', 'ok')]   # 이상한 꼴 줄: 멈추지 않음
    jl(os.path.join(P, '-g', 'g.jsonl'), G)
    # 막힘·답 다시 쓰기 기록 꼴(직접 세어 보기가 진단서와 같은 숫자를 내야 함): 경로가 든 막힘 글, "denied this tool" 꼴, 시간대 없는 시각,
    # 긴 훅 명령의 답 다시 쓰기, 이어 연 세션의 복사본. 프로그램 세션이라 사람 세션 수에는 안 듦
    LONG = 'python3 /very/long/path/to/some/hooks/directory/that/is/long/check-answer-language.py --strict'
    BK = [user(IN, '막힘 기록', PROJ, entry='sdk-ts'),
          tu('bk1', 'Bash', {'command': 'ls'}, ts=IN), tr('bk1', 'PreToolUse:Bash hook error: Before creating /w/f0.py, present facts. 더', err=True, ts=IN),
          tu('bk2', 'Write', {'file_path': '/w/f1.py'}, ts=IN), tr('bk2', 'PreToolUse:Write hook error: Before creating /w/f1.py, present facts.', err=True, ts=IN),
          tu('bk3', 'Bash', {'command': 'rm -rf x'}, ts=IN), tr('bk3', 'Hook PreToolUse:Bash denied this tool: 위험한 명령', err=True, ts=IN),
          tr('bk3', 'Hook PreToolUse:Bash denied this tool: 위험한 명령', err=True, ts=IN),                   # 같은 도구 호출 결과가 다른 줄로 다시 적힘(한 번)
          tu('bk4', 'Bash', {'command': 'ls'}, ts='2026-12-20T11:00:00'), tr('bk4', 'PreToolUse:Bash hook error: Before creating /w/f2.py, present facts.', err=True, ts='2026-12-20T11:00:00'),
          att(IN, {'type': 'hook_blocking_error', 'hookEvent': 'Stop', 'blockingError': {'command': LONG, 'blockingError': '한국어로'}}, PROJ),
          att(IN, {'type': 'hook_blocking_error', 'hookEvent': 'Stop', 'blockingError': {'command': LONG, 'blockingError': '한국어로'}}, PROJ),
          asst(IN, PROJ, entry='sdk-ts')]
    jl(os.path.join(P, '-bk', 'bk.jsonl'), BK)
    jl(os.path.join(P, '-bk', 'bk2.jsonl'), [user(IN, '이어 연 막힘 세션', PROJ, entry='sdk-ts')] + BK[1:3] + BK[9:10])          # 복사본
    jl(os.path.join(P, '-g', 'h.jsonl'), G[:3])                                          # 이어 연 세션의 복사본
    jl(os.path.join(P, '-g', 'a0.jsonl'), G[1:3])                                        # 요청 줄 없이 먼저 읽히는 복사본
    jl(os.path.join(P, '-g', 'g', 'subagents', 'agent-1.jsonl'), [user(OLD, '하위 작업', PROJ, side=True),
       tu('w6', 'Write', {'file_path': os.path.join(C, 'agents', 'ag.md'), 'content': 'x'}, side=True), tr('w6', 'File created successfully', side=True)])
    genv = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@e', GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@e', GIT_AUTHOR_DATE='2026-11-02T00:00:00', GIT_COMMITTER_DATE='2026-11-02T00:00:00')
    g = lambda *a: subprocess.run(['git', '-C', PROJ] + list(a), env=genv, capture_output=True, check=True)
    g('init', '-q')
    g('add', 'CLAUDE.md')
    g('commit', '-q', '-m', '지시 추가\n\nCo-Authored-By: Claude <noreply@anthropic.com>')
    g('add', 'CLAUDE.local.md')
    g('commit', '-q', '-m', '내 지시')
    open(os.path.join(PROJ, 'CLAUDE.md'), 'a').write('더함')
    genv.update(GIT_AUTHOR_DATE='2026-11-05T00:00:00', GIT_COMMITTER_DATE='2026-11-05T00:00:00')
    g('commit', '-q', '-am', '고침')
    ga = lambda *a: subprocess.run(['git', '-C', C] + list(a), env=genv, capture_output=True, check=True)
    ga('init', '-q')
    ga('add', 'skills/s1/SKILL.md')
    ga('commit', '-q', '-m', '계정 skill')

    old_home = os.environ.get('HOME')
    os.environ['HOME'] = H
    try:
        R = D.run(C, 30, UNTIL, claude_json=os.path.join(H, '.claude.json'))
    finally:
        os.environ['HOME'] = old_home
    if os.environ.get('AD_DUMP'):                  # 진단서 시험(run_report.py)이 이 가짜 PC의 결과를 쓴다
        json.dump(dict(R, _paths=dict(H=H, C=C, PROJ=PROJ, PL=PL)), open(os.environ['AD_DUMP'], 'w', encoding='utf8'), ensure_ascii=False, default=str)
    S = R['scan']
    T = R['structure']
    cases = []
    sd = S['start_docs']
    cases.append(('S01', '사람 세션에 실린 지시 문서: 경로별 세션 수(압축 뒤 다시 실려도 한 번)', sd.get(os.path.join(PROJ, 'CLAUDE.md'), {}).get('sessions') == 2))
    cases.append(('S02', '기억 색인·세션 중 실린 하위 문서도 실린 것으로, 종류 그대로', sd.get(MEM, {}).get('type') == 'AutoMem' and sd.get(os.path.join(PROJ, '.aif', 'CLAUDE.md'), {}).get('sessions') == 1))
    cases.append(('S03', '하위 에이전트·프로그램 세션·기간 밖 세션의 문서는 세지 않음', not any(k.endswith(('side.md', 'prog.md', 'old.md')) for k in sd)))
    cases.append(('S04', '실린 글자 수는 기록의 내용 길이(세션마다 다르면 큰 쪽)', sd.get(os.path.join(PROJ, 'CLAUDE.md'), {}).get('chars') == 50))
    z = S['start_size']
    cases.append(('S05', '지시 문서 기록이 있는 사람 세션 수와 없는 세션 구분', z['doc_sessions'] == 2 and S['sessions'] == 4))
    cases.append(('S06', '세션당 지시 문서 수·글자 수 중앙값(3개·100자, 1개·40자)', z['docs_median'] == 2 and z['doc_chars_median'] == 70))
    cases.append(('S07', '세션당 skill·agent·도구 이름 수 중앙값(다시 보낸 목록은 한 번, 목록에서 뺀 것은 뺌)', (z['skills_median'], z['agents_median'], z['tools_median']) == (2, 1, 3) and z['list_sessions'] == 2))
    cases.append(('S08', '폴더별 사람 세션 수', S['cwd_sessions'] == {PROJ: 1, SUB: 1, WORK: 1, H: 1}))
    ps = z['per_source']
    cases.append(('S09', '플러그인별로 Claude 목록에 실제로 뜬 skill·명령·agent 수(실렸을 때 중앙값), 접두 없는 것은 따로',
                  ps.get('plugin:pl') == {'skills': 2, 'agents': 1, 'chars': 22, 'tools': 0, 'sessions': 1, 'chars_all': 11} and ps.get('(접두 없음)', {}).get('skills') == 1 and ps.get('(접두 없음)', {}).get('sessions') == 2))
    pss = ps.get('plugin:pl') or {}
    cases.append(('S11', '출처별 목록 글자의 "모든 목록 세션 기준" 중앙값(안 실린 세션은 0) — 결론 비율의 분자와 분모를 같은 세션 묶음으로',
                  pss.get('chars_all') == 11 and z['list_sessions'] == 2))
    cases.append(('S10', '출처별 목록 글자 수(줄 길이+줄바꿈, 실렸을 때 중앙값: 9·11 → 10 — 한 세션에 두 번 실리면 마지막 목록 하나, 사람 결정 2026-12-24)와 MCP 서버별 도구 이름 수(mcp__ 아닌 도구는 빼고)',
                  ps.get('(접두 없음)', {}).get('chars') == 10 and {k for k in ps if k.startswith('mcp:')} == {'mcp:usersrv', 'mcp:plsrv', 'mcp:x'} and (ps.get('mcp:usersrv') or {}).get('tools') == 2 and (ps.get('mcp:plsrv') or {}).get('tools') == 1
                  and (ps.get('mcp:x') or {}).get('tools') == 1 and (ps.get('mcp:usersrv') or {}).get('sessions') == 1))
    acc = T['account']
    cases.append(('T01', '계정: 늘 실리는 지시 문서 2, 조건부(paths) 1', len(acc['kinds'].get('지시 문서', [])) == 2 and len(acc['kinds'].get('조건부 지시 문서', [])) == 1))
    cases.append(('T02', '계정: skill 2(숨은 휴지통 제외, claude.ai에서 받은 것 포함), agent 1, 명령 2(하위 폴더 포함)',
                  (len(acc['kinds'].get('skill', [])), len(acc['kinds'].get('agent', [])), len(acc['kinds'].get('명령', []))) == (2, 1, 2)))
    cases.append(('T03', '계정: 설정 hook 2(홈에서 연 세션이 있어도 두 번 세지 않음), 기억 색인 2·기억 파일 1', acc['hooks'] == 2 and len(R['read']['settings']) == len(set(R['read']['settings'])) and acc['memory_index'] == 2 and acc['memory_files'] == 1))
    pj = {p['cwd']: p for p in T['projects']}
    cases.append(('T04', '프로젝트: 그 폴더와 상위 폴더의 CLAUDE.md·CLAUDE.local.md(설정 폴더의 것은 계정으로만)',
                  sorted(pj[PROJ]['chain']) == sorted([os.path.join(PROJ, 'CLAUDE.md'), os.path.join(PROJ, 'CLAUDE.local.md'), os.path.join(WORK, 'CLAUDE.md')])))
    cases.append(('T05', '하위 폴더에서 연 세션은 그 폴더 CLAUDE.md까지, 위쪽 .claude 폴더의 규칙·skill도', os.path.join(SUB, 'CLAUDE.md') in pj[SUB]['chain']
                  and len(pj[SUB]['chain']) == 4 and len(pj[SUB]['kinds'].get('skill', [])) == 1))
    cases.append(('T06', '프로젝트: 규칙 1·skill 1·hook 1·MCP 1, 세션 수', len(pj[PROJ]['kinds'].get('지시 문서', [])) == 1 and len(pj[PROJ]['kinds'].get('skill', [])) == 1
                  and pj[PROJ]['hooks'] == 1 and pj[PROJ]['mcp'] == 1 and pj[PROJ]['sessions'] == 1))
    pl = {p['name']: p for p in T['plugins']}
    cases.append(('T07', '켠 플러그인: skill 3(plugin.json의 다른 폴더 포함, node_modules 제외)·agent 1·명령 1·hook 4·MCP 2(.mcp.json·plugin.json)',
                  pl['pl']['on'] and (pl['pl']['kinds'].get('skill'), pl['pl']['kinds'].get('agent'), pl['pl']['kinds'].get('명령'), pl['pl']['hooks'], pl['pl']['mcp']) == (3, 1, 1, 4, 2)))
    cases.append(('T08', '꺼 둔 플러그인은 꺼짐으로 표시하고 합계에서 뺌', pl['off']['on'] is False and pl['off']['kinds'].get('skill') == 1))
    tot = T['totals']
    cases.append(('T09', '합계(켠 것만, 같은 파일은 한 번): 지시 문서 2+5, skill 2+1+3, hook 2+1+4, MCP 사용자 2·프로젝트 1·켠 플러그인 2',
                  tot.get('지시 문서') == 7 and tot.get('skill') == 6 and tot.get('hook') == 7 and T['mcp'] == {'user': 2, 'project': 1, 'plugin': 2, 'claude_ai': 1}))
    F = T['files']
    t = lambda p: F.get(p, {}).get('ai') or {}
    cases.append(('O01', 'AI가 새로 만든 기록: 날짜·직전 사람 요청, 복사본은 한 번', t(RR).get('created') == 1 and t(RR).get('first') == '2026-10-01' and t(RR).get('prompt') == '규칙 파일 만들어 줘'))
    cases.append(('O02', 'AI가 고친 기록과 만든 기록을 나눔', t(os.path.join(PROJ, 'CLAUDE.md')).get('edited') == 1 and not t(os.path.join(PROJ, 'CLAUDE.md')).get('created')))
    cases.append(('O03', '훅이 막은 쓰기는 AI 기록이 아님', not t(os.path.join(PROJ, 'CLAUDE.local.md'))))
    cases.append(('O04', '하위 에이전트가 만든 것도 AI 기록(하위 에이전트 표시)', t(os.path.join(C, 'agents', 'ag.md')).get('created') == 1 and t(os.path.join(C, 'agents', 'ag.md')).get('sub') == 1 and t(os.path.join(C, 'agents', 'ag.md')).get('prompt') is None))
    cases.append(('O05', '기록 없는 파일은 AI 기록 없음, 계정 파일도 목록에', os.path.join(C, 'skills', 's1', 'SKILL.md') in F and not t(os.path.join(C, 'skills', 's1', 'SKILL.md'))))
    gi = lambda p: F.get(p, {}).get('git') or {}
    cases.append(('O06', 'git: 처음·마지막 커밋 날짜·횟수·Claude 공동 작성 표시(계정 폴더가 저장소여도)', (gi(os.path.join(PROJ, 'CLAUDE.md')).get('first'), gi(os.path.join(PROJ, 'CLAUDE.md')).get('last'), gi(os.path.join(PROJ, 'CLAUDE.md')).get('commits'), gi(os.path.join(PROJ, 'CLAUDE.md')).get('claude')) == ('2026-11-02', '2026-11-05', 2, 1)
                  and gi(os.path.join(PROJ, 'CLAUDE.local.md')).get('claude') == 0 and gi(RR).get('tracked') is False and gi(os.path.join(C, 'skills', 's1', 'SKILL.md')).get('tracked') is True and gi(os.path.join(C, 'CLAUDE.md')).get('tracked') is False))
    hl = {(h['file'], h['command']): h for h in T['hook_list']}
    hs = hl.get((os.path.join(C, 'settings.json'), 'echo Stop')) or {}
    hp = hl.get((os.path.join(C, 'settings.json'), 'echo PreToolUse')) or {}
    cases.append(('O07', '훅 목록: 때·대상·명령, 설정 파일에 AI가 그 명령을 넣은 기록(날짜·요청)', hs.get('event') == 'Stop' and (hs.get('ai') or {}).get('first') == '2026-10-01'
                  and (hs.get('ai') or {}).get('prompt') == '설정에 훅 넣어 줘' and not hp.get('ai')))
    p3 = [p for p in T['projects'] if p['cwd'] == PROJ3]
    cases.append(('O09', '프로그램 세션만 연 폴더도 따로 표시(훅 1), 사람 세션 합계에는 넣지 않음', len(p3) == 1 and p3[0]['program_only'] and p3[0]['hooks'] == 1
                  and not any(p['program_only'] for p in T['projects'] if p['cwd'] != PROJ3)))
    h3 = [h for h in T['hook_list'] if h['file'] == os.path.join(PROJ3, '.claude', 'settings.json')]
    cases.append(('O10', '훅이 실행하는 스크립트 파일과 그 파일을 AI가 만든 기록', len(h3) == 1 and [(x['path'], (x['ai'] or {}).get('created')) for x in h3[0]['scripts']] == [(SCR, 1)]))
    sh = lambda p: F.get(p, {}).get('shell') or {}
    cases.append(('O11', '셸 명령으로 쓴 흔적은 따로(>·sed -i·cp 대상·파이썬 open w·셸 변수에 담은 경로, 절대 경로·~·$HOME 꼴), 경로를 읽기만 하고 다른 곳에 쓴 명령·실패한 명령은 아님',
                  sh(os.path.join(C, 'CLAUDE.md')).get('count') == 1 and sh(os.path.join(C, 'CLAUDE.md')).get('prompt') == '설정에 훅 넣어 줘'
                  and sh(os.path.join(C, 'commands', 'c.md')).get('count') == 1 and sh(os.path.join(C, 'commands', 'sub', 'd.md')).get('count') == 1 and not sh(os.path.join(C, 'rules', 'a.md')) and not sh(os.path.join(C, 'agents', 'ag.md'))
                  and not t(os.path.join(C, 'CLAUDE.md')) and sh(os.path.join(C, 'rules', 'deep', 'b.md')).get('count') == 1 and not sh(os.path.join(C, 'skills', 's1', 'SKILL.md'))))
    cases.append(('O12', '훅을 셸 명령으로 넣은 흔적(설정 파일 이름과 그 훅 명령이 한 명령에)', (hp.get('shell') or {}).get('first') == '2026-10-01' and not hs.get('shell')))
    run = lambda f, cmd: ({(h['file'], h['command']): h for h in T['hook_list']}.get((f, cmd)) or {}).get('runs') or {}
    PLH = os.path.join(PL, 'hooks', 'hooks.json')
    r1 = run(PLH, 'echo SessionStart')
    cases.append(('H01', '훅 실행 기록: 기간 안 실행 횟수·걸린 시간 합·Claude에게 보인 글자(기간 밖·복사본 제외)', (r1.get('runs'), r1.get('ms'), r1.get('out_chars')) == (2, 200, 10)))
    r2 = run(os.path.join(C, 'settings.json'), 'echo Stop')
    cases.append(('H02', 'Stop 훅은 요약 줄로 한 번만(같은 실행의 다른 줄·복사본·기간 밖 제외), 답을 다시 쓰게 한 횟수', (r2.get('runs'), r2.get('ms'), r2.get('blocked')) == (1, 50, 1)))
    r3 = run(os.path.join(PROJ3, '.claude', 'settings.json'), '/bin/sh -c "python3 ' + SCR + '"')
    cases.append(('H03', '상태 글(statusMessage)로 적힌 실행도 그 훅으로, 프로그램 세션의 실행도 셈', (r3.get('runs'), r3.get('ms')) == (1, 7)))
    r4 = run(os.path.join(C, 'settings.json'), 'echo PreToolUse')
    cases.append(('H04', '같은 명령이 여러 곳에 등록되면 어느 것인지 모름(겹친 수 표시), 기록 없는 훅은 0번, 명령 없이 적힌 비동기 실행은 때별로 따로',
                  (r4.get('runs'), r4.get('shared')) == (2, 3) and run(PLH, 'echo PostToolUse').get('runs') == 0 and S.get('hook_async') == {'PreToolUse': 1}))
    ml = {(m['name'], m['scope'], m.get('plugin')): m['on'] for m in T.get('mcp_list') or []}
    cases.append(('T10', 'MCP 서버 목록: 이름·범위(사용자·프로젝트·플러그인)·켬 여부, 꺼 둔 플러그인의 서버는 꺼짐, claude.ai에서 받은 플러그인의 서버도(받은 것 표시)',
                  ml == {('usersrv', 'user', None): True, ('user2', 'user', None): True, ('projsrv', 'project', None): True,
                         ('plsrv', 'plugin', 'pl'): True, ('pl2', 'plugin', 'pl'): True, ('offsrv', 'plugin', 'off'): False,
                         ('slack', 'plugin', 'design'): True, ('figma', 'plugin', 'design'): True, ('claude.ai Canva', 'user', None): True}
                  and all(m.get('synced') for m in T['mcp_list'] if m.get('plugin') == 'design') and not any(m.get('synced') for m in T['mcp_list'] if m.get('plugin') == 'pl')))
    cases.append(('H05', '사용 기록마다 센 열쇠(도구 호출 id)를 남김 — 직접 세어 보기에 씀', S.get('use_keys', {}).get('plugin:pl') == ['pu1', 'pu2']))
    cases.append(('H06', '부른 기록을 무엇을 불렀는지로도 나눠 남김(skill 이름·MCP 도구 이름) — 쓰는 플러그인의 "검토"에 씀', (S.get('use_items') or {}).get('plugin:pl') == {'pl:a': 1, 'mcp__plugin_pl_plsrv__x': 1}))
    bk = {tuple(x.get('key') or []): x['count'] for x in R['rx'] if x['kind'] == 'block'}
    cases.append(('H12', '막힘 묶음마다 열쇠(때·제목·명령) — 경로가 든 글은 한 묶음(시간대 없는 시각 포함 3), denied 꼴 따로, 복사본 한 번',
                  bk.get(('PreToolUse', 'Before creating <경로>, present facts', '')) == 3 and bk.get(('PreToolUse', '위험한 명령', '')) == 1))
    rp = run(os.path.join(PROJ, '.claude', 'settings.json'), 'echo PreToolUse')
    cases.append(('H09', '프로젝트 설정의 훅은 그 폴더에서 돈 실행만(밖에서 돈 같은 명령은 계정·플러그인 훅 쪽에만)', rp.get('runs') == 1))
    cases.append(('H10', '지금 설정에 없는 옛 명령의 실행은 어느 훅인지 모르므로 때별로 따로', T.get('hook_unmatched') == {'PreToolUse': 1}))
    pst = next((h['runs']['runs'] for h in T['hook_list'] if h['plugin'] == 'pl' and h['event'] == 'Stop'), None)
    cases.append(('H07', 'uuid 없는 옛 꼴 요약 줄이 이어 연 세션에 복사돼 있어도 한 번(상태 글 Stop 훅 실행 2 = uuid 줄 1 + 옛 꼴 1)', pst == 2))
    dm = {d['path']: d for d in R['content']['docs']}
    cases.append(('H11', '이 기간 실린 기록이 없는 기억 색인은 "매번 실림"이 아님(실린 것은 그대로)', dm.get(os.path.join(C, 'projects', '-y', 'memory', 'MEMORY.md'), {}).get('load') == 'not_loaded'
                  and dm.get(MEM, {}).get('load') == 'always'))
    cases.append(('H08', '프로그램만 연 폴더의 문서는 구조에는 있되 내 문서 분석에서는 뺌(A6)', os.path.join(PROJ3, 'CLAUDE.md') in T['files']
                  and not any(d['path'].startswith(PROJ3 + '/') for d in R['content']['docs']) and any(d['path'] == os.path.join(PROJ, 'CLAUDE.md') for d in R['content']['docs'])))
    cases.append(('T11', '플러그인이 스스로 적은 설명(plugin.json description)', {p['name']: p for p in T['plugins']}['pl'].get('description') == '시험용 플러그인 설명'))
    pn = {p['name']: p for p in T['plugins']}['pl']
    cases.append(('O08', '플러그인 파일 목록(이름별)', sorted(pn['files'].get('skill', [])) == ['extra/c/SKILL.md', 'skills/a/SKILL.md', 'skills/b/SKILL.md']))
    fails = 0
    for cid, desc, ok in cases:
        print(('통과' if ok else '실패'), cid, desc)
        fails += not ok
    if fails:
        print(json.dumps(dict(start_docs=sd, size=z, cwd=S.get('cwd_sessions'), structure=T), ensure_ascii=False, indent=1, default=str))
    print('%d/%d 통과' % (len(cases) - fails, len(cases)))
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
