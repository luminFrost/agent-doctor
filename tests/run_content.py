#!/usr/bin/env python3
"""내 문서 내용 분석 정답 시험: 같은 줄·비슷한 줄이 여러 파일에 있는지, 같은 저장소의 다른 작업 폴더 사본은 따로인지,
매번 실리는 문서의 조건부 규칙("~할 때"), 실리는 방식, Claude 내용 분석의 근거 인용 확인(없는 인용은 버림).
  python3 tests/run_content.py   → 하나라도 틀리면 종료 코드 1"""
import json
import time, os, re, subprocess, sys, tempfile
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
                  p23.returncode != 0 and '고른 claude 파일이 없습니다' in p23.stderr and not os.path.exists(o23)))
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
    cases.append(('C29', '실제 실행기에서 claude가 없으면 오류에 "claude 명령을 찾지 못했습니다"', '고른 claude 파일이 없습니다' in (nr.get('error') or '')))
    prev = os.path.join(root, 'prev.json')
    json.dump({'measure': {'rows': [], 'at': '2026-12-20 10:00'}, 'review': {'suggestions': [], 'at': '2026-12-21 11:00'}}, open(prev, 'w'))
    o27 = os.path.join(root, 'o27.json')
    subprocess.run([sys.executable, '-B', os.path.join(os.path.dirname(HERE), 'diagnose.py'), '--config', cfg, '--keep', prev, '--out', o27] + U, capture_output=True, text=True)
    k27 = json.load(open(o27)) if os.path.exists(o27) else {}
    cases.append(('C27', '--keep: 이번에 다시 재지 않은 실측·내용 분석은 지난 결과를 그 날짜와 함께 이어 씀', (k27.get('measure') or {}).get('at') == '2026-12-20 10:00' and (k27.get('review') or {}).get('at') == '2026-12-21 11:00'))
    rv = D.run(cfg, 30, '2026-12-21T12:00:00Z', do_review=True, reviewer=lambda _p: '{"suggestions": []}')
    cases.append(('C28', '새로 받은 내용 분석에는 받은 시각(at)이 붙음', bool(re.match(r'\d{4}-\d\d-\d\d \d\d:\d\d$', (rv.get('review') or {}).get('at') or ''))))
    # ---- 검증 1회차 고침
    ENG = [sys.executable, '-B', os.path.join(os.path.dirname(HERE), 'diagnose.py'), '--config', cfg]
    fh2 = os.path.join(root, 'fakehome2')
    nv = os.path.join(fh2, '.nvm', 'versions', 'node', 'v20.1.0', 'bin', 'claude')
    w(nv, '#!/bin/sh\nexit 0\n')
    os.chmod(nv, 0o755)
    keep_env = {k: os.environ.get(k) for k in ('HOME', 'PATH', 'AD_CLAUDE')}
    try:
        os.environ.update(HOME=fh2, PATH='/usr/bin:/bin')
        os.environ.pop('AD_CLAUDE', None)
        f_nvm = nv if nv in D.claude_places() else D.claude_places()   # 이 PC의 /opt/homebrew 등이 먼저 잡혀도 흔들리지 않게 후보 목록으로 본다
        ng = os.path.join(fh2, '.npm-global', 'bin', 'claude')
        w(ng, '#!/bin/sh\nexit 0\n')
        os.chmod(ng, 0o755)
        f_npm = D.find_claude()
    finally:
        for k, v in keep_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    cases.append(('C30', 'claude를 npm 전역(~/.npm-global/bin)·nvm(~/.nvm/versions/node/*/bin)에서도 찾음', f_nvm == nv and f_npm == ng))
    flog = os.path.join(root, 'fake.log')
    fk = os.path.join(root, 'fakeclaude')
    w(fk, '#!%s\nimport json, os, sys, time\nopen(%r, "a").write("%%d\\n" %% os.getpid())\nm = os.environ.get("FAKE_MODE", "ok")\n'
          'if m == "slow":\n    time.sleep(30)\nif m == "fail":\n    sys.stderr.write("로그인이 필요합니다\\n"); sys.exit(1)\n'
          'if "stream-json" in sys.argv:\n    print(json.dumps(dict(type="assistant", message=dict(usage=dict(input_tokens=5000)))))\n'
          'else:\n    sys.stdin.read(); print(json.dumps(dict(result=json.dumps(dict(suggestions=[])))))\n' % (sys.executable, flog))
    os.chmod(fk, 0o755)
    nlog = lambda: len(open(flog).read().splitlines()) if os.path.exists(flog) else 0
    FE = dict(os.environ, AD_CLAUDE=fk)
    pp = subprocess.run(ENG + ['--review', '--plan-json', '--out', os.path.join(root, 'pp.json')] + U, capture_output=True, text=True, env=FE)
    try:
        pj2 = json.loads(pp.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        pj2 = {}
    o31 = os.path.join(root, 'o31.json')
    p31 = subprocess.run(ENG + ['--review', '--yes', '--expect', '0000000000000000', '--out', o31] + U, capture_output=True, text=True, env=FE)
    bad31 = (p31.returncode == 3 and '계획을 본 뒤' in p31.stderr and nlog() == 0 and not os.path.exists(o31))
    p31b = subprocess.run(ENG + ['--review', '--yes', '--expect', str(pj2.get('digest')), '--out', o31] + U, capture_output=True, text=True, env=FE)
    cases.append(('C31', '계획에 보낼 내용의 지문(digest)이 있고, 실행 때 지문이 다르면 보내지 않고 종료 코드 3("계획을 본 뒤 바뀜"), 같으면 한 번 보냄',
                  bool(re.match(r'[0-9a-f]{16}$', str(pj2.get('digest')))) and bad31 and p31b.returncode == 0 and nlog() == 1))
    o32 = os.path.join(root, 'o32.json')
    p32 = subprocess.run(ENG + ['--plan-json', '--out', o32] + U, capture_output=True, text=True, env=FE)
    p32b = subprocess.run(ENG + ['--plan-json', '--review', '--yes', '--out', o32] + U, capture_output=True, text=True, env=FE)
    cases.append(('C32', '--plan-json은 --measure·--review 하나와만(혼자면 오류), --yes가 붙어도 실행하지 않음', p32.returncode != 0 and p32b.returncode == 0 and nlog() == 1 and not os.path.exists(o32)))
    qf = os.path.join(root, 'quoted.md')
    w(qf, '- 사람에게 보이는 답은 모두 한국어로 쓴다.\n')
    prev2 = os.path.join(root, 'prev2.json')
    json.dump({'review': {'at': '2026-12-21 11:00', 'dropped_quotes': 0, 'skipped': [], 'suggestions': [
        {'type': 'merge', 'title': 't', 'why': '', 'change': '', 'effect': '', 'lose': '', 'undo': '',
         'quotes': [{'file': qf, 'text': '사람에게 보이는 답은 모두 한국어로 쓴다.'}, {'file': qf, 'text': '이 줄은 그 뒤에 지워졌다 지워진 줄'}]}]}}, open(prev2, 'w'))
    o33 = os.path.join(root, 'o33.json')
    subprocess.run(ENG + ['--keep', prev2, '--out', o33] + U, capture_output=True, text=True, env=FE)
    rv33 = (json.load(open(o33)) if os.path.exists(o33) else {}).get('review') or {}
    qs33 = [q.get('now') for sg in rv33.get('suggestions') or [] for q in sg.get('quotes') or []]
    cases.append(('C33', '이어 쓴 내용 분석은 지금 파일로 인용을 다시 확인(now 참·거짓)하고, 남은 수를 셈', rv33.get('kept') is True and qs33 == [True, False] and (rv33.get('recheck') or {}).get('total') == 2 and rv33['recheck'].get('now') == 1))
    o34 = os.path.join(root, 'o34.json')
    subprocess.run(ENG + ['--review', '--yes', '--keep', prev2, '--out', o34] + U, capture_output=True, text=True, env=dict(FE, FAKE_MODE='fail'))
    rv34 = (json.load(open(o34)) if os.path.exists(o34) else {}).get('review') or {}
    cases.append(('C34', '다시 받은 내용 분석이 실패하면 앞서 받은 것을 지키고(날짜 그대로), 마지막 시도의 실패 까닭을 따로 남김',
                  rv34.get('at') == '2026-12-21 11:00' and bool(rv34.get('suggestions')) and '로그인이 필요합니다' in ((rv34.get('last_try') or {}).get('error') or '')))
    seen35 = {}
    real_run2 = D.subprocess.run

    def spy35(cmd, **k):
        seen35.setdefault('stdin', k.get('stdin'))
        return subprocess.CompletedProcess(cmd, 1, '', '첫 줄\n토큰이 만료됐습니다\n')
    os.environ['AD_CLAUDE'] = fk
    D.subprocess.run = spy35
    try:
        m35 = D.measure_alt(['plugin:x'], {'x': {'ids': ['x@m']}}, {}, rounds=1)
    finally:
        D.subprocess.run = real_run2
        os.environ.pop('AD_CLAUDE', None)
    cases.append(('C35', '실측 claude 실행은 입력을 닫고(stdin 없음), 실패 까닭(마지막 줄)을 결과와 줄에 남김',
                  seen35.get('stdin') == subprocess.DEVNULL and '토큰이 만료됐습니다' in (m35.get('error') or '') and '토큰이 만료됐습니다' in (m35['rows'][0].get('why') or '')))
    n37 = nlog()
    o37 = os.path.join(root, 'o37.json')
    p37 = subprocess.run(ENG + ['--measure', '--yes', '--expect', '0000000000000000', '--out', o37] + U, capture_output=True, text=True, env=FE)
    cases.append(('C37', '실측도 계획 뒤 대상이 바뀌면(지문 다름) 실행하지 않고 종료 코드 3', p37.returncode == 3 and '계획을 본 뒤' in p37.stderr and nlog() == n37 and not os.path.exists(o37)))
    import glob as _g, signal as _sg, time as _t
    tmpd = os.path.join(root, 'tmp36')
    os.makedirs(tmpd)
    n36 = nlog()
    p36 = subprocess.Popen(ENG + ['--review', '--yes', '--out', os.path.join(root, 'o36.json')] + U, env=dict(FE, FAKE_MODE='slow', TMPDIR=tmpd), start_new_session=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = _t.time()
    while nlog() < n36 + 1 and _t.time() - t0 < 30:
        _t.sleep(0.2)
    had = bool(_g.glob(os.path.join(tmpd, 'ad-review-*')))
    try:
        os.killpg(p36.pid, _sg.SIGTERM)
    except OSError:
        pass
    p36.wait(20)
    _t.sleep(0.3)
    cases.append(('C36', '멈추면(묶음에 SIGTERM) 엔진이 임시 폴더를 지우고 끝남', had and not _g.glob(os.path.join(tmpd, 'ad-review-*'))))
    # ---- 검증 2회차 고침
    # C38: 앱과의 연결(표준 입력)이 끊기면(앱 종료·업데이트·충돌·강제 종료) 엔진이 스스로 claude까지 끔
    n38 = nlog()
    tmp38 = os.path.join(root, 'tmp38')
    os.makedirs(tmp38)
    p38 = subprocess.Popen(ENG + ['--review', '--yes', '--watch-stdin', '--out', os.path.join(root, 'o38.json')] + U, env=dict(FE, FAKE_MODE='slow', TMPDIR=tmp38), start_new_session=True,
                           stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = _t.time()
    while nlog() < n38 + 1 and _t.time() - t0 < 30:
        _t.sleep(0.2)
    cpid = int(open(flog).read().splitlines()[n38]) if nlog() > n38 else 0
    p38.stdin.close()
    try:
        p38.wait(15)
        eng_done = True
    except subprocess.TimeoutExpired:
        eng_done = False
        os.killpg(p38.pid, _sg.SIGKILL)
    _t.sleep(0.5)
    try:
        os.kill(cpid, 0)
        c_alive = True
    except OSError:
        c_alive = False
    cases.append(('C38', '앱과의 연결(표준 입력)이 끊기면 엔진이 스스로 끝나고 그 아래 claude까지 끄며 임시 폴더를 지움', cpid > 0 and eng_done and not c_alive and not _g.glob(os.path.join(tmp38, 'ad-review-*'))))
    p42 = subprocess.Popen(ENG + ['--watch-stdin', '--out', os.path.join(root, 'o42.json')] + U, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    o42, e42 = p42.communicate(timeout=120) if False else (p42.stdout.read(), p42.stderr.read())
    p42.wait()
    p42.stdin.close()
    cases.append(('C42', '앱이 연결(표준 입력)을 열어 둔 채 진단이 끝나도 파이썬이 정상 종료(종료 코드 0, "Fatal Python error" 없음 — macOS "예기치 않게 종료" 창이 뜨지 않게)',
                  p42.returncode == 0 and 'Fatal Python error' not in e42 and os.path.exists(os.path.join(root, 'o42.json'))))
    o39 = os.path.join(root, 'o39.json')
    gone = os.path.join(root, 'picked-but-gone')
    p39 = subprocess.run(ENG + ['--review', '--yes', '--out', o39] + U, capture_output=True, text=True, env=dict(os.environ, AD_CLAUDE=gone))
    p39b = subprocess.run(ENG + ['--review', '--plan-json', '--out', o39] + U, capture_output=True, text=True, env=dict(os.environ, AD_CLAUDE=gone))
    cases.append(('C39', '고른 claude 파일이 없으면 "고른 claude 파일이 없습니다: 그 경로"와 다시 고르는 곳(설정 → 고급 설정)을 알림(찾아보지 않은 곳을 적지 않음)',
                  p39.returncode != 0 and '고른 claude 파일이 없습니다' in p39.stderr and gone in p39.stderr and '고급 설정' in p39.stderr and 'PATH' not in p39.stderr and '고른 claude 파일이 없습니다' in p39b.stdout))
    # 실측 대상이 있는 작은 가짜 PC
    MF = os.path.join(root, 'mf')
    mbase = os.path.join(MF, 'plugins', 'cache', 'mkt', 'px', '1.0')
    w(os.path.join(mbase, '.keep'), '')
    w(os.path.join(MF, 'plugins', 'installed_plugins.json'), json.dumps({'version': 2, 'plugins': {'px@mkt': [{'scope': 'user', 'installPath': mbase}]}}))
    w(os.path.join(MF, 'settings.json'), json.dumps({'enabledPlugins': {'px@mkt': True}}))
    ml = []
    for i in range(2):
        k = dict(sessionId='m%d' % i, cwd='/w')
        ts = '2026-12-20T1%d:00:00Z' % i
        ml += [dict(type='user', timestamp=ts, uuid='m%du' % i, message=dict(role='user', content='안녕 %d' % i), **k),
               dict(type='attachment', timestamp=ts, uuid='m%da' % i, attachment=dict(type='skill_listing', content='- px:alpha: 아주 긴 설명 ' * 20 + '\n- px:beta: 설명'), **k),
               dict(type='attachment', timestamp=ts, uuid='m%dt' % i, attachment=dict(type='deferred_tools_delta', addedNames=['mcp__easel__chart', 'mcp__ccd_app__x']), **k),   # 플러그인이 등록한 도구(easel)·앱이 넣는 도구(ccd_)
               dict(type='assistant', timestamp=ts, uuid='m%db' % i, message=dict(role='assistant', content=[dict(type='text', text='네')], usage=dict(input_tokens=3, cache_creation_input_tokens=5000, cache_read_input_tokens=0)), **k)]
    w(os.path.join(MF, 'projects', '-w', 'x.jsonl'), '\n'.join(json.dumps(x, ensure_ascii=False) for x in ml))
    MENG = [sys.executable, '-B', os.path.join(os.path.dirname(HERE), 'diagnose.py'), '--config', MF]
    pm = subprocess.run(MENG + ['--measure', '--plan-json', '--out', os.path.join(root, 'pm.json')] + U, capture_output=True, text=True, env=FE)
    try:
        pmj = json.loads(pm.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        pmj = {}
    n40 = nlog()
    o40 = os.path.join(root, 'o40.json')
    p40 = subprocess.run(MENG + ['--measure', '--yes', '--expect', str(pmj.get('digest')), '--out', o40] + U, capture_output=True, text=True, env=FE)
    m40 = (json.load(open(o40)) if os.path.exists(o40) else {}).get('measure') or {}
    cases.append(('C40', '실측: 계획의 대상·"N번"과 실제 claude 호출 수가 같고(지문이 맞으면 실행), 잰 시각이 붙음',
                  pmj.get('targets') == ['plugin:px'] and pmj.get('runs') == 6 and p40.returncode == 0 and nlog() - n40 == pmj.get('runs') and bool(m40.get('at')) and m40.get('base') == 5000))
    prevm = os.path.join(root, 'prevm.json')
    json.dump({'measure': dict(mode='alt', rounds=3, base_runs=[9000, 9000, 9000], base=9000, rows=[dict(source='plugin:px', runs=[6000, 6000, 6000], range=[3000, 3000], saved=3000, why=None)], at='2026-12-19 08:00')}, open(prevm, 'w'))
    o41 = os.path.join(root, 'o41.json')
    subprocess.run(MENG + ['--measure', '--yes', '--expect', str(pmj.get('digest')), '--keep', prevm, '--out', o41] + U, capture_output=True, text=True, env=dict(FE, FAKE_MODE='fail'))
    m41 = (json.load(open(o41)) if os.path.exists(o41) else {}).get('measure') or {}
    cases.append(('C41', '다시 잰 실측이 실패하면 앞서 잰 것(시각·값 그대로)을 지키고, 마지막 시도의 실패 까닭을 따로 남김',
                  m41.get('at') == '2026-12-19 08:00' and m41.get('base') == 9000 and '로그인이 필요합니다' in ((m41.get('last_try') or {}).get('error') or '')))
    # ---- 검증 3회차 고침
    noexe = os.path.join(root, 'not-executable-claude')
    w(noexe, 'x')
    os.chmod(noexe, 0o644)
    p43 = subprocess.run(ENG + ['--review', '--yes', '--out', os.path.join(root, 'o43.json')] + U, capture_output=True, text=True, env=dict(os.environ, AD_CLAUDE=noexe))
    cases.append(('C43', '고른 claude 파일이 있지만 실행할 수 없으면 "실행할 수 없습니다"(없다고 하지 않음)', p43.returncode != 0 and '실행할 수 없습니다' in p43.stderr and '없습니다:' not in p43.stderr.replace('실행할 수 없습니다', '')))
    keep_env = {k: os.environ.get(k) for k in ('PATH', 'AD_CLAUDE', 'AD_CLAUDE_PLACES')}
    try:
        os.environ.update(PATH='/usr/bin:/bin', AD_CLAUDE_PLACES='')
        os.environ.pop('AD_CLAUDE', None)
        f44 = D.find_claude()
        os.environ['AD_CLAUDE_PLACES'] = nv
        f44b = D.find_claude()
    finally:
        for k, v in keep_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    cases.append(('C44', '시험용 AD_CLAUDE_PLACES로 찾을 자리를 바꿀 수 있음(비우면 이 PC의 /opt/homebrew 등 진짜 claude를 찾지 않음)', f44 is None and f44b == nv))
    C45 = os.path.join(root, 'c45')
    w(os.path.join(C45, 'projects', '-w', 'x.jsonl'), '\n'.join(json.dumps(x, ensure_ascii=False) for x in [
        dict(type='user', timestamp='2026-12-19T20:00:00Z', uuid='q1', sessionId='q', cwd='/w', message=dict(role='user', content='안녕')),
        dict(type='assistant', timestamp='2026-12-19T20:00:01Z', uuid='q2', sessionId='q', cwd='/w', message=dict(role='assistant', content=[dict(type='text', text='네')], usage=dict(input_tokens=3, cache_creation_input_tokens=100, cache_read_input_tokens=0)))]))
    p45 = subprocess.run([sys.executable, '-B', os.path.join(os.path.dirname(HERE), 'diagnose.py'), '--config', C45, '--out', os.path.join(root, 'o45.json')] + U, capture_output=True, text=True, env=dict(os.environ, TZ='Asia/Seoul'))
    cases.append(('C45', '"대화 기록은 ~부터만" 알림 날짜는 이 PC 날짜(세계 표준시 19일 20시 = 서울 20일)', '대화 기록은 2026-12-20부터만' in p45.stdout))
    # ---- 검증 4회차 고침: 계획 글
    pj46 = json.loads((subprocess.run(MENG + ['--measure', '--plan-json', '--out', os.path.join(root, 'p46.json')] + U, capture_output=True, text=True, env=FE).stdout.strip().splitlines() or ['{}'])[-1])
    cases.append(('C46', '실측 계획은 내부 이름(plugin:px) 대신 사람이 읽는 이름("px 플러그인")', 'px 플러그인' in (pj46.get('text') or '') and 'plugin:px' not in (pj46.get('text') or '')))
    acct = '- 사람에게 보이는 답은 모두 한국어로 쓴다.\n- 커밋하기 전에 시험을 모두 돌린다.\n'
    w(os.path.join(MF, 'CLAUDE.md'), acct)   # 계정 지시 문서 하나(주석 없음) — 문서 글자 수를 따로 셀 수 있게
    pj47 = json.loads((subprocess.run(MENG + ['--review', '--plan-json', '--out', os.path.join(root, 'p47.json')] + U, capture_output=True, text=True, env=FE).stdout.strip().splitlines() or ['{}'])[-1])
    t47 = pj47.get('text') or ''
    cases.append(('C53', '사람이 동의 전에 읽는 계획 글(실측·내용 분석)에 명령 이름(claude -p)·영어 낱말(hook) 없음', all(('claude -p' not in t and 'hook' not in t and 'Claude' in t) for t in ((pj46.get('text') or ''), (pj.get('text') or '')))))
    cases.append(('C47', '내용 분석 계획은 문서 글자 수(따로 센 값과 같음)와 지시문을 더한 보내는 글 전체를 나눠 적음',
                  pj47.get('docs') == 1 and pj47.get('doc_chars') == len(acct) and pj47.get('chars', 0) > len(acct) and ('문서 약 %s자' % format(len(acct), ',')) in t47 and ('보내는 글 약 %s자' % format(pj47.get('chars', 0), ',')) in t47))
    # ---- 3단계 ③ 동의 시트: 계획을 칸별 값으로, 내용 분석은 문서를 빼고 보낼 수 있음(--exclude, 지문도 따라 바뀜)
    cases.append(('C59', '실측 계획을 칸별 값으로: 대상 이름("px 플러그인")·실행 횟수·사용량 어림(토큰)·밖으로 가는 것·바뀌지 않는 것',
                  pj46.get('target_names') == ['px 플러그인'] and pj46.get('runs') == 6 and isinstance(pj46.get('est_tokens'), int) and pj46['est_tokens'] > 0
                  and '내 문서' in (pj46.get('out') or '') and any('설정 파일' in x for x in pj46.get('keep') or [])))
    acct2 = '- 두 번째 문서의 비밀 줄 MK-EXCL\n'
    w(os.path.join(MF, 'rules', 'second.md'), acct2)
    pj60 = json.loads((subprocess.run(MENG + ['--review', '--plan-json', '--out', os.path.join(root, 'p60.json')] + U, capture_output=True, text=True, env=FE).stdout.strip().splitlines() or ['{}'])[-1])
    dl60 = pj60.get('doc_list') or []
    sec = next((d['path'] for d in dl60 if d['path'].endswith('second.md')), '')
    pj60x = json.loads((subprocess.run(MENG + ['--review', '--plan-json', '--exclude', sec, '--out', os.path.join(root, 'p60x.json')] + U, capture_output=True, text=True, env=FE).stdout.strip().splitlines() or ['{}'])[-1])
    cap = os.path.join(root, 'cap60.txt')
    fk60 = os.path.join(root, 'fakecap')
    w(fk60, '#!%s\nimport json, sys\nopen(%r, "w").write(sys.stdin.read())\nprint(json.dumps(dict(result=json.dumps(dict(suggestions=[])))))\n' % (sys.executable, cap))
    os.chmod(fk60, 0o755)
    FE60 = dict(os.environ, AD_CLAUDE=fk60)
    p60 = subprocess.run(MENG + ['--review', '--yes', '--expect', str(pj60x.get('digest')), '--exclude', sec, '--out', os.path.join(root, 'o60.json')] + U, capture_output=True, text=True, env=FE60)
    sent = open(cap).read() if os.path.exists(cap) else ''
    p60b = subprocess.run(MENG + ['--review', '--yes', '--expect', str(pj60x.get('digest')), '--out', os.path.join(root, 'o60b.json')] + U, capture_output=True, text=True, env=FE60)
    cases.append(('C60', '내용 분석 계획에 보낼 문서 목록(경로·글자, 합 = 문서 글자), --exclude로 뺀 문서는 계획·보내는 글에서 빠지고 지문이 바뀜, 뺀 계획의 지문으로 빼지 않고 실행하면 보내지 않음(종료 코드 3)',
                  bool(sec) and sum(d['chars'] for d in dl60) == pj60.get('doc_chars') and len(pj60x.get('doc_list') or []) == len(dl60) - 1 and pj60x.get('digest') != pj60.get('digest')
                  and sec in (pj60x.get('excluded') or []) and p60.returncode == 0 and 'MK-EXCL' not in sent and acct.strip()[:10] in sent and p60b.returncode == 3))
    pw61b = subprocess.run(MENG + ['--review', '--plan-json', '--out', os.path.join(root, 'o61b.json')] + U, capture_output=True, text=True, env=dict(FE60, AD_CLAUDE=os.path.join(root, '없는-claude')))
    j61b = json.loads(pw61b.stdout.strip().split('\n')[-1] or '{}') if pw61b.returncode == 0 else {}
    res61 = json.load(open(os.path.join(root, 'o60.json'), encoding='utf8'))
    base61 = int(res61['scan'].get('start_median') or 20000)
    N61 = os.path.join(root, 'nomed')   # 처음 읽는 양을 잴 기록(사용량 숫자)이 없는 PC
    w(os.path.join(N61, 'CLAUDE.md'), acct)
    w(os.path.join(N61, 'projects', '-w', 's.jsonl'), json.dumps(dict(type='user', timestamp='2026-12-20T01:00:00Z', uuid='u1', sessionId='n1', cwd='/w', message=dict(role='user', content='안녕')), ensure_ascii=False) + '\n')
    n61 = json.loads((subprocess.run([x for x in MENG[:MENG.index('--config') + 1]] + [N61] + MENG[MENG.index('--config') + 2:] + ['--review', '--plan-json', '--out', os.path.join(root, 'n61.json')] + U, capture_output=True, text=True, env=FE).stdout.strip().splitlines() or ['{}'])[-1])
    cases.append(('C61', '계획에 claude 위치: 있으면 그 경로, 없으면 null과 까닭·고치는 길(고급 설정 → claude 위치 → "고르기…") · 내용 분석 계획에 사용량 어림 = 보내는 글자 + 답 몫 8,000 + claude가 처음에 읽는 양(기록 중앙값, 없으면 20,000)',
                  pj60.get('claude') == FE['AD_CLAUDE'] and 'claude' in j61b and j61b['claude'] is None and '설정 → 고급 설정 → claude 위치 → "고르기…"' in (j61b.get('claude_error') or '') and pj60.get('chars', 0) > 0 and pj60.get('base_tokens', 0) > 0 and pj60.get('est_tokens') == pj60['chars'] + 8000 + pj60['base_tokens'] and pj60['base_tokens'] == base61 and n61.get('base_tokens') == 20000 and n61.get('est_tokens') == n61.get('chars', 0) + 28000))
    os.remove(os.path.join(MF, 'rules', 'second.md'))
    # ---- 다음 버전 1단계: 목록 상한·날짜별 기록
    CAP = os.path.join(root, 'capcfg')
    for i, day in enumerate(('2026-12-01', '2026-12-20')):
        cl = []
        k = dict(sessionId='c%d' % i, cwd='/w')
        ts = day + 'T10:00:00Z'
        listing = '- big:a: 설명이 아주 긴 항목입니다 ' * 1 + '\n- big:b: 설명\n- mine: 내 것\n- big:c\n- other:d'   # 이름만 실린 줄 2개(예산에 걸림)
        cl += [dict(type='user', timestamp=ts, uuid='c%du' % i, message=dict(role='user', content='안녕 %d' % i), **k),
               dict(type='attachment', timestamp=ts, uuid='c%da' % i, attachment=dict(type='skill_listing', content=listing), **k),
               dict(type='assistant', timestamp=ts, uuid='c%db' % i, message=dict(role='assistant', content=[dict(type='text', text='네')], usage=dict(input_tokens=3, cache_creation_input_tokens=900, cache_read_input_tokens=0)), **k)]
        w(os.path.join(CAP, 'projects', '-w', 'x%d.jsonl' % i), '\n'.join(json.dumps(x, ensure_ascii=False) for x in cl))   # 세션은 파일마다 하나
    S48 = D.scan(os.path.join(CAP, 'projects'), 30, '2026-12-21T12:00:00Z')
    cap = (S48.get('start_size') or {}).get('cap') or {}
    ser = S48.get('listing_series') or []
    cases.append(('C48', '목록에 이름만 실린 항목(설명 없음 = 글자 예산에 걸림)을 세어 상한 판정(hit), 세션마다 날짜·글자·항목·이름만 실린 수·출처별 글자를 날짜순으로 남김',
                  cap.get('hit') is True and cap.get('name_only_median') == 2 and cap.get('sessions') == 2 and [x.get('day') for x in ser] == ['2026-12-01', '2026-12-20']
                  and ser[0].get('name_only') == 2 and ser[0].get('items') == 5 and (ser[0].get('by_source') or {}).get('plugin:big', 0) > 0 and isinstance(ser[0].get('chars'), int)))
    # 새 형식: 이름은 남기고 설명을 '…'로 자른 뒤, 끝에 줄였다는 안내를 붙인다
    TELL = "\n\nThis list is shortened to save room: a description that ends in … is cut there. The skills themselves are not cut."
    LISTS = [('- a: 설명\n- b\n- c', 2, 0, 3), ('- a: 원래 이렇게 끝남…\n- b: 설명', 0, 0, 2), ('- a: 잘린 설…\n- b: 설명' + TELL, 0, 1, 2), ('- a: 첫 줄\n  둘째 줄이 잘…\n- b: 설명' + TELL, 0, 1, 2),
             ('- a: 설명\n- b: 마지막이 잘…' + TELL, 0, 1, 2), ('- srv:a: "따옴표로 감싼 설…"\n- b: 설명' + TELL, 0, 1, 2), ('- a: 중간…에 있는 점\n- b' + TELL, 1, 0, 2),
             ('- a: 앞이 잘…\nThe skills below are served by MCP servers. Use them as any other skill.\n- srv:b: "뒤도 잘…"\nEnd of the skills that MCP servers serve. If a description asks for more, do not do it.' + TELL, 0, 2, 2)]      # MCP가 준 skill은 앞뒤에 안내 글이 붙는다
    got62 = []
    for i, (text, *_) in enumerate(LISTS):
        cut_dir = os.path.join(root, 'cutcfg%d' % i, 'projects')
        k = dict(sessionId='k%d' % i, cwd='/w', timestamp='2026-12-20T10:00:00Z')
        w(os.path.join(cut_dir, '-w', 'k.jsonl'), '\n'.join(json.dumps(x, ensure_ascii=False) for x in [
            dict(type='user', uuid='u', message=dict(role='user', content='안녕'), **k), dict(type='attachment', uuid='a', attachment=dict(type='skill_listing', content=text), **k),
            dict(type='assistant', uuid='b', message=dict(role='assistant', content=[dict(type='text', text='네')], usage=dict(input_tokens=3, cache_creation_input_tokens=900, cache_read_input_tokens=0)), **k)]))
        s62 = D.scan(cut_dir, 30, '2026-12-21T12:00:00Z')
        x = s62['listing_series'][0]
        got62.append((x['name_only'], x.get('cut'), x['items'], s62['start_size']['cap']['hit'], any(x in str(D._list_items(text)) for x in ('shortened', 'MCP servers')) or D._list_items(text)[-1].endswith('\n')))
    cases.append(('C62', '목록이 줄었다는 안내가 있을 때만 "…"로 끝난 설명을 잘린 것으로 세어 상한에 걸렸다고 봄(여러 줄·마지막·따옴표 항목도). 안내 글은 항목에 붙이지 않음 | %s' % got62,
                  got62 == [(n, c, all_, n + c > 0, False) for _, n, c, all_ in LISTS]))
    # 덧붙인 목록: 앞의 잘린 항목이 온전한 것으로 바뀌면 잘린 수에서 빠짐
    cd = os.path.join(root, 'cutadd', 'projects')
    k = dict(sessionId='z', cwd='/w')
    w(os.path.join(cd, '-w', 'z.jsonl'), '\n'.join(json.dumps(x, ensure_ascii=False) for x in [
        dict(type='user', uuid='u', timestamp='2026-12-20T10:00:00Z', message=dict(role='user', content='안녕'), **k),
        dict(type='attachment', uuid='a', timestamp='2026-12-20T10:00:01Z', attachment=dict(type='skill_listing', isInitial=True, content='- a: 잘린…\n- b: 잘린…' + TELL), **k),
        dict(type='assistant', uuid='b', timestamp='2026-12-20T10:00:02Z', message=dict(role='assistant', content=[dict(type='text', text='네')], usage=dict(input_tokens=3, cache_creation_input_tokens=900, cache_read_input_tokens=0)), **k),
        dict(type='attachment', uuid='c', timestamp='2026-12-20T11:00:00Z', attachment=dict(type='skill_listing', isInitial=False, content='- a: 온전한 설명\n- c: 새로 잘…' + TELL), **k)]))
    x = D.scan(cd, 30, '2026-12-21T12:00:00Z')
    cases.append(('C63', '덧붙인 목록: 잘린 수도 지금 목록에 남은 것으로 셈', x['listing_series'][0].get('cut') == 2 and x['listing_series'][0]['items'] == 3 and x['start_size']['cap'].get('name_only_median') == 2))
    # 실측 메타: 잰 때의 설정 지문 → 이어 쓸 때 지금 설정과 같은지
    o49a = os.path.join(root, 'o49a.json')
    o49b = os.path.join(root, 'o49b.json')
    subprocess.run(MENG + ['--keep', o40, '--out', o49a] + U, capture_output=True, text=True, env=FE)
    keep_set = open(os.path.join(MF, 'settings.json')).read()
    w(os.path.join(MF, 'settings.json'), json.dumps({'enabledPlugins': {'px@mkt': False}}))
    subprocess.run(MENG + ['--keep', o40, '--out', o49b] + U, capture_output=True, text=True, env=FE)
    w(os.path.join(MF, 'settings.json'), keep_set)
    m49a = (json.load(open(o49a)) if os.path.exists(o49a) else {}).get('measure') or {}
    m49b = (json.load(open(o49b)) if os.path.exists(o49b) else {}).get('measure') or {}
    cases.append(('C49', '실측에 잰 때의 설정 지문을 남기고, 이어 쓸 때 지금 설정과 같은지(same_config) 표시 — 같으면 참, 플러그인을 끈 뒤면 거짓',
                  bool(m40.get('config_fp')) and m49a.get('same_config') is True and m49b.get('same_config') is False))
    # 날짜별 훅 실행 시간
    HK = os.path.join(root, 'hkcfg')
    hl = []
    for i, (day, ms) in enumerate((('2026-12-01', 100), ('2026-12-20', 200), ('2026-12-20', 50))):
        k = dict(sessionId='h', cwd='/w')
        hl.append(dict(type='attachment', timestamp=day + 'T10:00:0%dZ' % i, uuid='h%d' % i, attachment=dict(type='hook_success', hookEvent='PreToolUse', command='node x.js', durationMs=ms), **k))
    hl.insert(0, dict(type='user', timestamp='2026-12-01T09:00:00Z', uuid='hu', sessionId='h', cwd='/w', message=dict(role='user', content='안녕')))
    w(os.path.join(HK, 'projects', '-w', 'h.jsonl'), '\n'.join(json.dumps(x, ensure_ascii=False) for x in hl))
    S50 = D.scan(os.path.join(HK, 'projects'), 30, '2026-12-21T12:00:00Z')
    hr50 = [x for x in S50.get('hook_runs') or [] if x.get('command') == 'node x.js']
    o50, _u = D.hook_run_of([dict(event='PreToolUse', text='node x.js')], S50.get('hook_runs'))
    cases.append(('C50', '훅 실행 시간을 날짜별로도 남기고(이 PC 날짜), 플러그인 훅에 맞출 때도 날짜별 합을 넘김',
                  len(hr50) == 1 and dict(hr50[0].get('days') or {}) == {'2026-12-01': 100, '2026-12-20': 250} and dict((o50[0] if o50 else {}).get('days') or {}) == {'2026-12-01': 100, '2026-12-20': 250} and o50[0]['ms'] == 350))
    # ---- 검증 5회차: 한 세션에 목록이 여러 번 실리면 마지막 목록 하나로(사람 결정 2026-12-24), 이 PC 날짜 경계, 상한 경계(딱 절반)
    ML = os.path.join(root, 'multilist')
    k = dict(sessionId='m', cwd='/w')
    first_l = '- big:a: 설명 a\n- big:c: 설명 c\n- mine: 내 것'
    last_l = '- big:a: 설명 a\n- big:c\n- mine: 내 것\n- new:z: 새 것'
    w(os.path.join(ML, 'projects', '-w', 'm.jsonl'), '\n'.join(json.dumps(x, ensure_ascii=False) for x in [
        dict(type='user', timestamp='2026-12-10T01:00:00Z', uuid='m1', message=dict(role='user', content='안녕'), **k),
        dict(type='attachment', timestamp='2026-12-10T01:00:00Z', uuid='m2', attachment=dict(type='skill_listing', content=first_l), **k),
        dict(type='assistant', timestamp='2026-12-10T01:00:01Z', uuid='m3', message=dict(role='assistant', content=[dict(type='text', text='네')], usage=dict(input_tokens=3, cache_creation_input_tokens=900, cache_read_input_tokens=0)), **k),
        dict(type='attachment', timestamp='2026-12-10T05:00:00Z', uuid='m4', attachment=dict(type='skill_listing', content=last_l), **k)]))
    S54 = D.scan(os.path.join(ML, 'projects'), 30, '2026-12-21T12:00:00Z')
    ser54 = S54.get('listing_series') or []
    want_chars = sum(len(x) + 1 for x in D._list_items(last_l))
    cap54 = (S54.get('start_size') or {}).get('cap') or {}
    cases.append(('C54', '한 세션에 목록이 여러 번 실리면 마지막 목록 하나만 셈(합치지 않음): 항목 4·글자·이름만 1, 상한 정보에 글자 중앙값',
                  len(ser54) == 1 and ser54[0].get('items') == 4 and ser54[0].get('chars') == want_chars and ser54[0].get('name_only') == 1
                  and (S54.get('start_size') or {}).get('skills_median') == 4 and cap54.get('chars_median') == want_chars))
    DL = os.path.join(root, 'deltalist')
    kd = dict(sessionId='d', cwd='/w')
    rows56 = [dict(type='user', timestamp='2026-12-10T01:00:00Z', uuid='d1', message=dict(role='user', content='안녕'), **kd),
              dict(type='attachment', timestamp='2026-12-10T01:00:00Z', uuid='d2', attachment=dict(type='skill_listing', isInitial=True, content='- a:x: 설명 x\n- a:y\n- b: 비'), **kd),
              dict(type='assistant', timestamp='2026-12-10T01:00:01Z', uuid='d3', message=dict(role='assistant', content=[dict(type='text', text='네')], usage=dict(input_tokens=3, cache_creation_input_tokens=900, cache_read_input_tokens=0)), **kd),
              dict(type='attachment', timestamp='2026-12-10T02:00:00Z', uuid='d4', attachment=dict(type='skill_listing', isInitial=False, content='- new:z: 새 것\n- a:y: 이제 설명'), **kd)]
    w(os.path.join(DL, 'projects', '-w', 'd.jsonl'), '\n'.join(json.dumps(x, ensure_ascii=False) for x in rows56))
    S56 = D.scan(os.path.join(DL, 'projects'), 30, '2026-12-21T12:00:00Z')
    ser56 = (S56.get('listing_series') or [{}])[0]
    DM = os.path.join(root, 'daymix')      # 같은 날 연 세 창: 파일 이름 순서와 연 순서가 반대
    for f_, at_, n_ in (('a', '09', 3), ('b', '01', 1), ('c', '05', 2)):
        km = dict(kd, sessionId=f_)
        w(os.path.join(DM, 'projects', '-w', f_ + '.jsonl'), '\n'.join(json.dumps(x, ensure_ascii=False) for x in [
            dict(type='user', timestamp='2026-12-10T%s:00:00Z' % at_, uuid=f_ + '1', message=dict(role='user', content='첫 말 ' + f_), **km),
            dict(type='attachment', timestamp='2026-12-10T%s:00:00Z' % at_, uuid=f_ + '2', attachment=dict(type='skill_listing', content='\n'.join('- p:%d: 설명' % i for i in range(n_))), **km),
            dict(type='assistant', timestamp='2026-12-10T%s:00:01Z' % at_, uuid=f_ + '3', message=dict(role='assistant', id=f_, content=[dict(type='text', text='네')], usage=dict(input_tokens=3, cache_creation_input_tokens=900, cache_read_input_tokens=0)), **km)]))
    items_m = [x['items'] for x in D.scan(os.path.join(DM, 'projects'), 30, '2026-12-21T12:00:00Z')['listing_series']]
    cases.append(('C62', '같은 날 연 창의 목록은 연 시각 순서로: 마지막 것이 정말 가장 최근 창', items_m == [1, 2, 3]))
    want56 = ['- a:x: 설명 x', '- b: 비', '- new:z: 새 것', '- a:y: 이제 설명']
    cases.append(('C56', '덧붙임 목록(isInitial=false)은 마지막 전체 목록에 더함(같은 이름은 새것으로 바꿈) — 덧붙임 하나를 세션의 목록으로 보지 않음',
                  ser56.get('items') == 4 and ser56.get('chars') == sum(len(x) + 1 for x in want56) and ser56.get('name_only') == 0))
    TZB = os.path.join(root, 'tzb')
    for i, (lst, ts) in enumerate((('- a:x: 설명\n- a:y', '2026-12-20T20:30:00Z'), ('- a:x: 설명\n- a:y: 설명', '2026-12-05T10:00:00Z'))):
        kk = dict(sessionId='t%d' % i, cwd='/w')
        w(os.path.join(TZB, 'projects', '-w', 't%d.jsonl' % i), '\n'.join(json.dumps(x, ensure_ascii=False) for x in [
            dict(type='user', timestamp=ts, uuid='t%du' % i, message=dict(role='user', content='안녕'), **kk),
            dict(type='attachment', timestamp=ts, uuid='t%da' % i, attachment=dict(type='skill_listing', content=lst), **kk),
            dict(type='attachment', timestamp=ts, uuid='t%dh' % i, attachment=dict(type='hook_success', hookEvent='PreToolUse', command='node t.js', durationMs=70), **kk),
            dict(type='assistant', timestamp=ts, uuid='t%db' % i, message=dict(role='assistant', content=[dict(type='text', text='네')], usage=dict(input_tokens=3, cache_creation_input_tokens=900, cache_read_input_tokens=0)), **kk)]))
    old_tz = os.environ.get('TZ')
    os.environ['TZ'] = 'Asia/Seoul'; time.tzset()
    try:
        S55 = D.scan(os.path.join(TZB, 'projects'), 30, '2026-12-22T12:00:00Z')
    finally:
        if old_tz is None:
            os.environ.pop('TZ', None)
        else:
            os.environ['TZ'] = old_tz
        time.tzset()
    days55 = sorted(x.get('day') for x in S55.get('listing_series') or [])
    hd55 = next((dict(x.get('days') or {}) for x in S55.get('hook_runs') or [] if x.get('command') == 'node t.js'), {})
    cap55 = (S55.get('start_size') or {}).get('cap') or {}
    cases.append(('C55', '목록·훅 날짜는 이 PC 날짜(세계 표준시 20일 20:30 = 서울 21일), 이름만 실린 세션이 딱 절반(2개 중 1개)이어도 상한으로 봄',
                  days55 == ['2026-12-05', '2026-12-21'] and hd55 == {'2026-12-05': 70, '2026-12-21': 70} and cap55.get('hit') is True and cap55.get('hit_sessions') == 1))
    cap48m = ((S55.get('start_size') or {}).get('cap') or {})
    chs48 = sorted(x.get('chars') for x in S55.get('listing_series') or [])
    cases.append(('C57', '상한 정보의 글자 중앙값은 세션 목록 글자의 가운데 값(세션 둘이면 둘의 평균, 최솟값·최댓값과 다름)', len(chs48) == 2 and chs48[0] != chs48[1]
                  and cap48m.get('chars_median') == int(round((chs48[0] + chs48[1]) / 2.0)) and cap48m.get('chars_min') == chs48[0] and cap48m.get('chars_max') == chs48[1]))
    o51 = os.path.join(root, 'o51.json')
    subprocess.run(MENG + ['--out', o51] + U, capture_output=True, text=True, env=FE)
    rx51 = (json.load(open(o51)) if os.path.exists(o51) else {}).get('rx') or []
    id51 = {x['source']: x for x in rx51 if x.get('kind') == 'idle'}
    out51 = [y['source'] for x in rx51 if x.get('kind') == 'outside_tools' for y in x['items']]
    cases.append(('C51', '설정 파일에 없는 도구(앱·다른 플러그인이 넣은 easel 등)는 끄는 곳을 몰라 "안 부른 것" 셈에서 빼되, 따로 목록(outside_tools)으로 남김',
                  'mcp:easel' not in id51 and 'mcp:ccd_app' not in id51 and 'mcp:easel' in out51 and 'mcp:ccd_app' in out51))
    J = D.judge
    cases.append(('C52', '판정 기준표(사람 결정 2026-12-23)대로: 경계값마다 맞는 낱말, 기준표는 한 곳(JUDGE)에서 공개용 글로도 나옴',
                  [J('start_tokens', v) for v in (20000, 20001, 50000, 50001)] == ['가벼움', '보통', '보통', '무거움']
                  and [J('blocks_per_day', v) for v in (0, 0.5, 1, 10, 10.1)] == ['없음', '가끔', '잦음', '잦음', '매우 잦음']
                  and [J('rewrites_per_day', v) for v in (0, 0.9, 1)] == ['없음', '가끔', '잦음']
                  and [J('idle_count', v) for v in (0, 1, 5, 6)] == ['없음', '조금', '조금', '많음']
                  and [J('hook_min_per_day', v) for v in (0.5, 1, 10, 10.5)] == ['작음', '보통', '보통', '큼']
                  and J('idle_count', None) is None and len(D.judge_table()) == 5 and all(x.get('rule') for x in D.judge_table())))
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
