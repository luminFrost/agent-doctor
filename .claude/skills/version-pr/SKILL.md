---
name: version-pr
description: agent-doctor의 새 버전을 시험하고 앱을 묶어 PR로 올리는 절차. "돌리고 올려", "PR 올려", "새 버전 올려"라고 할 때 쓴다. 병합과 내보내기는 하지 않는다.
---

# 새 버전 올리기

차례대로 한다. 한 단계라도 실패하면 거기서 멈추고, 까닭을 고친 뒤 그 단계부터 다시 한다. 시험마다 보는 것은 `docs/DEVELOP.md`의 "시험"에 있다.

1. **맞추기:** 버전 세 곳(`agent_doctor.py`, `app/package.json`, `app/package-lock.json` 앞부분의 두 줄), `CHANGELOG.md` 한 줄, `docs/GUIDE.md`, 내보낼 때 쓸 `docs/plan/release-<버전>.md`.
2. **창 없는 시험:** 화면을 고쳤으면 `python3 tests/run_ui.py`부터. 그다음 `python3 tests/run_all.py`가 "정상"이어야 한다.
3. **앱 묶기:** `cd app && npm run dist`
4. **앱 창 시험:** `python3 -B tests/app_e2e.py --packaged`. 2~3분 걸리고 도는 동안 복사·붙여넣기를 못 하므로 먼저 묻는다. "돌리고 올려"처럼 이미 돌리라고 했으면 묻지 않는다. 끝난 뒤 앱이나 엔진을 고쳤으면 2번부터 다시 하고, 다시 돌리지 않은 시험은 PR에 그렇게 적는다.
5. **커밋:** `main`이 아닌 가지에서. 제목은 `<버전> — <한 줄>`. 커밋한 뒤 `python3 tests/release_test.py`와 `python3 tests/check_public.py`.
6. **올리기:** `git push -u origin <가지>`, `gh pr create`. 올리라는 말이 없었으면 먼저 묻는다. 본문에는 바뀐 것, 돌린 시험과 결과, 아직 모르는 것을 적는다. 공개 저장소이니 실제 프로젝트 이름과 개인 경로를 넣지 않는다.
7. **확인:** `gh pr checks <번호> --watch`는 뒤에서 돌리고, `gh pr view <번호> --json mergeable,mergeStateStatus`로 충돌을 본다. "not acquired by Runner"로 실패하면 10분쯤 뒤 `gh run rerun <실행 번호>`.
8. **넘기기:** `docs/plan/STATUS.md`를 고치고, 사람에게 병합과 내보내기를 부탁한다. 내보내는 명령은 `git switch main && git pull && bash tools/release.sh --notes docs/plan/release-<버전>.md`. 직접 돌리지 않는다.
