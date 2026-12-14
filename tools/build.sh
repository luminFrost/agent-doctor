#!/usr/bin/env bash
# 실행 파일 하나(dist/agent-doctor)로 묶는다. 파이썬 표준 zipapp만 쓴다(설치할 라이브러리·네트워크 없음).
set -euo pipefail
cd "$(dirname "$0")/.."
STAGE=".build/zipapp"
rm -rf "$STAGE" && mkdir -p "$STAGE" dist
cp agent_doctor.py structure.py "$STAGE/"
python3 -m zipapp "$STAGE" -o dist/agent-doctor -p '/usr/bin/env python3' -m 'agent_doctor:main' -c
chmod +x dist/agent-doctor
echo "만듦: dist/agent-doctor ($(wc -c < dist/agent-doctor | tr -d ' ')바이트)"
