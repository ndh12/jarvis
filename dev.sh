#!/usr/bin/env bash
# 자비스 로컬 개발 실행: API 서버(:8080) + 휴대폰 앱(:5180) + 서버 컴퓨터 HUD(:5181/pc/)를 함께 띄운다. Ctrl+C로 둘 다 종료.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"

if [ ! -x "$ROOT/server/.venv/bin/uvicorn" ]; then
  echo "▶ Python 가상환경 준비"
  python3 -m venv "$ROOT/server/.venv"
  "$ROOT/server/.venv/bin/pip" install -q -r "$ROOT/server/requirements.txt"
fi
if [ ! -d "$ROOT/design/app/node_modules" ]; then
  echo "▶ 앱 의존성 설치"
  (cd "$ROOT/design/app" && npm install)
fi
if [ ! -d "$ROOT/web/node_modules" ]; then
  echo "▶ 서버 컴퓨터 화면 의존성 설치"
  (cd "$ROOT/web" && npm install)
fi
command -v codex >/dev/null || echo "⚠ codex CLI가 없습니다: brew install codex 후 codex login"

[ -f "$ROOT/server/.env" ] && set -a && . "$ROOT/server/.env" && set +a

trap 'kill 0' EXIT
(cd "$ROOT/server" && .venv/bin/uvicorn jarvis.app:app --host "${JARVIS_HOST:-127.0.0.1}" --port "${JARVIS_PORT:-8080}" --reload --reload-dir jarvis) &
(cd "$ROOT/design/app" && npm run dev) &
(cd "$ROOT/web" && npm run dev) &
sleep 2
echo ""
echo "  휴대폰 화면     → http://127.0.0.1:5180"
echo "  서버 컴퓨터 화면 → http://127.0.0.1:5181/pc/"
echo ""
wait
