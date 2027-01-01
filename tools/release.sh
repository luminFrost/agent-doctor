#!/bin/bash
# 내보내기: 확인 → 전체 시험 → 설치 파일 → GitHub Release. 바깥에 올리는 일이라 사람이 돌린다.
#   bash tools/release.sh --notes <바뀐 것.md>            실제로 내보낸다(main 브랜치, GitHub와 같은 상태에서)
#   bash tools/release.sh --notes <파일> --dry-run         Release는 만들지 않고 확인만
#   --no-tests / --no-build                                (시험용) 전체 시험·설치 파일 만들기를 건너뜀
set -euo pipefail
cd "$(dirname "$0")/.."
fail() { echo "멈춤: $*" >&2; exit 1; }
DRY=0 TESTS=1 BUILD=1 NOTES=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --no-tests) TESTS=0 ;;
    --no-build) BUILD=0 ;;
    --notes) NOTES="${2:-}"; shift ;;
    *) fail "모르는 인자: $1" ;;
  esac
  shift
done

# 1. 확인(아무것도 만들기 전에)
[ -n "$NOTES" ] && [ -s "$NOTES" ] || fail "바뀐 것 메모가 없다: --notes <파일> (사용자 말로 3줄 안팎)"
[ -z "$(git status --porcelain)" ] || fail "커밋하지 않은 고침이 있다(git status). 커밋한 뒤 내보낸다"
EV=$(sed -n "s/^VERSION = '\([^']*\)'.*/\1/p" agent_doctor.py)
AV=$(python3 -c "import json;print(json.load(open('app/package.json'))['version'])")
LV=$(python3 -c "import json;d=json.load(open('app/package-lock.json'));print(d['version'], d['packages']['']['version'])")
[ "$EV" = "$AV" ] && [ "$LV" = "$AV $AV" ] || fail "버전이 어긋난다: 엔진 $EV, 앱 $AV, 잠금 $LV — 세 곳을 같게 한다"
TAG="v$AV"
# gh에 맡기면 터미널에 남은 GH_REPO를 따라 다른 저장소에 올릴 수 있다
REPO=$(git remote get-url origin 2>/dev/null | sed -nE 's#^(https://([^/@]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)([^/]+/[^/]+)$#\3#p' | sed 's/\.git$//')
[ -n "$REPO" ] || fail "올릴 GitHub 저장소를 알 수 없다: git remote get-url origin"
ASSET="agent-doctor-$AV-arm64.dmg"
python3 -c "import json,sys;sys.exit(not json.load(open('app/package.json'))['feedback']['url'].startswith('https://'))" || fail "의견을 받는 곳의 주소가 없다: app/package.json의 feedback.url (만드는 법은 relay/README.md)"
SUM=$(sed -n "s/^- \*\*${AV//./\\.}\*\* ([0-9-]*) — //p" CHANGELOG.md | head -1)
[ -n "$SUM" ] || fail "CHANGELOG.md에 $AV 줄이 없다: - **$AV** (날짜) — 한 줄 요약 (Release 제목으로 쓴다)"
git rev-parse -q --verify "refs/tags/$TAG" >/dev/null && fail "태그 ${TAG}가 이미 있다. 같은 판을 두 번 내지 않는다 — 버전을 올린다"
if [ "$DRY" = 0 ]; then
  [ "$(git branch --show-current)" = main ] || fail "main 브랜치에서 내보낸다(지금: $(git branch --show-current))"
  git fetch -q origin main
  [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || fail "GitHub의 main과 다르다. 올리거나 받은 뒤 내보낸다"
  gh release view "$TAG" -R "$REPO" >/dev/null 2>&1 && fail "GitHub에 $TAG Release가 이미 있다"
fi

# 2. 전체 시험
if [ "$TESTS" = 1 ]; then
  python3 tests/check_public.py
  python3 tests/check_docs.py
  python3 tests/run_golden.py
  python3 tests/run_layout.py
  python3 tests/run_layout.py --sources   # 알리기만 한다
  python3 tests/e2e_install.py
  python3 tests/install_app_test.py
  python3 tests/release_test.py
fi

# 3. 설치 파일
if [ "$BUILD" = 1 ]; then
  (cd app && npm run dist)
  [ -f "app/release.noindex/$ASSET" ] || fail "설치 파일이 없다: app/release.noindex/$ASSET"
  if [ "$TESTS" = 1 ]; then python3 tests/app_e2e.py --packaged; fi
fi

# 4. GitHub Release (시험판 표시를 하지 않는다 — 하면 앱의 '업데이트 확인'이 찾는 최신 판에서 빠진다)
echo "만들 Release: $REPO $TAG, 자산 $ASSET"
CMD=(gh release create -R "$REPO" "$TAG" "app/release.noindex/$ASSET" --title "$AV — $SUM" --notes-file "$NOTES" --target "$(git rev-parse HEAD)")
if [ "$DRY" = 1 ]; then
  echo "(--dry-run) 실행할 명령: ${CMD[*]}"
  exit 0
fi
"${CMD[@]}"
git fetch -q --tags origin || echo "주의: 태그를 받아 오지 못했다. git fetch --tags 를 하면 주간 보고에 이 버전이 나온다"
echo "올림: $TAG"
echo "잘못 냈으면: gh release delete $TAG -R $REPO --yes --cleanup-tag  (사용자는 그 전 Release를 최신으로 받는다)"
