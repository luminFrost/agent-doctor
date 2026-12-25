"""정답 시험용 가짜 PC를 만든다. build(root) → 가짜 HOME 경로.
문제(잡아야 함)와 문제 아님(잡으면 안 됨)을 일부러 심는다. 각 경우의 기대는 cases.py에 있다."""
import json, os, re, subprocess, textwrap

T0 = '2026-12-10T10:00:00.000Z'


def w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf8') as f:
        f.write(textwrap.dedent(text).lstrip('\n'))


def git(cwd, *args):
    env = dict(os.environ, GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_SYSTEM='/dev/null')
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'init.defaultBranch=main', *args], cwd=cwd, check=True, capture_output=True, env=env)


def jsonl(path, entries):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf8') as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + '\n')


def build(root):
    H = os.path.join(root, 'home')
    P = os.path.join(H, 'project')
    A = os.path.join(P, 'alpha')
    # ---------- 묶음 폴더 자체가 git 저장소(B16): ~/project
    os.makedirs(P, exist_ok=True)
    w(f'{P}/notes.md', '# 묶음 폴더 메모\n')
    git(P, 'init')
    # ---------- alpha
    w(f'{A}/package.json', '{"name":"alpha","scripts":{"build":"tsc","test":"vitest"}}\n')
    w(f'{A}/CLAUDE.md', '''
        <!-- 이 주석은 Claude에게 전달되지 않는다. 공통 규칙: 새로 만들기 전에 비슷한 기존 코드를 먼저 찾아본다 -->
        # alpha
        - 확인 명령: `npm run build`, `npm run nope` (빌드 & 시험)
        - 긴 줄 확인: `npm run gone-one` 를 먼저 돌리고, 그 다음에 여러 가지 설명이 아주 길게 이어지는 문장이 계속됩니다. 이 줄은 일부러 길게 써서 화면에서 잘리는지 보려는 줄이며 설명이 더 이어집니다.이 줄은 일부러 길게 써서 화면에서 잘리는지 보려는 줄이며 설명이 더 이어집니다.이 줄은 일부러 길게 써서 화면에서 잘리는지 보려는 줄이며 설명이 더 이어집니다.이 줄은 일부러 길게 써서 화면에서 잘리는지 보려는 줄이며 설명이 더 이어집니다.이 줄은 일부러 길게 써서 화면에서 잘리는지 보려는 줄이며 설명이 더 이어집니다.이 줄은 일부러 길게 써서 화면에서 잘리는지 보려는 줄이며 설명이 더 이어집니다. 마지막으로 `npm run gone-two` 를 돌린다
        - 정본: `docs/missing.md` 를 본다
        - 사이트 주소 예: [가이드](/content/guide/start)
        - 화면: `course/detail.html` 헤더에 배지를 단다
        - 묶기: npm run build를 돌리고 npm run test.
        - 문제가 생기면 알아서 고친다
        - 시즌 판 자료가 필요하면 새 파일을 만든다
        - 실행: `launcher/cli.js` 를 부른다
        - 두 파일: `docs/a1.md`, `docs/a2.md` 를 본다
        - 커밋 전에 테스트 결과를 확인한다 (2026-12-01 검증 2회차 FAIL)
        - 편집과 커밋을 한 번에 보내지 않는다(같은 기준이 3회 연속 FAIL)
        - 부적절한 입력은 거절하고 오류 문구를 보인다
        - 캐시가 정말 필요한가, 필요하면 먼저 시간을 잰다
        - 큰 파일은 필요 시 나눈다
        - Properly handle errors
        | 화면 변경 | P4(frontend, 필요하면 backend도) |
        - 이 두 파일만 손대면 되도록 시그니처를 고정한다
        ''')
    w(f'{A}/.claude/rules/dev.md', '''
        - 공통 규칙: 바꾸는 함수의 호출자와 피호출자를 끝까지 확인하고 결과를 적는다
        - 흔들리는 시험은 부하를 걸고 반복한다(혼자 40번 통과, 부하 중 70번에 1번 실패)
        - 실패하면 다시 시도한다(최대 3회)
        - 커밋 전에 diff를 본다(검증에서 빠진 고침이 발견됐음)
        - 화면은 `shot.mjs`로 찍는다
        - 확인은 `ok.js`로 한다
        ```js
        // 공통 규칙: 바꾸는 함수의 호출자와 피호출자를 끝까지 확인하고 결과를 적는다 (25자 넘게: 비교 대상이 되게)
        export const x = 1
        ```
        ''')
    w(f'{A}/.claude/skills/used-skill/SKILL.md', '---\nname: used-skill\ndescription: 슬래시 명령으로만 쓰는 skill\n---\n본문\n')
    w(f'{A}/.claude/skills/dead-skill/SKILL.md', '---\nname: dead-skill\ndescription: 한 번도 안 쓴 skill\n---\n본문\n')
    w(f'{A}/hooks/ok.js', '// ok\n')
    w(f'{A}/src/main/resources/templates/course/detail.html', '<p>x</p>\n')  # 문서가 템플릿 폴더 기준으로 짧게 쓰는 경로(G27)
    w(f'{A}/.claude/settings.json', json.dumps({'hooks': {
        'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'node "$CLAUDE_PROJECT_DIR/hooks/ok.js"'}]}],
        'Stop': [{'hooks': [{'type': 'command', 'command': 'node "$CLAUDE_PROJECT_DIR/hooks/gone.js"'}]}],
        'SessionStart': [{'hooks': [{'type': 'command', 'command': 'if [ -f "$HOME/x.sh" ]; then sh "$HOME/x.sh"; fi'}]}]}}, indent=1))
    w(f'{A}/docs/read.md', '# 읽힌 문서\n[없는 링크](gone.md)\n')
    w(f'{A}/docs/bash-read.md', '# 셸로만 읽힌 문서\n')
    w(f'{A}/docs/old/never1.md', '# 안 읽힘 1\n')
    w(f'{A}/docs/old/never2.md', '# 안 읽힘 2\n')
    w(f'{A}/docs/mixed/a.md', '# 읽힘\nread.md가 정본이다\n')
    w(f'{A}/docs/mixed/b.md', '# 안 읽힘\n')
    w(f'{A}/scripts/check.ts', '// docs/read.md에 적힌 순서대로 확인한다\n')
    w(f'{A}/scripts/name.ts', 'const f = "read.md"\n')
    w(f'{A}/docs/verify/report.html', '<p>docs/read.md 확인</p>\n')
    w(f'{A}/dist/launcher/cli.js', '// 빌드 결과\n')
    w(f'{A}/docs/written/w.md', '# 쓰기만 한 문서\n')
    w(f'{A}/docs/partial/keep.md', '# 남은 문서\n')
    w(f'{A}/docs/audit-read/x.md', '# 점검 세션만 읽은 문서\n')
    w(f'{A}/.claude/skills/used-skill/ref.md', '# skill 참고 문서\n')
    git(A, 'init'); git(A, 'add', '-A', '-f'); git(A, 'commit', '-m', 'init')
    w(f'{A}/.claude/agents/main-only.md', '---\nname: main-only\ndescription: 이 작업 폴더에만 있는 에이전트\n---\n본문\n')  # 커밋 안 함 → 다른 작업 폴더에는 없음(B2-1)
    w(f'{A}/docs/cd-read/c.md', '# cd 뒤 상대 경로로 읽힘\n')
    # alpha의 작업 폴더 사본(worktree): 같은 저장소 → 중복으로 세면 안 됨, md 수를 두 번 세면 안 됨
    WT = os.path.join(H, 'wt', 'alpha-wt')
    os.makedirs(os.path.dirname(WT), exist_ok=True)
    git(A, 'worktree', 'add', WT)
    # ---------- beta: alpha와 같은 규칙 줄(진짜 중복)
    B = os.path.join(P, 'beta')
    w(f'{B}/CLAUDE.md', '# beta\n- 공통 규칙: 바꾸는 함수의 호출자와 피호출자를 끝까지 확인하고 결과를 적는다\n- 공통 규칙: 바꾸는 함수의 호출자와 피호출자를 끝까지 확인하고 결과를 남긴다\n- 옛 화면 `web/old.html`은 함께 삭제함\n')
    w(f'{B}/.claude/rules/long.md', ''.join(f'- 긴 규칙 {i}번 줄\n' for i in range(210)))
    git(B, 'init'); git(B, 'add', '-A'); git(B, 'commit', '-m', 'init')
    # ---------- gamma: 대화 기록은 없고 메모리만 있는 프로젝트(대상에 들어가야 함)
    C = os.path.join(P, 'gamma')
    w(f'{C}/CLAUDE.md', '# gamma\n- 진입점: `src/none.ts`\n')
    w(f'{C}/.claude/settings.json', '{}\n')
    w(f'{C}/docs/g.md', '# 감마 문서\n')
    git(C, 'init'); git(C, 'add', '-A'); git(C, 'commit', '-m', 'init')
    D = os.path.join(P, 'delta')  # 대화 기록이 응답 1개뿐인 프로젝트(근거 부족)
    w(f'{D}/CLAUDE.md', '# delta\n')
    w(f'{D}/.claude/settings.json', json.dumps({'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': 'node "$CLAUDE_PROJECT_DIR/hooks/none.js"'}]}]}}))
    w(f'{D}/.claude/skills/delta-dead/SKILL.md', '---\nname: delta-dead\ndescription: x\n---\n')
    git(D, 'init'); git(D, 'add', '-A'); git(D, 'commit', '-m', 'init')
    PS = os.path.join(P, 'plugsrc')
    w(f'{PS}/skills/plug-mcp-skill/SKILL.md', '---\nname: plug-mcp-skill\ndescription: x\n---\n')
    git(PS, 'init'); git(PS, 'remote', 'add', 'origin', 'https://github.com/me/plugsrc.git'); git(PS, 'add', '-A'); git(PS, 'commit', '-m', 'init')
    w(f'{P}/loose/CLAUDE.md', '# 묶음 폴더 안, 저장소 아닌 하위 폴더\n')
    w(f'{H}/a/b/c/d/e/deep/CLAUDE.md', '# 깊은 곳\n')
    # ---------- 계정 ~/.claude
    CL = os.path.join(H, '.claude')
    w(f'{CL}/hooks/korean.py', '# ok\n')
    w(f'{CL}/settings.json', json.dumps({
        'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': 'python3 "$HOME/.claude/hooks/korean.py"'}]}]},
        'enabledPlugins': {'plug-mcp@m': True, 'plug-dead@m': True, 'plug-hook@m': True}}, indent=1))
    for name in ('plug-mcp', 'plug-dead', 'plug-hook'):
        ip = f'{CL}/plugins/cache/m/{name}/1.0.0'
        w(f'{ip}/skills/{name}-skill/SKILL.md', f'---\nname: {name}-skill\ndescription: x\n---\n')
    w(f'{CL}/plugins/known_marketplaces.json', json.dumps({'m': {'source': {'source': 'github', 'repo': 'me/plugsrc'}, 'installLocation': f'{CL}/plugins/marketplaces/m'}}))
    w(f'{CL}/skills/synced/pack-1/synced-one/SKILL.md', '---\nname: synced-one\ndescription: 동기화 skill\n---\nUse appropriate tools when needed\n')
    w(f'{CL}/plugins/installed_plugins.json', json.dumps({'version': 2, 'plugins': {
        f'{n}@m': [{'installPath': f'{CL}/plugins/cache/m/{n}/1.0.0'}] for n in ('plug-mcp', 'plug-dead', 'plug-hook', 'plug-off')}}))      # plug-off: 깔았지만 켜지 않음
    w(f'{CL}/plugins/cache/m/plug-hook/1.0.0/hooks/hooks.json', json.dumps({'hooks': {'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'node ${CLAUDE_PLUGIN_ROOT}/hooks/guard.js'}]}]}}))
    w(f'{CL}/plugins/cache/m/plug-hook/1.0.0/hooks/guard.js', '// guard\n')
    enc = lambda p: re.sub(r'[^A-Za-z0-9]', '-', p)  # Claude Code가 쓰는 이름 규칙
    mem = f'{CL}/projects/{enc(A)}/memory'
    w(f'{mem}/MEMORY.md', '- [x](x.md) — 메모\n')
    w(f'{mem}/x.md', '---\nname: x\ndescription: 메모\nmetadata:\n  type: feedback\n  originSessionId: 11111111-2222-3333-4444-555555555555\n---\n규칙 한 줄\n**Why:** 2026-12-01 사람이 지적함\n')
    w(f'{CL}/projects/{enc(C)}/memory/MEMORY.md', '- 메모 없음\n')
    w(f'{CL}/projects/{enc(C)}/memory/g.md', '---\nname: g\ndescription: g\nmetadata:\n  type: project\n  originSessionId: 11111111-2222-3333-4444-555555555555\n---\n감마 메모\n')

    def instr(cwd):
        return {'type': 'attachment', 'cwd': cwd, 'timestamp': T0, 'attachment': {'type': 'instructions', 'files': [
            {'path': f'{cwd}/CLAUDE.md', 'type': 'Project', 'content': open(f'{A}/CLAUDE.md').read()},
            {'path': f'{cwd}/.claude/rules/dev.md', 'type': 'Project', 'content': open(f'{A}/.claude/rules/dev.md').read()}]}}

    def asst(n, tools):
        return {'type': 'assistant', 'cwd': A, 'timestamp': T0, 'message': {'id': f'm{n}', 'usage': {'input_tokens': 10, 'output_tokens': 5, 'cache_read_input_tokens': 100},
                'content': [{'type': 'tool_use', 'id': f't{n}{i}', 'name': nm, 'input': inp} for i, (nm, inp) in enumerate(tools)]}}

    def user(text):
        return {'type': 'user', 'cwd': A, 'timestamp': T0, 'message': {'role': 'user', 'content': text}}

    sess = f'{CL}/projects/{enc(A)}'
    jsonl(f'{sess}/s1.jsonl', [user('시작'), instr(A),
        user('<command-name>/used-skill</command-name>'),
        asst(1, [('Read', {'file_path': f'{A}/docs/read.md'}), ('Read', {'file_path': f'{A}/docs/mixed/a.md'})]),
        asst(2, [('Bash', {'command': f'cat {A}/docs/bash-read.md'})]),
        asst(3, [('mcp__plugin_plug-mcp_tool__do', {})]),
        asst(5, [('Bash', {'command': f'git add {A}/docs/old/never1.md && wc -l {A}/docs/old/never2.md'})]),
        {**asst(6, [('Bash', {'command': f'cd {A} && cat docs/cd-read/c.md'})]), 'cwd': H},
        asst(7, [('Bash', {'command': f'cat > {A}/docs/written/w.md <<EOF'})]),
        asst(8, [('Bash', {'command': f'cat {A}/docs/partial/removed.md'})]),
        {'type': 'attachment', 'cwd': A, 'timestamp': T0, 'attachment': {'type': 'hook_success', 'hookName': 'PreToolUse:Bash', 'command': 'node ${CLAUDE_PLUGIN_ROOT}/hooks/guard.js'}}])
    jsonl(f'{sess}/s2.jsonl', [user('두 번째'), instr(A), asst(4, [])])
    jsonl(f'{sess}/s3.jsonl', [user('점검'), asst(60, [('Read', {'file_path': f'{A}/docs/mixed/a.md'})]), asst(61, [('Bash', {'command': 'python3 /opt/tool/agent_doctor.py --out r'})]),
                               asst(62, [('Read', {'file_path': f'{A}/docs/audit-read/x.md'})])])  # 점검 도구를 쓴 뒤의 읽기는 빼야 함
    jsonl(f'{CL}/projects/{enc(D)}/d1.jsonl', [{**user("델타"), 'cwd': D}, {**asst(70, []), 'cwd': D}])
    for i in range(3):  # 하위 에이전트 기록: 자동 실림 세션 수에 넣으면 안 됨
        jsonl(f'{sess}/s1/subagents/a{i}.jsonl', [instr(A), asst(10 + i, [])])
    # 작업 폴더 사본에서도 한 세션(더 최근) → 사본 둘 중 하나만 대상
    jsonl(f'{CL}/projects/{enc(WT)}/w1.jsonl', [{'type': 'summary', 'summary': '시각 없는 줄'}, dict(instr(WT), timestamp='2026-12-12T10:00:00.000Z'), {**asst(20, []), 'cwd': WT, 'timestamp': '2026-12-12T10:00:00.000Z'}])
    # 묶음 폴더 ~/project에서 한 세션 → 묶음 폴더는 프로젝트가 아님
    jsonl(f'{CL}/projects/{enc(P)}/p1.jsonl', [{**user('묶음 폴더'), 'cwd': P}, {**asst(30, []), 'cwd': P}])
    L = f'{P}/loose'
    jsonl(f'{CL}/projects/{enc(L)}/l1.jsonl', [{**user("하위"), 'cwd': L}, {**asst(50, []), 'cwd': L}])
    jsonl(f'{CL}/projects/{enc(B)}/b1.jsonl', [{**user('베타'), 'cwd': B}, {**asst(40, []), 'cwd': B}])
    return H
