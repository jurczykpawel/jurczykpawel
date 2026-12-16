#!/usr/bin/env bash
# Odświeża stats/data.json i wypycha do GitHuba. Odpalane z launchd (patrz com.pavvel.agent-stats.plist).
set -euo pipefail
cd "$(dirname "$0")/.."
python3 stats/collect.py
git add stats/data.json
git diff --cached --quiet && exit 0
git commit -m "stats: odświeżenie danych ($(date +%F))"
git push
