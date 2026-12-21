#!/usr/bin/env bash
# One command to run the whole app: ./start.sh
# Asks for your Groq key the first time, builds the page and starts the server.
set -euo pipefail
cd "$(dirname "$0")"

[ -f .env ] || cp .env.example .env

current_key="$(grep -E '^GROQ_API_KEY=' .env | head -1 | cut -d= -f2- || true)"
if [ -z "$current_key" ] || [ "$current_key" = "your_groq_api_key_here" ]; then
  echo ""
  echo "First run: paste your Groq API key (get one at https://console.groq.com/keys)."
  echo "It is saved only in the .env file, which is never committed."
  printf "Groq API key: "
  read -r -s key
  echo ""
  if [ -z "$key" ]; then
    echo "No key entered. Run ./start.sh again when you have it."
    exit 1
  fi
  grep -v '^GROQ_API_KEY=' .env > .env.tmp || true
  echo "GROQ_API_KEY=$key" >> .env.tmp
  mv .env.tmp .env
  echo "Key saved to .env."
fi

echo "Installing and building (first time takes a minute)..."
uv sync --quiet
(cd frontend && npm install --silent --no-audit --no-fund && VITE_API_BASE_URL= npm run build --silent >/dev/null)

if [ -n "${CODESPACE_NAME:-}" ]; then
  url="https://${CODESPACE_NAME}-8000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
else
  url="http://localhost:8000"
fi
echo ""
echo "============================================================"
echo "  Voice Tasks is starting. Open this address in your browser:"
echo "  $url"
echo "  (Press Ctrl+C here to stop it.)"
echo "============================================================"
echo ""
exec uv run uvicorn src.main:app --host 0.0.0.0 --port 8000
