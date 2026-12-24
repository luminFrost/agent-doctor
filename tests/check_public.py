#!/usr/bin/env python3
"""공개 전 개인정보 시험: git에 올라갈 파일(git ls-files)에서 개인 경로·개인 메일·이 PC에만 있는 낱말을 찾는다.
  python3 tests/check_public.py            → 찾으면 파일:줄을 보이고 종료 코드 1
이 PC에만 있는 낱말(사용자 이름·회사 이름 등)은 저장소 밖 ~/.config/agent-doctor/private-words.txt 에 한 줄에 하나씩 둔다
(그 목록 자체가 공개되면 안 되므로). 없으면 일반 규칙만 본다."""
import os, re, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORDS = os.environ.get('PRIVATE_WORDS', os.path.expanduser('~/.config/agent-doctor/private-words.txt'))
RULES = [
    ('개인 경로', re.compile(r'/Users/[A-Za-z][\w.-]*|/home/[a-z][\w.-]*')),
    ('개인 메일', re.compile(r'\b(?!noreply@anthropic\.com\b)[\w.+-]+@(?!users\.noreply\.github\.com|example\.(?:com|org))[\w-]+\.[\w.]+')),
]


def files():
    out = subprocess.run(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [f for f in out.split('\0') if f and f != 'app/package-lock.json']  # 잠금 파일은 공개 패키지 주소뿐


def main():
    words = []
    if os.path.isfile(WORDS):
        words = [w.strip() for w in open(WORDS, encoding='utf8') if w.strip() and not w.startswith('#')]
    hits = []
    fs = files()
    for f in fs:
        try:
            lines = open(os.path.join(ROOT, f), encoding='utf8').read().split('\n')
        except (UnicodeDecodeError, OSError):
            continue
        for i, l in enumerate(lines, 1):
            for name, rx in RULES:
                m = rx.search(l)
                if m:
                    hits.append(f'{f}:{i}  {name}: {m.group(0)}')
            for w in words:
                if w.lower() in l.lower():
                    hits.append(f'{f}:{i}  이 PC의 낱말: {w}')
    for h in hits:
        print(h)
    print(f'공개 파일 {len(fs)}개 · 이 PC 낱말 {len(words)}개 · 찾음 {len(hits)}건')
    return 1 if hits else 0


if __name__ == '__main__':
    sys.exit(main())
