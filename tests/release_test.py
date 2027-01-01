#!/usr/bin/env python3
"""내보내기 스크립트(tools/release.sh) 시험: 저장소를 임시로 복제해 --dry-run으로 돌린다(실제 Release를 만들지 않음).
  python3 tests/release_test.py   → 하나라도 실패하면 종료 코드 1"""
import json, os, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def clone(tmp, name):
    d = os.path.join(tmp, name)
    subprocess.run(['git', 'clone', '-q', '--no-tags', ROOT, d], check=True)
    subprocess.run(['git', '-C', d, 'config', 'user.email', 'test@example.com'], check=True)
    subprocess.run(['git', '-C', d, 'config', 'user.name', 'test'], check=True)
    subprocess.run(['git', '-C', d, 'remote', 'set-url', 'origin', 'https://github.com/me/mine.git'], check=True)
    set_url(d, 'https://relay.example.com/')      # 아직 받는 곳을 만들지 않은 저장소에서도 나머지 단계를 시험한다
    return d


def set_url(d, url):
    p = os.path.join(d, 'app', 'package.json')
    j = json.load(open(p, encoding='utf8'))
    j['feedback']['url'] = url
    with open(p, 'w', encoding='utf8') as f:
        f.write(json.dumps(j, ensure_ascii=False, indent=2) + '\n')
    subprocess.run(['git', '-C', d, 'commit', '-qam', '받는 곳', '--allow-empty'], check=True)


def rel(d, *args, **env):
    return subprocess.run(['bash', os.path.join(d, 'tools', 'release.sh'), '--dry-run', '--no-tests', '--no-build', *args], cwd=d, capture_output=True, text=True, env=dict(os.environ, **env))


def main():
    res = []
    ver = json.load(open(os.path.join(ROOT, 'app', 'package.json'), encoding='utf8'))['version']
    with tempfile.TemporaryDirectory() as tmp:
        notes = os.path.join(tmp, 'notes.md')
        open(notes, 'w', encoding='utf8').write('- 바뀐 것 한 줄\n')
        d = clone(tmp, 'ok')
        r = rel(d, '--notes', notes)
        res.append(('R1', '깨끗한 저장소: 통과하고 만들 Release(태그 v버전, 자산 agent-doctor-버전-arm64.dmg)를 보여 줌', r.returncode == 0 and f'v{ver}' in r.stdout and f'agent-doctor-{ver}-arm64.dmg' in r.stdout, (r.stdout + r.stderr).strip()[-160:]))
        line = next((l for l in open(os.path.join(ROOT, 'CHANGELOG.md'), encoding='utf8') if l.startswith(f'- **{ver}**')), '') if os.path.exists(os.path.join(ROOT, 'CHANGELOG.md')) else ''
        want = f"{ver} — {line.split(' — ', 1)[-1].strip()}"
        res.append(('R6', 'Release 제목은 "버전 — 한 줄 요약"(CHANGELOG.md의 그 버전 줄)', bool(line) and f'--title {want} --notes-file' in r.stdout, r.stdout.strip()[-200:]))
        r = rel(d, '--notes', notes, GH_REPO='me/other')
        res.append(('R9', '터미널에 다른 저장소가 정해져 있어도(GH_REPO) 이 저장소에 올림', r.returncode == 0 and '-R me/mine ' in r.stdout, r.stdout.strip()[-200:]))
        subprocess.run(['git', '-C', d, 'remote', 'set-url', 'origin', 'https://example.com/x'], check=True)
        r = rel(d, '--notes', notes)
        res.append(('R10', '올릴 GitHub 저장소를 알 수 없으면 멈춤', r.returncode != 0 and '저장소' in r.stderr, r.stderr.strip()[-120:]))
        open(os.path.join(d, 'README.md'), 'a', encoding='utf8').write('\n고치다 만 줄\n')
        r = rel(d, '--notes', notes)
        res.append(('R2', '커밋하지 않은 고침이 있으면 멈춤', r.returncode != 0 and '커밋' in r.stderr, r.stderr.strip()[-120:]))
        d = clone(tmp, 'ver')
        p = os.path.join(d, 'app', 'package.json')
        txt = open(p, encoding='utf8').read()  # 먼저 읽고 쓴다(쓰기로 열면 비워짐)
        assert f'"version": "{ver}"' in txt
        open(p, 'w', encoding='utf8').write(txt.replace(f'"version": "{ver}"', '"version": "9.9.9"'))
        subprocess.run(['git', '-C', d, 'commit', '-qam', '버전 어긋남'], check=True)
        r = rel(d, '--notes', notes)
        res.append(('R3', '엔진·앱·잠금 파일 버전이 어긋나면 멈춤', r.returncode != 0 and '버전' in r.stderr, r.stderr.strip()[-120:]))
        d = clone(tmp, 'nourl')
        set_url(d, '')
        r = rel(d, '--notes', notes)
        res.append(('R8', '의견을 받는 곳의 주소가 없으면 멈춤', r.returncode != 0 and '의견을 받는 곳' in r.stderr, r.stderr.strip()[-120:]))
        d = clone(tmp, 'nonotes')
        r = rel(d)
        res.append(('R4', '바뀐 것 메모(--notes)가 없으면 멈춤', r.returncode != 0 and '바뀐 것' in r.stderr, r.stderr.strip()[-120:]))
        d = clone(tmp, 'nolog')
        p = os.path.join(d, 'CHANGELOG.md')
        rows = [l for l in open(p, encoding='utf8') if not l.startswith(f'- **{ver}**')] if os.path.exists(p) else []
        open(p, 'w', encoding='utf8').writelines(rows + ['\n'])
        subprocess.run(['git', '-C', d, 'add', '-A'], check=True)
        subprocess.run(['git', '-C', d, 'commit', '-qm', '요약 빠짐'], check=True)
        r = rel(d, '--notes', notes)
        res.append(('R7', 'CHANGELOG.md에 그 버전 줄이 없으면 멈춤', r.returncode != 0 and 'CHANGELOG' in r.stderr, r.stderr.strip()[-120:]))
        d = clone(tmp, 'tag')
        subprocess.run(['git', '-C', d, 'tag', f'v{ver}'], check=True)
        r = rel(d, '--notes', notes)
        res.append(('R5', '같은 판의 태그가 이미 있으면 멈춤(같은 판을 두 번 내지 않음)', r.returncode != 0 and '이미' in r.stderr, r.stderr.strip()[-120:]))
    for i, d_, ok, note in res:
        print(f"{'통과' if ok else '실패'}  {i}  {d_}  ({note})")
    print(f'\n통과 {sum(1 for x in res if x[2])} / {len(res)}')
    return 0 if all(x[2] for x in res) else 1


if __name__ == '__main__':
    sys.exit(main())
