#!/usr/bin/env python3
"""문서 시험: README는 앱 사용자 순서(받기 → 열기 → 검사 → 고치기 → 업데이트 → 문제 알리기 → 지우기)로,
필요한 사실(받는 곳·두 이름·처음 열기·데이터 폴더·밖으로 보내지 않음)이 있고, 옛 문구가 없고, 상대 링크가 모두 있는 파일을 가리키는지.
  python3 tests/check_docs.py   → 하나라도 실패하면 종료 코드 1"""
import json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
rd = lambda p: open(os.path.join(ROOT, p), encoding='utf8').read() if os.path.exists(os.path.join(ROOT, p)) else ''


def main():
    rm, dev = rd('README.md'), rd('docs/DEVELOP.md')
    pkg = json.load(open(os.path.join(ROOT, 'app', 'package.json'), encoding='utf8'))
    repo = pkg['repository'].replace('github:', '')
    heads = re.findall(r'^## (.+)$', rm, re.M)
    order = ['쓸 수 있는 PC', '받기와 설치', '검사', '고칠 곳 목록 보기', '고치기', '진단서', '업데이트', '문제 알리기', '지우기']
    pos = [next((i for i, h in enumerate(heads) if h.startswith(o)), -1) for o in order]
    res = []
    res.append(('D1', 'README 절이 사용자 순서: ' + ' → '.join(order), all(p >= 0 for p in pos) and pos == sorted(pos), str(heads)))
    need = {'받는 곳': f'https://github.com/{repo}/releases/latest', '설치 파일 이름': 'agent-doctor-', 'Finder 이름': 'Agent Doctor',
            '화면 이름': 'AI 설정 진단', '처음 열기': '그래도 열기', '데이터 폴더': '~/Library/Application Support/Agent Doctor',
            '밖으로 보내지 않음': '밖으로 보내지 않', '동의할 때만 Claude로 보냄(진단서 내용 분석·실측)': '동의해야 Claude로 보냅니다', '인터넷 쓰는 때': '업데이트 확인', '비공식': '공식 도구가 아닙니다', '개발자 문서': 'docs/DEVELOP.md'}
    cmd = pkg.get('installCommand', '')
    need['설치 명령(app/package.json installCommand)'] = cmd or '설치 명령이 package.json에 없음'
    script = re.search(r'/main/([\w.-]+\.sh)', cmd)
    if not (cmd.startswith(f'curl -fsSL https://raw.githubusercontent.com/{repo}/main/') and script and os.path.exists(os.path.join(ROOT, script.group(1)))
            and cmd in rd(script.group(1)) if script else False):
        need['설치 명령이 이 저장소 main의 스크립트를 가리키고 그 스크립트 머리에 같은 명령'] = '\0없음'
    miss = [k for k, v in need.items() if v not in rm]
    res.append(('D2', 'README에 필요한 사실: ' + ', '.join(need), not miss, '빠짐: ' + ', '.join(miss)))
    stale = ['C1~C5', '몇 초', '3초', '설치할 것은 없다', 'report.md, data.json', 'agent-doctor-report/', '체크하고, 만들어진 할 일']
    found = [s for s in stale if s in rm or s in dev]
    res.append(('D3', '옛 문구 없음: ' + ', '.join(stale), not found, '남음: ' + ', '.join(found)))
    bad = []
    for name, txt in (('README.md', rm), ('docs/DEVELOP.md', dev)):
        base = os.path.dirname(os.path.join(ROOT, name))
        for link in re.findall(r'\]\(([^)#]+)(?:#[^)]*)?\)', txt):
            if not re.match(r'[a-z]+://', link) and not os.path.exists(os.path.normpath(os.path.join(base, link))):
                bad.append(f'{name} → {link}')
    res.append(('D4', 'README·개발자 문서의 상대 링크가 모두 있는 파일을 가리킴', bool(dev) and not bad, '; '.join(bad[:3]) or ('개발자 문서 없음' if not dev else '')))
    devneed = ['명령줄', '점검 기준', '시험', '내보내기', 'release.sh', 'run_golden.py']
    res.append(('D5', '개발자 문서(docs/DEVELOP.md)에 명령줄·점검 기준·시험·내보내기', bool(dev) and all(k in dev for k in devneed), '빠짐: ' + ', '.join(k for k in devneed if k not in dev)))
    for i, d, ok, note in res:
        print(f"{'통과' if ok else '실패'}  {i}  {d}  ({note if not ok else ''})")
    print(f'\n통과 {sum(1 for x in res if x[2])} / {len(res)}')
    return 0 if all(x[2] for x in res) else 1


if __name__ == '__main__':
    sys.exit(main())
