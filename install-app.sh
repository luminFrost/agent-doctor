#!/bin/bash
# Agent Doctor(AI 설정 진단) 설치·업데이트 — 터미널에 한 줄 붙여 넣기:
#   curl -fsSL https://raw.githubusercontent.com/luminFrost/agent-doctor/main/install-app.sh | bash
# 하는 일: GitHub 최신 Release의 Apple Silicon dmg를 받아 → Release에 적힌 sha256 지문과 대조 → 응용 프로그램 폴더에 넣고 → 연다.
# 터미널로 받은 파일에는 "인터넷에서 받음" 표시가 붙지 않아, 브라우저로 받을 때의 "열지 않음" 창 없이 열린다.
# 같은 명령을 다시 돌리면 새 버전으로 바뀐다(검사 기록·숨긴 항목·설정은 그대로).
# 시험용 환경 변수: AD_API AD_APPS_DIR AD_ARCH AD_OSVER AD_NO_OPEN AD_NO_QUIT AD_XCODE_SELECT AD_PY_EXTRA
set -euo pipefail

main() {
  local REPO='luminFrost/agent-doctor'
  local API="${AD_API:-https://api.github.com/repos/$REPO/releases/latest}"
  local NAME='Agent Doctor.app'
  local arch osver
  arch="${AD_ARCH:-$(uname -m)}"
  osver="${AD_OSVER:-$(sw_vers -productVersion)}"
  fail() { echo "설치하지 못했습니다: $*" >&2; exit 1; }

  [ "$arch" = arm64 ] || fail "이 앱은 Apple Silicon Mac(M1 이후)용입니다. Intel Mac은 지원하지 않습니다."
  [ "${osver%%.*}" -ge 13 ] 2>/dev/null || fail "macOS 13(Ventura) 이상이 필요합니다. 지금은 ${osver}입니다."

  local T; T="$(mktemp -d "${TMPDIR:-/tmp}/agent-doctor.XXXXXX")"
  local MNT="$T/mnt"
  trap 'hdiutil detach -quiet "'"$MNT"'" >/dev/null 2>&1 || true; rm -rf "'"$T"'"' EXIT

  echo "최신 버전을 확인하는 중…"
  curl -fsSL --retry 2 -H 'Accept: application/vnd.github+json' -o "$T/rel.json" "$API" \
    || fail "GitHub에 연결하지 못했습니다(인터넷·회사망 문제일 수 있음). 잠시 뒤 다시 돌려 주세요."
  local tag; tag="$(plutil -extract tag_name raw -o - "$T/rel.json" 2>/dev/null || true)"
  local i=0 n url dig=''
  while n="$(plutil -extract "assets.$i.name" raw -o - "$T/rel.json" 2>/dev/null)"; do
    case "$n" in
      *-arm64.dmg)
        url="$(plutil -extract "assets.$i.browser_download_url" raw -o - "$T/rel.json")"
        dig="$(plutil -extract "assets.$i.digest" raw -o - "$T/rel.json" 2>/dev/null || true)"
        break ;;
    esac
    i=$((i + 1))
  done
  [ -n "${url:-}" ] || fail "최신 Release(${tag:-?})에 Apple Silicon 설치 파일(-arm64.dmg)이 없습니다."
  [ "${dig#sha256:}" != "$dig" ] || fail "Release에 설치 파일의 지문(sha256)이 없어 받은 파일을 확인할 수 없습니다."

  echo "받는 중: $n"
  curl -fL --retry 2 --progress-bar -o "$T/app.dmg" "$url" || fail "설치 파일을 받지 못했습니다. 잠시 뒤 다시 돌려 주세요."
  local got; got="$(shasum -a 256 "$T/app.dmg" | cut -d' ' -f1)"
  [ "$got" = "${dig#sha256:}" ] || fail "받은 파일의 지문이 Release에 적힌 것과 다릅니다. 깔린 앱은 그대로 두었습니다."

  hdiutil attach -quiet -nobrowse -readonly -mountpoint "$MNT" "$T/app.dmg" || fail "설치 파일(dmg)을 열지 못했습니다."
  [ -d "$MNT/$NAME" ] || fail "설치 파일 안에 $NAME 이 없습니다."

  local DIR="${AD_APPS_DIR:-/Applications}"
  if [ ! -w "$DIR" ]; then DIR="$HOME/Applications"; mkdir -p "$DIR"; fi

  if [ -z "${AD_NO_QUIT:-}" ] && pgrep -xq 'Agent Doctor'; then
    echo "열려 있는 Agent Doctor를 닫습니다."
    osascript -e 'tell application id "local.agent-doctor" to quit' >/dev/null 2>&1 || true
    sleep 2
  fi

  rm -rf "$DIR/$NAME.new"
  ditto "$MNT/$NAME" "$DIR/$NAME.new" || fail "$DIR 에 복사하지 못했습니다."
  rm -rf "$DIR/$NAME"
  mv "$DIR/$NAME.new" "$DIR/$NAME"

  echo "설치했습니다: ${tag:-} → $DIR/$NAME"
  echo "다음에 업데이트할 때도 같은 명령을 붙여 넣으면 됩니다."
  # 검사에는 python3가 필요하다. Mac 기본 python3는 개발자 도구에 들어 있다(앱도 같은 기준으로 찾는다)
  local py_ok=''
  "${AD_XCODE_SELECT:-/usr/bin/xcode-select}" -p >/dev/null 2>&1 && py_ok=1
  for p in ${AD_PY_EXTRA-/opt/homebrew/bin/python3 /usr/local/bin/python3}; do [ -x "$p" ] && py_ok=1; done
  if [ -z "$py_ok" ]; then
    echo ""
    echo "검사하려면 python3가 필요한데 이 Mac에 개발자 도구가 없습니다. 터미널에서 아래를 실행해 설치한 뒤(몇 분) 앱에서 검사하세요:"
    echo "  xcode-select --install"
  fi
  [ -n "${AD_NO_OPEN:-}" ] || open "$DIR/$NAME"
}

main "$@"
