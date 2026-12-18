#!/usr/bin/env bash
# Orchestra's status line, at a path that carries no version.
#
# scripts/install.sh --plugins copies this file to ~/.claude/orchestra-statusline.sh. Put that path in
# ~/.claude/settings.json as the status line command and it keeps working after every Orchestra upgrade:
#
#   "statusLine": {"type": "command", "command": "~/.claude/orchestra-statusline.sh"}
#
# Each run it finds the newest installed Orchestra in Claude Code's plugin cache and runs that copy's
# scripts/statusline.py with the same input. Nothing is printed when Orchestra is not installed.
# CLAUDE_PLUGIN_DATA defaults to Orchestra's data folder, so plan limits are recorded there.

cache="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/cache/orchestra-local/orchestra"
latest="$(ls -1 "$cache" 2>/dev/null | sort -V | tail -n 1)"
script="$cache/$latest/scripts/statusline.py"
[ -n "$latest" ] && [ -f "$script" ] || exit 0

export CLAUDE_PLUGIN_DATA="${CLAUDE_PLUGIN_DATA:-${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/data/orchestra-orchestra-local}"
exec python3 "$script"
