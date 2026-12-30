#!/usr/bin/env python3
"""작업을 시작할 때와 끝낼 때 한 번: 저장소 상태와 창 없는 시험 전부를 돌려 "정상"인지 한 줄로 말한다.
  python3 tests/run_all.py            → 모두 통과하면 종료 코드 0. 약 2분
  python3 tests/run_all.py docs gains → 이름에 이 글자가 든 시험만
앱 창을 띄우는 시험(app_e2e.py)과 커밋 뒤에만 되는 시험(release_test.py)은 들어 있지 않다."""
import json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = ['run_ui', 'run_golden', 'run_gains', 'run_structure', 'run_content', 'run_report', 'run_diagnose', 'run_repeats', 'run_keep', 'run_docs', 'run_layout', 'run_accuracy', 'run_worklog', 'run_handoff', 'check_docs', 'check_public', 'e2e_install', 'install_app_test']
OLD = ['run_gains', 'run_keep', 'run_docs', 'run_layout', 'run_accuracy']      # Mac 기본 파이썬(3.9)에서도
JS = ['verdict_test', 'since_test', 'tidy_test', 'week_test', 'airesult_test', 'claudelink_test', 'feedback_test']


def git(*a):
    return subprocess.run(['git', *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def versions():
    engine = re.search(r"^VERSION = ['\"]([^'\"]+)", open(ROOT + '/agent_doctor.py', encoding='utf8').read(), re.M)
    lock = json.load(open(ROOT + '/app/package-lock.json', encoding='utf8'))
    return [engine and engine.group(1), json.load(open(ROOT + '/app/package.json', encoding='utf8'))['version'], lock['version'], lock['packages']['']['version']]


def run(job):
    p = subprocess.run(job[1], cwd=ROOT, capture_output=True, text=True)
    lines = (p.stdout + p.stderr).strip().splitlines()
    bad = [x[:400] for x in lines if x.startswith(('✗', '실패')) or 'Error' in x][:4] or lines[-3:]
    return job[0], p.returncode, (lines or [''])[-1][:80], bad


def main():
    jobs = [(n, [sys.executable, '-B', 'tests/%s.py' % n]) for n in PY] + [(n + ' (3.9)', ['/usr/bin/python3', '-B', 'tests/%s.py' % n]) for n in OLD] + [(n, ['node', 'tests/%s.cjs' % n]) for n in JS]
    if sys.argv[1:]:
        jobs = [j for j in jobs if any(a in j[0] for a in sys.argv[1:])]
    if not jobs:
        sys.exit('그런 이름의 시험이 없습니다.')
    v, dirty = versions(), git('status', '--short').splitlines()
    print('가지 %s · 마지막 커밋 %s · 커밋 안 한 파일 %d개 · 버전 %s' % (git('branch', '--show-current'), git('log', '-1', '--format=%h'), len(dirty), v[0]))
    fail = [] if len(set(v)) == 1 else ['버전이 서로 다름 %s' % v]
    with ThreadPoolExecutor(4) as ex:
        for name, code, last, bad in ex.map(run, jobs):
            print('%s %s · %s' % ('실패' if code else '통과', name, last), flush=True)
            if code:
                fail.append(name)
                print(*('     ' + b for b in bad), sep='\n')
    print('정상: 시험 %d개 모두 통과' % len(jobs) if not fail else '정상 아님: ' + ', '.join(fail))
    return 1 if fail else 0


if __name__ == '__main__':
    sys.exit(main())
