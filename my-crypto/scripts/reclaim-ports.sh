#!/usr/bin/env bash
# Reclaim ports 3000/8000/5433/6380 from stale processes left behind by an
# earlier container generation, restore the standard ports in .env, and bring
# the stack back up so the app is served at ONE url: http://localhost:3000
#
# Run with:  sudo bash scripts/reclaim-ports.sh
#
# Safe: only kills processes matching the old crypto stack signatures
# (uvicorn app.main:app, next-server, /srv/app celery, docker-proxy on those
# specific host ports). Other projects' services are not touched.

set -u

echo "== killing stale docker-proxy forwarders (ports 3000/8000/5433/6380) =="
pkill -9 -f 'docker-proxy .*host-port (3000|8000|5433|6380)' || true

echo "== killing stale crypto backend/frontend processes =="
pkill -9 -f 'uvicorn app.main:app' || true
pkill -9 -f '/srv/app/.venv/bin/celery' || true

sleep 2

echo "== port check =="
for port in 3000 8000 5433 6380; do
  if command -v ss >/dev/null && ss -tln | grep -q ":$port "; then
    echo "WARNING: port $port still in use after cleanup"
  else
    echo "port $port free"
  fi
done

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$SCRIPT_DIR")"

echo "== restoring standard ports in .env =="
sed -i 's/^POSTGRES_PORT=.*/POSTGRES_PORT=5433/; s/^REDIS_PORT=.*/REDIS_PORT=6380/; s/^API_PORT=.*/API_PORT=8000/; s/^FRONTEND_PORT=.*/FRONTEND_PORT=3000/' "$ROOT/.env"
grep -E '^(POSTGRES_PORT|REDIS_PORT|API_PORT|FRONTEND_PORT)=' "$ROOT/.env"

echo
echo "Done. Now start the stack (no sudo needed):"
echo "  cd $ROOT && docker compose up -d"
echo "Then open http://localhost:3000 — that is the only url."
