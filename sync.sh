#!/bin/sh
# Copy the live originals into this repo (one direction). Run before committing.
set -e
cd "$(dirname "$0")"
cp -p ~/.claude/agents/reviewer.md ~/.claude/agents/critic.md agents/
echo "synced: agents/reviewer.md agents/critic.md"
