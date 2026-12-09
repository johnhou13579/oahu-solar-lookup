#!/bin/bash
# Re-pack the local databases for the hosted copy (run after re-ingesting permits or re-downloading buildings),
# then commit + push: Render rebuilds automatically.
set -e
cd "$(dirname "$0")/.."
rm -rf deploy/data && mkdir -p deploy/data
gzip -9 -c data/permits.db | split -b 90m - deploy/data/permits.db.gz.part-
gzip -9 -c data/buildings.db > deploy/data/buildings.db.gz
ls -lh deploy/data
