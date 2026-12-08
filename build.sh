#!/usr/bin/env bash
# 서버 컴퓨터에서 화면 두 개를 빌드한다. 코드를 바꿨거나 처음 설치할 때 실행.
#   휴대폰 앱      design/app → design/app/dist  (주소 /)
#   서버 컴퓨터 HUD web        → web/dist         (주소 /pc/)
# 빌드 후 서버를 재시작하면 반영된다 (sudo systemctl restart jarvis-api).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
for dir in design/app web; do
  echo "▶ $dir 빌드"
  (cd "$ROOT/$dir" && npm ci --no-audit --no-fund && npm run build)
done
echo ""
echo "  완료: 휴대폰 → /    서버 컴퓨터 → /pc/"
