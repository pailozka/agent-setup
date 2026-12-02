#!/bin/sh
# Copy the live originals into this repo (one direction). Run before committing.
set -e
cd "$(dirname "$0")"
cp -p ~/.agents/skills/morning-status/status.py tools/status.py
cp -p ~/.claude/agents/reviewer.md ~/.claude/agents/critic.md agents/
echo "synced: tools/status.py agents/reviewer.md agents/critic.md"
