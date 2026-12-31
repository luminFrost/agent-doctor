# agent-doctor

Claude Code 설정·규칙·문서를 검사하는 Mac 앱. 파이썬 엔진(표준 라이브러리만, 3.9 이상)과 Electron 화면.

## 시작과 끝
- 시작: `docs/plan/STATUS.md`(이 PC에만 있음)를 읽고 `python3 tests/run_all.py`가 "정상"인지 본다.
- 끝: 같은 시험을 다시 돌리고 `STATUS.md`를 지금 상태로 고쳐 쓴다. 까닭과 이력은 `docs/plan/diagnose-decisions.md`에 적는다.

## 지킬 것
- 앱이 보이는 숫자·안내는 실제 기록과 맞는지 확인한 뒤 사람에게 전한다.
- 시험을 먼저 쓰고, 고친 줄을 일부러 되돌려 시험이 잡는지 본다.
- `main`에 직접 올리지 않는다. 병합과 내보내기는 사람이 한다.
- 앱 창 시험(`tests/app_e2e.py`)과 유료 `claude` 실행은 먼저 묻는다.
- 공개 저장소다. 실제 프로젝트 이름·개인 경로·대화 내용·측정값을 넣지 않는다.
- 사람의 앱 자료와 `~/.claude`는 읽기만 한다. 시험은 사본으로 한다.
- 화면 글은 쉬운 한국어로 짧게, 메뉴와 제목은 명사로 쓴다.
- 독립 검증은 `.claude/agents/independent-verifier.md`에 맡긴다. 관점·커밋 범위·기준·할 일·결과 자리만 준다.

구성·시험·내보내기: `docs/DEVELOP.md`
