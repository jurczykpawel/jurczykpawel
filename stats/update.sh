#!/usr/bin/env bash
# Odświeża stats/data.json i wypycha do GitHuba. Odpalane z launchd (patrz com.pavvel.agent-stats.plist).
set -euo pipefail
export PATH="/opt/homebrew/bin:$PATH"  # launchd has no Homebrew in PATH (gh, python3)
cd "$(dirname "$0")/.."
git pull -q --ff-only  # profile README is updated by a workflow; without this the daily push is rejected
python3 stats/collect.py
git add stats/data.json
git diff --cached --quiet && exit 0
git commit -m "stats: odświeżenie danych ($(date +%F))"
git push
