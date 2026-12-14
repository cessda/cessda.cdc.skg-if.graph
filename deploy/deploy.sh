#!/bin/bash
# Deploy a released version to PRODUCTION on the docker host.
#   cd /srv/apps/cdc-graph && ./deploy.sh v0.1.0        # rollback: ./deploy.sh <previous tag>
# Writes the pin to .env (so a plain "docker compose up -d" cannot move to another tag), pulls and restarts.
set -euo pipefail
cd "$(dirname "$0")"

tag=${1:?usage: deploy.sh v<VERSION>}
case "$tag" in v[0-9]*) ;; *) echo "tag must look like v1.2.3" >&2; exit 1;; esac
[ -f .env ] || { echo ".env missing: create it with ACCESS_TOKEN=<secret>" >&2; exit 1; }

grep -v '^CDC_GRAPH_TAG=' .env > .env.new || true
echo "CDC_GRAPH_TAG=$tag" >> .env.new
mv .env.new .env

docker compose pull
docker compose up -d
docker compose ps
