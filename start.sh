#!/bin/bash
# Starts Trackerr. The first run also creates .env with random secrets.
set -e
cd "$(dirname "$0")"
docker info >/dev/null 2>&1 || { echo "Open Docker Desktop first, wait until it is running, then try again."; exit 1; }
if [ ! -f .env ]; then
  umask 077
  for name in SECRET_KEY INTERNAL_TOKEN DB_PASSWORD; do echo "$name=$(openssl rand -hex 32)"; done > .env
fi
desktop/install.sh || echo "Mac helper not installed; Trackerr still works without it"
docker compose up -d --build
printf "Waiting for the dashboard"
for _ in $(seq 90); do
  if curl -fs http://localhost:3000 >/dev/null 2>&1; then echo; echo "Ready: http://localhost:3000"; exit 0; fi
  printf "."; sleep 2
done
echo; echo "It is taking too long. See what happened with: docker compose logs --tail 50"; exit 1
