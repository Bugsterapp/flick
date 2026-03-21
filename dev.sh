#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BACKEND_DIR="$ROOT/backend"
FRONTEND_DIR="$ROOT/frontend"

# Colors
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; NC='\033[0m'

# ---------------------------------------------------------------------------
# Dynamic ports: derive a deterministic offset from the workspace path so
# multiple Conductor workspaces of the same repo don't collide.
# Range: backend 8001-8999, frontend 3001-3999
# ---------------------------------------------------------------------------
PORT_HASH=$(echo -n "$ROOT" | shasum | awk '{print $1}')
PORT_OFFSET=$(( 16#${PORT_HASH:0:4} % 999 + 1 ))  # 1–999

# Allow manual override: BACKEND_PORT=8080 FRONTEND_PORT=3001 ./dev.sh
BACKEND_PORT="${BACKEND_PORT:-$(( 8000 + PORT_OFFSET ))}"
FRONTEND_PORT="${FRONTEND_PORT:-$(( 3000 + PORT_OFFSET ))}"

echo -e "${CYAN}Workspace:${NC} $ROOT"
echo -e "${CYAN}Ports:${NC}     frontend → :${FRONTEND_PORT}  backend → :${BACKEND_PORT}"
echo ""

# ---------------------------------------------------------------------------
# 1. Env files
# ---------------------------------------------------------------------------
for dir in "$BACKEND_DIR" "$FRONTEND_DIR"; do
  if [ ! -f "$dir/.env" ]; then
    if [ -f "$dir/.env.example" ]; then
      cp "$dir/.env.example" "$dir/.env"
      echo -e "${YELLOW}Created $dir/.env from .env.example — fill in your secrets${NC}"
    else
      touch "$dir/.env"
      echo -e "${YELLOW}Created empty $dir/.env — add your config${NC}"
    fi
  fi
done

# Patch frontend .env: point API URL to this workspace's backend port
if grep -q '^NEXT_PUBLIC_API_URL=' "$FRONTEND_DIR/.env"; then
  sed -i '' "s|^NEXT_PUBLIC_API_URL=.*|NEXT_PUBLIC_API_URL=http://localhost:${BACKEND_PORT}|" "$FRONTEND_DIR/.env"
else
  echo "NEXT_PUBLIC_API_URL=http://localhost:${BACKEND_PORT}" >> "$FRONTEND_DIR/.env"
fi

# Patch backend .env: point FRONTEND_URL to this workspace's frontend port
if grep -q '^FRONTEND_URL=' "$BACKEND_DIR/.env"; then
  sed -i '' "s|^FRONTEND_URL=.*|FRONTEND_URL=http://localhost:${FRONTEND_PORT}|" "$BACKEND_DIR/.env"
else
  echo "FRONTEND_URL=http://localhost:${FRONTEND_PORT}" >> "$BACKEND_DIR/.env"
fi

# Also patch OAuth redirect URIs to use the correct frontend port
for key in LINEAR_OAUTH_REDIRECT_URI SLACK_OAUTH_REDIRECT_URI POSTHOG_OAUTH_REDIRECT_URI; do
  if grep -q "^${key}=" "$BACKEND_DIR/.env"; then
    sed -i '' "s|^${key}=.*localhost:[0-9]*|${key}=http://localhost:${FRONTEND_PORT}|" "$BACKEND_DIR/.env"
  fi
done

# ---------------------------------------------------------------------------
# 2. Dependencies
# ---------------------------------------------------------------------------
command -v bun >/dev/null 2>&1 || { echo -e "${RED}bun not found. Install: https://bun.sh${NC}"; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo -e "${RED}python3 not found${NC}"; exit 1; }

if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
  echo -e "${CYAN}[frontend]${NC} Installing dependencies..."
  (cd "$FRONTEND_DIR" && bun install)
fi

if [ ! -d "$BACKEND_DIR/.venv" ]; then
  echo -e "${CYAN}[backend]${NC} Creating venv and installing dependencies..."
  python3 -m venv "$BACKEND_DIR/.venv"
  "$BACKEND_DIR/.venv/bin/pip" install -q -r "$BACKEND_DIR/requirements.txt"
fi

# ---------------------------------------------------------------------------
# 3. Start services
# ---------------------------------------------------------------------------
BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
  echo -e "\n${YELLOW}Shutting down...${NC}"
  [ -n "$BACKEND_PID" ] && kill "$BACKEND_PID" 2>/dev/null || true
  [ -n "$FRONTEND_PID" ] && kill "$FRONTEND_PID" 2>/dev/null || true
  wait 2>/dev/null || true
  echo -e "${GREEN}Done.${NC}"
}
trap cleanup EXIT INT TERM

echo -e "${GREEN}Starting backend :${BACKEND_PORT} and frontend :${FRONTEND_PORT}${NC}\n"

(cd "$BACKEND_DIR" && source .venv/bin/activate && uvicorn app.main:app --host 0.0.0.0 --port "$BACKEND_PORT" --reload) 2>&1 | sed "s/^/$(printf "${CYAN}[backend]${NC} ")/" &
BACKEND_PID=$!

(cd "$FRONTEND_DIR" && PORT="$FRONTEND_PORT" bun run dev) 2>&1 | sed "s/^/$(printf "${GREEN}[frontend]${NC} ")/" &
FRONTEND_PID=$!

wait
