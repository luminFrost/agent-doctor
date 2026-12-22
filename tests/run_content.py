#!/usr/bin/env python3
"""내 문서 내용 분석 정답 시험: 같은 줄·비슷한 줄이 여러 파일에 있는지, 같은 저장소의 다른 작업 폴더 사본은 따로인지,
매번 실리는 문서의 조건부 규칙("~할 때"), 실리는 방식, Claude 내용 분석의 근거 인용 확인(없는 인용은 버림).
  python3 tests/run_content.py   → 하나라도 틀리면 종료 코드 1"""
import json, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import diagnose as D


def w(p, s):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w', encoding='utf8').write(s)


def main():
    root = os.path.realpath(tempfile.mkdtemp(prefix='ad-content-'))
    A, B = os.path.join(root, 'a'), os.path.join(root, 'b')
    X, WT = os.path.join(root, 'x'), os.path.join(root, 'x-wt')
    C = os.path.join(root, 'home', '.claude')
    w(os.path.join(A, 'CLAUDE.md'), '---\nname: 앞머리는 세지 않음 앞머리는 세지 않음\n---\n## 테스트 규칙과 배포 규칙을 모은 절\n- 사람에게 보이는 답은 모두 한국어로 쓴다.\n- 테스트를 먼저 쓰고 실패를 본 뒤 구현한다.\n'
      '- 배포할 때는 태그와 서명을 먼저 확인한다.\n<!-- 주석은 Claude에게 실리지 않는다 틀 문장\n여러 줄 주석도 실리지 않는다 틀 문장 -->\n```\n코드 블록 안의 줄은 세지 않는다 코드 블록\n```\n짧은 줄\n')
    w(os.path.join(B, 'CLAUDE.md'), '1. 테스트를 먼저 쓰고, 실패를 본 뒤 구현한다!\n2. 사람에게 보이는 답은 전부 한국어로 쓴다\n- 코드 블록 안의 줄은 세지 않는다 코드 블록\n- 커밋 메시지는 짧게 한 줄로 쓴다\n- 커밋 메시지는 짧게 한 줄로 쓴다\n<!-- 주석은 Claude에게 실리지 않는다 틀 문장 -->\n')
    g = lambda *a: subprocess.run(['git'] + list(a), capture_output=True, check=True,
                                  env=dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@e', GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@e'))
    w(os.path.join(X, '.claude', 'rules', 'dev.md'), '- 커밋 전에 린트와 타입 검사를 모두 돌린다.\n')
    g('-C', X, 'init', '-q')
    g('-C', X, 'add', '.')
    g('-C', X, 'commit', '-q', '-m', 'x')
    g('-C', X, 'worktree', 'add', '-q', WT)
    Y = os.path.join(root, 'y')
    w(os.path.join(Y, 'CLAUDE.md'), '- 린트는 커밋하기 전에 꼭 돌려 본다\n- 린트는 커밋하기 전에 꼭 돌려 본다\n- 배포 전에는 변경 기록을 꼭 갱신한다\n')
    w(os.path.join(Y, 'docs', 'CLAUDE.md'), '- 배포 전에는 변경 기록을 꼭 갱신한다\n')          # 같은 저장소·같은 작업 폴더의 다른 파일: 사본 아님
    g('-C', Y, 'init', '-q')
    MEMI = os.path.join(C, 'projects', '-a', 'memory', 'MEMORY.md')
    MEMF = os.path.join(C, 'projects', '-a', 'memory', 'm.md')
    w(MEMI, '- [m](m.md) — 기억 하나\n')
    w(MEMF, '---\nname: m\n---\n사람에게 보이는 답은 모두 한국어로 쓴다(진행 한 줄도).\n기억을 고칠 때는 날짜를 함께 적는다\n')
    SY = os.path.join(C, 'skills', 'synced', 'h', 's', 'SKILL.md')
    w(SY, '- 테스트를 먼저 쓰고 실패를 본 뒤 구현한다.\n')
    files = {os.path.join(A, 'CLAUDE.md'): dict(kind='지시 문서'), os.path.join(B, 'CLAUDE.md'): dict(kind='지시 문서'),
             os.path.join(X, '.claude', 'rules', 'dev.md'): dict(kind='지시 문서'), os.path.join(WT, '.claude', 'rules', 'dev.md'): dict(kind='지시 문서'),
             os.path.join(Y, 'CLAUDE.md'): dict(kind='지시 문서'), os.path.join(Y, 'docs', 'CLAUDE.md'): dict(kind='지시 문서'), MEMI: dict(kind='기억'), MEMF: dict(kind='기억'), SY: dict(kind='skill'),
             os.path.join(root, 'nope.md'): dict(kind='지시 문서')}
    R = D.doc_facts(files)
    docs = {d['path']: d for d in R['docs']}
    cases = []
    cases.append(('C01', '내 문서만(claude.ai에서 받은 skill·없는 파일 제외), 실리는 방식: 지시 문서·기억 색인=늘, 기억 파일=필요할 때',
                  SY not in docs and os.path.join(root, 'nope.md') not in docs and docs[MEMI]['load'] == 'always' and docs[MEMF]['load'] == 'on_demand'
                  and docs[os.path.join(A, 'CLAUDE.md')]['load'] == 'always'))
    da = docs[os.path.join(A, 'CLAUDE.md')]
    cases.append(('C02', '내용 줄 수: 앞머리·코드 블록·제목·짧은 줄 제외(3줄), 글자 수는 파일 전체', da['units'] == 3 and da['chars'] == len(open(os.path.join(A, 'CLAUDE.md'), encoding='utf8').read())))
    cases.append(('C03', '매번 실리는 문서의 조건부 규칙("~할 때")은 따로 셈', da['cond_units'] == 1 and da['cond_chars'] == len('배포할 때는 태그와 서명을 먼저 확인한다.')))
    groups = R['dups']
    same = [x for x in groups if x['kind'] == 'same' and not x['copies'] and not x['one_file'] and any('테스트를 먼저' in i['text'] for i in x['items'])]
    one = [x for x in groups if x['one_file']]
    sim = [x for x in groups if x['kind'] == 'similar']
    cop = [x for x in groups if x['copies']]
    files_of = lambda x: sorted({i['path'] for i in x['items']})
    cases.append(('C04', '같은 줄(기호·띄어쓰기·번호만 다름)이 다른 파일에: 같은 내용 묶음, 줄 번호까지',
                  len(same) == 1 and files_of(same[0]) == sorted([os.path.join(A, 'CLAUDE.md'), os.path.join(B, 'CLAUDE.md')])
                  and sorted(i['line'] for i in same[0]['items']) == [1, 6]))
    cases.append(('C05', '기계 분석은 같은 줄만(기준 B4, 사람 결정): 낱말이 조금 다른 줄은 묶지 않음 — 뜻이 비슷한 것은 Claude 내용 분석 몫',
                  sim == [] and not any(any('한국어로' in i['text'] for i in x['items']) for x in groups)))
    yd = [x for x in groups if any('변경 기록' in i['text'] for i in x['items'])]
    cases.append(('C14', '같은 저장소·같은 작업 폴더의 서로 다른 파일에 있는 같은 줄은 사본이 아니라 중복', len(yd) == 1 and not yd[0]['copies'] and not yd[0]['one_file']
                  and files_of(yd[0]) == sorted([os.path.join(Y, 'CLAUDE.md'), os.path.join(Y, 'docs', 'CLAUDE.md')])))
    import time
    BR = os.path.join(root, 'p [b]')
    w(os.path.join(BR, 'r1.md'), '- 아주 많이 되풀이되는 같은 줄입니다\n' * 3000)
    w(os.path.join(BR, 'sub', 'r2.md'), '- 아주 많이 되풀이되는 같은 줄입니다\n' * 3000)
    t0 = time.time()
    RB = D.doc_facts({os.path.join(BR, 'r1.md'): dict(kind='지시 문서'), os.path.join(BR, 'sub', 'r2.md'): dict(kind='지시 문서')})
    dt = time.time() - t0
    cases.append(('C15', '같은 줄이 6천 번 되풀이돼도 빠르게(3초 안) 한 묶음으로', dt < 3 and len(RB['dups']) == 1 and len(RB['dups'][0]['items']) == 6000))
    cases.append(('C16', '경로에 [ ]·공백이 있어도 파일을 찾음', sorted(D._files(BR, '**/*.md')) == sorted([os.path.join(BR, 'r1.md'), os.path.join(BR, 'sub', 'r2.md')])))
    PJ = os.path.join(root, 'cfg [x]', 'projects', '-p')
    os.makedirs(PJ)
    open(os.path.join(PJ, 's.jsonl'), 'w', encoding='utf8').write('\n'.join(json.dumps(x) for x in [
        {'type': 'user', 'timestamp': '2026-12-20T10:00:00Z', 'sessionId': 's', 'uuid': 'a1', 'cwd': '/w', 'message': {'role': 'user', 'content': '안녕'}},
        {'type': 'assistant', 'timestamp': '2026-12-20T10:00:01Z', 'sessionId': 's', 'uuid': 'a2', 'cwd': '/w', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': '네'}], 'usage': {'input_tokens': 5}}}]) + '\n')
    SB = D.scan(os.path.dirname(PJ), 30, '2026-12-21T12:00:00Z')
    cases.append(('C17', '설정 폴더 경로에 [ ]가 있어도 대화 기록을 찾음', SB['sessions'] == 1))
    cases.append(('C06', '같은 저장소의 다른 작업 폴더에 있는 같은 파일의 같은 줄은 "사본"으로 따로(중복으로 세지 않음)',
                  len(cop) == 1 and files_of(cop[0]) == sorted([os.path.join(X, '.claude', 'rules', 'dev.md'), os.path.join(WT, '.claude', 'rules', 'dev.md')])))
    cases.append(('C11', '같은 파일 안에서 같은 말 반복도 묶음(한 파일 표시, 저장소 안 파일이어도 사본 아님), 매번 실리지 않는 문서의 "~할 때"는 조건부로 세지 않음',
                  len(one) == 2 and sorted([i['line'] for i in x['items']] for x in one) == [[1, 2], [4, 5]] and not any(x['copies'] for x in one) and docs[MEMF]['cond_units'] == 0))
    CM = len('<!-- 주석은 Claude에게 실리지 않는다 틀 문장\n여러 줄 주석도 실리지 않는다 틀 문장 -->')
    cases.append(('C12', 'HTML 주석(<!-- -->, 여러 줄도)은 Claude에게 실리지 않아 내용 줄·묶음에서 빼고(뒤 줄 번호는 그대로), 안 실리는 글자로 따로 셈',
                  da.get('comment_chars') == CM and not any('주석' in i['text'] for x in groups for i in x['items'])
                  and D._doc_units('<!-- 주석 첫 줄\n주석 둘째 줄 -->\n- 여기는 셋째 줄의 내용입니다') == [(3, '여기는 셋째 줄의 내용입니다')]))
    cases.append(('C07', '코드 블록 안의 줄과 같은 줄이 다른 파일에 있어도 묶지 않음', not any('코드 블록' in i['text'] for x in groups for i in x['items'])))

    # Claude 내용 분석: 근거 인용이 실제 파일에 있는 제안만 남김
    seen = {}

    def fake(prompt):
        seen['p'] = prompt
        return json.dumps({'suggestions': [
            {'type': 'to_account', 'title': '한국어 규칙을 계정 지시 문서로', 'why': '세 곳에 같은 규칙', 'change': '~/.claude/CLAUDE.md에 한 번', 'effect': '세 곳에서 지움', 'lose': '프로젝트마다 다른 말투', 'undo': '지운 기억을 다시 만듦',
             'quotes': [{'file': os.path.join(A, 'CLAUDE.md'), 'text': '사람에게 보이는 답은 모두 한국어로 쓴다'}, {'file': MEMF, 'text': '사람에게 보이는 답은 모두 한국어로 쓴다'}]},
            {'type': 'merge', 'title': '없는 인용', 'why': 'x', 'change': 'y', 'effect': 'z', 'quotes': [{'file': os.path.join(B, 'CLAUDE.md'), 'text': '이런 문장은 이 파일 어디에도 없다'}]},
            {'type': 'shorten', 'title': '반은 맞는 인용', 'why': 'x', 'change': 'y', 'effect': 'z',
             'quotes': [{'file': os.path.join(B, 'CLAUDE.md'), 'text': '테스트를 먼저 쓰고 실패를 본 뒤 구현한다'}, {'file': os.path.join(B, 'CLAUDE.md'), 'text': '지어낸 문장이라서 파일에 없는 인용'}, {'file': SY, 'text': '테스트를 먼저 쓰고 실패를 본 뒤 구현한다'}]}]})
    rv = D.content_review(R, runner=fake)
    sug = rv.get('suggestions') or []
    cases.append(('C08', 'Claude에게 보내는 글에 내 문서 경로·내용이 들어감(받은 skill은 빠짐)', all(d in seen.get('p', '') for d in docs) and '테스트를 먼저 쓰고' in seen.get('p', '') and SY not in seen.get('p', '')))
    cases.append(('C09', '근거 인용이 파일에 없는 제안은 버리고, 일부만 맞으면 맞는 인용만 남김(분석 대상 밖 파일 인용도 버림, 버린 수 기록)',
                  [s['title'] for s in sug] == ['한국어 규칙을 계정 지시 문서로', '반은 맞는 인용'] and len(sug[1]['quotes']) == 1 and rv.get('dropped') == 1 and rv.get('dropped_quotes') == 3))
    BIG = os.path.join(root, 'a-big', 'SKILL.md')
    w(BIG, '- 큰 skill 본문 줄입니다 ' * 300)
    R2 = D.doc_facts(dict(files, **{BIG: dict(kind='skill')}))
    alw = sum(d['chars'] for d in R2['docs'] if d['load'] == 'always')
    old_max = D.REVIEW_MAX
    D.REVIEW_MAX = alw + len(open(BIG, encoding='utf8').read()) + 5          # 큰 것을 넣으면 작은 기억 파일이 못 들어가는 크기
    try:
        p2, sk2 = D.review_prompt(R2)
    finally:
        D.REVIEW_MAX = old_max
    cases.append(('C13', '보낼 글자 상한을 넘으면: 매번 실리는 문서 먼저, 그다음 작은 것부터 넣어 빠지는 문서 수를 최소로(큰 것이 빠짐)',
                  sk2 == [BIG] and MEMF in p2 and all(d['path'] in p2 for d in R2['docs'] if d['load'] == 'always')))
    bad = D.content_review(R, runner=lambda p: '이건 JSON이 아님')
    cases.append(('C18', 'Claude 제안의 잃는 것·되돌리기 칸을 받고, 보내는 글에서 그 칸과 "계정 지시 문서는 모든 세션에 실림"을 요구',
                  sug and sug[0].get('lose') == '프로젝트마다 다른 말투' and sug[0].get('undo') == '지운 기억을 다시 만듦' and sug[1].get('lose') == ''
                  and '"lose"' in seen.get('p', '') and '"undo"' in seen.get('p', '') and '모든 세션에 실' in seen.get('p', '')))
    # 깨진 settings.json: 기록에 실린 플러그인은 "꺼짐"이 아니라 "알 수 없음"
    HB = os.path.join(root, 'hb')
    CB = os.path.join(HB, '.claude')
    MP = os.path.join(CB, 'plugins', 'cache', 'm', 'myp', '1')
    w(os.path.join(MP, 'skills', 'a', 'SKILL.md'), 'a')
    w(os.path.join(CB, 'plugins', 'installed_plugins.json'), json.dumps({'plugins': {'myp@m': [{'scope': 'user', 'installPath': MP}]}}))
    w(os.path.join(CB, 'settings.json'), '{ 깨진 json')
    w(os.path.join(HB, '.claude.json'), '{}')
    w(os.path.join(CB, 'projects', '-w', 's.jsonl'), '\n'.join(json.dumps(x) for x in [
        {'type': 'user', 'timestamp': '2026-12-20T10:00:00Z', 'sessionId': 's', 'uuid': 'b1', 'cwd': HB, 'message': {'role': 'user', 'content': '안녕'}},
        {'type': 'attachment', 'timestamp': '2026-12-20T10:00:00Z', 'sessionId': 's', 'uuid': 'b2', 'cwd': HB, 'attachment': {'type': 'skill_listing', 'content': '- myp:a: 설명'}},
        {'type': 'assistant', 'timestamp': '2026-12-20T10:00:01Z', 'sessionId': 's', 'uuid': 'b3', 'cwd': HB, 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': '네'}], 'usage': {'input_tokens': 5}}}]) + '\n')
    oh = os.environ.get('HOME')
    os.environ['HOME'] = HB
    try:
        RBk = D.run(CB, 30, '2026-12-21T12:00:00Z', claude_json=os.path.join(HB, '.claude.json'))
    finally:
        os.environ['HOME'] = oh
    myp = next((x for x in RBk['structure']['plugins'] if x['name'] == 'myp'), {})
    cases.append(('C19', '사용자 설정을 읽지 못하면 기록에 실린 플러그인의 켜짐은 "알 수 없음"(꺼짐이라 단정 안 함)', myp.get('on') is None and bool(myp.get('on_note'))))
    cases.append(('C20', 'Claude에게 보내는 글에 문서가 실리는 규칙(기억 폴더는 git 최상위 기준, 계정 지시 문서는 모든 세션), 파일마다 실리는 글 자수, 단정하지 말 것',
                  'git 최상위' in seen.get('p', '') and '모든 세션에 실' in seen.get('p', '') and ('실리는 글 %d자' % (da['chars'] - da['comment_chars'])) in seen.get('p', '') and '단정' in seen.get('p', '')))
    odd = D.content_review(R, runner=lambda p: json.dumps({'suggestions': [{'type': 'merge', 'title': 't', 'quotes': 5}, {'type': 'merge', 'title': 't2', 'quotes': [{'file': ['x'], 'text': 'y'}, 7]},
                                                                          'x', {'type': 'merge', 'title': 'ok', 'quotes': [{'file': os.path.join(B, 'CLAUDE.md'), 'text': '테스트를 먼저 쓰고 실패를 본 뒤 구현한다'}]}]}))
    cases.append(('C21', 'Claude 답의 꼴이 이상해도(인용이 숫자·파일이 리스트·제안이 글자) 멈추지 않고 그 제안만 버림', [x['title'] for x in odd.get('suggestions') or []] == ['ok'] and odd.get('dropped') == 3))
    cases.append(('C22', '목록 항목은 여러 줄 설명까지 한 항목(이어지는 줄을 버리지 않음)', D._list_items('- a: 첫 줄\n  이어지는 줄\n- b: 다른 항목\n머리말 아닌 줄') == ['- a: 첫 줄\n  이어지는 줄', '- b: 다른 항목\n머리말 아닌 줄']))
    # claude 찾기: Finder로 연 앱은 PATH가 짧아 ~/.local/bin 등을 따로 본다
    fh = os.path.join(root, 'fakehome')
    fc = os.path.join(fh, '.local', 'bin', 'claude')
    w(fc, '#!/bin/sh\nexit 0\n')
    os.chmod(fc, 0o755)
    keep_env = {k: os.environ.get(k) for k in ('HOME', 'PATH', 'AD_CLAUDE')}
    try:
        os.environ.update(HOME=fh, PATH='/usr/bin:/bin')
        os.environ.pop('AD_CLAUDE', None)
        found_home = D.find_claude()
        os.environ['AD_CLAUDE'] = os.path.join(root, 'nope')
        found_none = D.find_claude()
        os.environ['AD_CLAUDE'] = fc
        found_env = D.find_claude()
    finally:
        for k, v in keep_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    cases.append(('C23', 'claude는 PATH에 없어도 ~/.local/bin 등 흔한 자리에서 찾고, AD_CLAUDE로 고른 것이 없으면 없음', found_home == fc and found_none is None and found_env == fc))
    cfg = os.path.join(root, 'cfg [x]')
    U = ['--until', '2026-12-21T12:00:00Z']
    o23 = os.path.join(root, 'o23.json')
    p23 = subprocess.run([sys.executable, '-B', os.path.join(os.path.dirname(HERE), 'diagnose.py'), '--config', cfg, '--review', '--yes', '--out', o23] + U, capture_output=True, text=True,
                         env=dict(os.environ, AD_CLAUDE=os.path.join(root, 'nope')))
    cases.append(('C24', 'claude가 없으면 --review --yes는 보내기 전에 "claude 명령을 찾지 못했습니다" 오류로 끝나고 결과 파일을 쓰지 않음',
                  p23.returncode != 0 and 'claude 명령을 찾지 못했습니다' in p23.stderr and not os.path.exists(o23)))
    p24 = subprocess.run([sys.executable, '-B', os.path.join(os.path.dirname(HERE), 'diagnose.py'), '--config', cfg, '--review', '--plan-json', '--out', o23] + U, capture_output=True, text=True,
                         env=dict(os.environ, AD_CLAUDE=fc))
    try:
        pj = json.loads(p24.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        pj = {}
    cases.append(('C25', '--plan-json은 계획 글과 찾은 claude 위치를 한 줄 JSON으로 내고 실행하지 않음', pj.get('kind') == 'review' and '내용 분석 계획' in (pj.get('text') or '') and pj.get('claude') == fc and not os.path.exists(o23)))

    def fail_runner(_p):
        raise RuntimeError('claude -p가 실패했습니다(종료 코드 1): 로그인이 필요합니다')
    fr = D.content_review(R, fail_runner)
    cases.append(('C26', 'claude 실행이 실패하면 그 까닭이 오류에 남음(제안 0개로 조용히 넘어가지 않음)', fr.get('suggestions') == [] and '로그인이 필요합니다' in (fr.get('error') or '')))
    os.environ['AD_CLAUDE'] = os.path.join(root, 'nope')
    try:
        nr = D.content_review(R)
    finally:
        os.environ.pop('AD_CLAUDE', None)
    cases.append(('C29', '실제 실행기에서 claude가 없으면 오류에 "claude 명령을 찾지 못했습니다"', 'claude 명령을 찾지 못했습니다' in (nr.get('error') or '')))
    prev = os.path.join(root, 'prev.json')
    json.dump({'measure': {'rows': [], 'at': '2026-12-20 10:00'}, 'review': {'suggestions': [], 'at': '2026-12-21 11:00'}}, open(prev, 'w'))
    o27 = os.path.join(root, 'o27.json')
    subprocess.run([sys.executable, '-B', os.path.join(os.path.dirname(HERE), 'diagnose.py'), '--config', cfg, '--keep', prev, '--out', o27] + U, capture_output=True, text=True)
    k27 = json.load(open(o27)) if os.path.exists(o27) else {}
    cases.append(('C27', '--keep: 이번에 다시 재지 않은 실측·내용 분석은 지난 결과를 그 날짜와 함께 이어 씀', (k27.get('measure') or {}).get('at') == '2026-12-20 10:00' and (k27.get('review') or {}).get('at') == '2026-12-21 11:00'))
    rv = D.run(cfg, 30, '2026-12-21T12:00:00Z', do_review=True, reviewer=lambda _p: '{"suggestions": []}')
    cases.append(('C28', '새로 받은 내용 분석에는 받은 시각(at)이 붙음', bool(re.match(r'\d{4}-\d\d-\d\d \d\d:\d\d$', (rv.get('review') or {}).get('at') or ''))))
    cases.append(('C10', 'Claude 답을 읽지 못하면 제안 없이 오류로', bad.get('suggestions') == [] and bool(bad.get('error'))))
    fails = 0
    for cid, desc, ok in cases:
        print(('통과' if ok else '실패'), cid, desc)
        fails += not ok
    if fails:
        print(json.dumps(dict(R=R, rv=rv), ensure_ascii=False, indent=1, default=str)[:4000])
    print('%d/%d 통과' % (len(cases) - fails, len(cases)))
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
