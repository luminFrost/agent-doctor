#!/usr/bin/env python3
"""문서 시험: README(짧은 소개)와 사용 안내(docs/GUIDE.md)는 앱 사용자 순서로,
필요한 사실(받는 곳·두 이름·처음 열기·데이터 폴더·밖으로 보내지 않음)이 있고, 옛 문구가 없고, 상대 링크가 모두 있는 파일을 가리키는지.
  python3 tests/check_docs.py   → 하나라도 실패하면 종료 코드 1"""
import json, os, re, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
rd = lambda p: open(os.path.join(ROOT, p), encoding='utf8').read() if os.path.exists(os.path.join(ROOT, p)) else ''


def main():
    rm, dev, gd, log = rd('README.md'), rd('docs/DEVELOP.md'), rd('docs/GUIDE.md'), rd('CHANGELOG.md')
    pkg = json.load(open(os.path.join(ROOT, 'app', 'package.json'), encoding='utf8'))
    repo = pkg['repository'].replace('github:', '')
    res = []
    for i, name, txt, order in (('D1', 'README', rm, ['/doctor가 해 주지 않는 세 가지', '/doctor와 함께 쓰기', '받기와 설치', '쓰는 법', '업데이트', '문제 알리기', '지우기']),
                                ('D1b', '사용 안내(docs/GUIDE.md)', gd, ['검사', '개선 항목 보기', '고치기', '작업 기록', '시간 분석', '규칙 관리', '진단서', '저장 공간'])):
        heads = re.findall(r'^## (.+)$', txt, re.M)
        pos = [next((k for k, h in enumerate(heads) if h.startswith(o)), -1) for o in order]
        res.append((i, name + ' 절이 사용자 순서: ' + ' → '.join(order), all(p >= 0 for p in pos) and pos == sorted(pos), str(heads)))
    need = {'받는 곳': f'https://github.com/{repo}/releases/latest', '설치 파일 이름': 'agent-doctor-', 'Finder 이름': 'Agent Doctor',
            '화면 이름': 'AI 설정 진단', '처음 열기': '그래도 열기', '데이터 폴더': '~/Library/Application Support/Agent Doctor',
            '밖으로 보내지 않음': '밖으로 보내지 않', '동의할 때만 Claude로 보냄(진단서 내용 분석·실측)': '동의해야 Claude로 보냅니다', '인터넷 쓰는 때': '업데이트 확인', '비공식': '공식 도구가 아닙니다', '개발자 문서': 'docs/DEVELOP.md', '사용 안내': 'docs/GUIDE.md', '바뀐 것': 'CHANGELOG.md'}
    cmd = pkg.get('installCommand', '')
    need['설치 명령(app/package.json installCommand)'] = cmd or '설치 명령이 package.json에 없음'
    script = re.search(r'/main/([\w.-]+\.sh)', cmd)
    if not (cmd.startswith(f'curl -fsSL https://raw.githubusercontent.com/{repo}/main/') and script and os.path.exists(os.path.join(ROOT, script.group(1)))
            and cmd in rd(script.group(1)) if script else False):
        need['설치 명령이 이 저장소 main의 스크립트를 가리키고 그 스크립트 머리에 같은 명령'] = '\0없음'
    miss = [k for k, v in need.items() if v not in rm]
    res.append(('D2', 'README에 필요한 사실: ' + ', '.join(need), not miss, '빠짐: ' + ', '.join(miss)))
    stale = ['C1~C5', '몇 초', '3초', '설치할 것은 없다', 'report.md, data.json', 'agent-doctor-report/', '체크하고, 만들어진 할 일']
    found = [s for s in stale if s in rm or s in dev or s in gd]
    res.append(('D3', '옛 문구 없음: ' + ', '.join(stale), not found, '남음: ' + ', '.join(found)))
    bad = []
    for name, txt in (('README.md', rm), ('docs/DEVELOP.md', dev), ('docs/GUIDE.md', gd), ('CHANGELOG.md', log)):
        base = os.path.dirname(os.path.join(ROOT, name))
        for link in re.findall(r'\]\(([^)#]+)(?:#[^)]*)?\)', txt):
            if not re.match(r'[a-z]+://', link) and not os.path.exists(os.path.normpath(os.path.join(base, link))):
                bad.append(f'{name} → {link}')
    res.append(('D4', 'README·사용 안내·개발자 문서·바뀐 것의 상대 링크가 모두 있는 파일을 가리킴', bool(dev) and not bad, '; '.join(bad[:3]) or ('개발자 문서 없음' if not dev else '')))
    devneed = ['명령줄', '점검 기준', '시험', '내보내기', 'release.sh', 'run_golden.py']
    res.append(('D5', '개발자 문서(docs/DEVELOP.md)에 명령줄·점검 기준·시험·내보내기', bool(dev) and all(k in dev for k in devneed), '빠짐: ' + ', '.join(k for k in devneed if k not in dev)))
    # 부르는 말(0.9.0): 옛말이 앱·진단서·지시서·문서·시험 어디에도 남지 않게. 띄어쓰기가 달라도 잡는다
    old_words = re.compile(r'고칠\s*곳|고칠\s*계획|고칠\s*것|예외\s*목록|계속\s*무시|진단서만\s*다시|오늘의\s*결론'
                           r'|\*\*(?:다시 말한 것|잃은 시간|이번 주 한 일|한 일|점검)\*\*|바꿔 달라는 말 복사'
                           r'|개선할 점|숨긴 항목|시간 아끼기|되찾은 시간|규칙 만들기|같은 말 줄이기|이미 줄인 것|낱말 풀이|커밋 없이 한 일')   # 메뉴 이름은 명사로(0.18.2)
    left = []
    for f in subprocess.run(['git', 'ls-files', '-co', '--exclude-standard'], cwd=ROOT, capture_output=True, text=True).stdout.splitlines():
        if f in ('tests/check_docs.py', 'tests/expected_ids.txt') or not f.endswith(('.md', '.py', '.js', '.cjs', '.html', '.css', '.sh', '.yml', '.json')) or not os.path.exists(os.path.join(ROOT, f)):
            continue
        left += [f'{f}:{n}' for n, line in enumerate(rd(f).split('\n'), 1) if old_words.search(line)]
    res.append(('D6', '옛말(고칠 곳·고칠 계획·예외 목록·계속 무시 등)이 어디에도 남지 않음', not left, f'{len(left)}곳: ' + ', '.join(left[:60])))
    vers = re.findall(r'^- \*\*(\d+\.\d+\.\d+)\*\* \(\d{4}-\d{2}-\d{2}\) — (.+)$', log, re.M)
    nums = [tuple(map(int, v.split('.'))) for v, _ in vers]
    res.append(('D7', '바뀐 것(CHANGELOG.md): 버전마다 한 줄, 맨 위가 지금 버전, 새것부터 순서대로, 한 줄은 60자 안(릴리스 제목으로도 씀)',
                bool(vers) and vers[0][0] == pkg['version'] and nums == sorted(set(nums), reverse=True) and len(vers) == len(re.findall(r'^- ', log, re.M)) and all(len(t) <= 60 for _, t in vers), str(vers[:1]) + str([v for v, t in vers if len(t) > 60])))
    for i, d, ok, note in res:
        print(f"{'통과' if ok else '실패'}  {i}  {d}  ({note if not ok else ''})")
    print(f'\n통과 {sum(1 for x in res if x[2])} / {len(res)}')
    return 0 if all(x[2] for x in res) else 1


if __name__ == '__main__':
    sys.exit(main())
