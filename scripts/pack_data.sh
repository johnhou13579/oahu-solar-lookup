#!/bin/bash
# Re-pack the local databases for the hosted copy (run after re-ingesting permits or re-downloading buildings),
# then commit + push: Render rebuilds automatically.
set -e
cd "$(dirname "$0")/.."
mkdir -p deploy/data && rm -f deploy/data/permits.db.gz.part-* deploy/data/buildings.db.gz
gzip -9 -c data/permits.db | split -b 90m - deploy/data/permits.db.gz.part-
gzip -9 -c data/buildings.db > deploy/data/buildings.db.gz
ls -lh deploy/data
[ -f data/arcadia.db ] && cp data/arcadia.db deploy/data/arcadia.sqlite  # small: shipped as is
for f in data/lacounty_*.db; do [ -f "$f" ] && cp "$f" "deploy/data/$(basename "${f%.db}").sqlite"; done  # LA County areas
[ -f data/portal_battery.json ] && gzip -9 -c data/portal_battery.json > deploy/data/portal_battery.json.gz  # battery permits (City permit search)
