#!/usr/bin/env python3
"""엔진을 그대로 돌리되, 엔진이 디스크에서 건드린 경로를 기록한다(정답 시험 U68).
macOS는 문서·데스크톱·다운로드 폴더 안을 건드리면(파일 정보 보기·목록·열기·git -C) 앱 몫으로 접근 허용 창을 띄운다.
  python3 tests/tcc_spy.py <기록 파일> <엔진 경로> [엔진 인자…]   → 기록 파일에 건드린 경로가 한 줄에 하나"""
import builtins, os, runpy, subprocess, sys

log_path, engine = sys.argv[1], sys.argv[2]
touched = []


def rec(p):
    try:
        touched.append(os.fsdecode(p) if not isinstance(p, int) else '')
    except Exception:
        pass


def wrap(mod, name):
    orig = getattr(mod, name)

    def f(p=None, *a, **k):
        if p is not None:
            rec(p)
        return orig(p, *a, **k) if p is not None else orig(*a, **k)
    setattr(mod, name, f)


for n in ('stat', 'lstat', 'listdir', 'scandir', 'access'):
    wrap(os, n)
_open = builtins.open
builtins.open = lambda p, *a, **k: (rec(p), _open(p, *a, **k))[1]
_run = subprocess.run


def run(args, *a, **k):
    if isinstance(args, (list, tuple)) and '-C' in args:
        rec(args[list(args).index('-C') + 1])
    return _run(args, *a, **k)


subprocess.run = run
sys.argv = [engine] + sys.argv[3:]
sys.path.insert(0, os.path.dirname(os.path.abspath(engine)))  # 엔진이 옆의 structure.py를 가져온다
try:
    runpy.run_path(engine, run_name='__main__')
except SystemExit:
    pass
finally:
    with _open(log_path, 'w', encoding='utf8') as fh:
        fh.write('\n'.join(t for t in touched if t))
