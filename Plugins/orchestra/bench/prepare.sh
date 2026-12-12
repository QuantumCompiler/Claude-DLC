#!/bin/bash
# Put the benchmark copy of llama.cpp back to its pinned state, keeping the build folder.
set -euo pipefail
BENCH="${ORCHESTRA_BENCH:-$HOME/Data/Development/Projects/Orchestra-bench/llama.cpp}"
PIN=b39a7bf1b038e8d1c3d58a313228dfc4f3993f5c
cd "$BENCH"
git checkout -q --detach "$PIN"
git checkout -q -- .
git clean -qfd -e build/ -e .claude/
# llama.cpp's CLAUDE.md/AGENTS.md tell agents to ask the contributor questions instead of implementing.
# In an unattended benchmark that turns runs into stalls, and the policy exempts private forks, so this
# private copy runs without them. Every run, on or off, sees the same files.
rm -f CLAUDE.md AGENTS.md
ninja -C build > /dev/null
echo "prepared $BENCH at $(git rev-parse --short HEAD)"
