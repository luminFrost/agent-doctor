#!/usr/bin/env bash
# agent-doctor 설치: dist/agent-doctor을 ~/.local/bin(또는 PREFIX/bin)에 넣는다. 지우려면 그 파일 하나만 지우면 된다.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$HERE/dist/agent-doctor"
[ -f "$SRC" ] || { echo "오류: 실행 파일이 없습니다. 먼저 bash tools/build.sh 를 돌리세요." >&2; exit 1; }
command -v python3 >/dev/null || { echo "오류: python3이 필요합니다(3.9 이상). macOS는 'xcode-select --install'로 설치됩니다." >&2; exit 1; }
PREFIX="${PREFIX:-$HOME/.local}"
mkdir -p "$PREFIX/bin"
cp "$SRC" "$PREFIX/bin/agent-doctor"
chmod +x "$PREFIX/bin/agent-doctor"
echo "설치함: $PREFIX/bin/agent-doctor ($("$PREFIX/bin/agent-doctor" --version))"
case ":$PATH:" in
  *":$PREFIX/bin:"*) echo "이제 터미널에서 agent-doctor 을 치면 됩니다." ;;
  *) echo "PATH에 $PREFIX/bin 이 없습니다. ~/.zshrc 끝에 다음 줄을 넣고 새 터미널을 여세요:"; echo "  export PATH=\"$PREFIX/bin:\$PATH\"" ;;
esac
