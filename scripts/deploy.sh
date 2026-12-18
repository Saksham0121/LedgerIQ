#!/usr/bin/env bash
# Deploy or update LedgerIQ on the server it runs on: `make deploy` (see docs/deploy.md).
# Pulls main, builds images tagged with the release, migrates, then restarts with HTTPS.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "Missing .env: cp .env.example .env and fill it in (docs/deploy.md)" >&2; exit 1; }
compose() { docker compose -f docker-compose.yml -f docker-compose.prod.yml "$@"; }

git pull --ff-only
LEDGERIQ_VERSION=$(git describe --tags --always)
export LEDGERIQ_VERSION
echo "Deploying LedgerIQ $LEDGERIQ_VERSION"

compose build --pull
compose run --rm api alembic upgrade head   # migrations go first; the old version keeps serving
compose run --rm api python -m app.seed      # first admin (and the demo login, in demo mode)
compose up -d --wait --remove-orphans
echo "$LEDGERIQ_VERSION" > .release          # so make backup/restore/... use the same images

# Keep this release and the two before it (for a rollback); drop older images.
for repo in ledgeriq-api ledgeriq-web; do
    docker image ls "$repo" --format '{{.Tag}}' \
        | grep -vx -e latest -e dev -e "$LEDGERIQ_VERSION" | tail -n +3 \
        | xargs -r -I{} docker image rm "$repo:{}" >/dev/null || true
done
compose ps --format 'table {{.Service}}\t{{.Status}}'
echo "LedgerIQ $LEDGERIQ_VERSION is up. First deploy? Run: make tls"
