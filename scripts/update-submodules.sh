#!/usr/bin/env bash
# Pull the newest upstream changes into every submodule of this repository.
#
# Usage:
#   scripts/update-submodules.sh [--commit]
#
#   --commit   Commit the submodules that moved. Default: leave the new
#              pointers unstaged so you can review them with `git diff`.
#
# Each submodule follows the branch set in .gitmodules (`branch = ...`),
# or its remote's default branch when none is set. Submodules that are
# missing locally (e.g. after a fresh clone) are cloned first. Nested
# submodules are checked out at the commits their parent repo pins.

set -euo pipefail

# Print git output straight to the terminal instead of opening a pager.
export GIT_PAGER=cat

usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }
die()   { echo "error: $*" >&2; exit 1; }

commit=false
for arg in "$@"; do
  case "$arg" in
    -h|--help) usage 0 ;;
    --commit)  commit=true ;;
    *)         die "unknown argument: $arg" ;;
  esac
done

root="$(git rev-parse --show-toplevel 2>/dev/null)" || die "not inside a git repository"
cd "$root"

[[ -f .gitmodules ]] || { echo "No submodules in this repository."; exit 0; }

paths=()
while read -r _ path; do paths+=("$path"); done \
  < <(git config -f .gitmodules --get-regexp '^submodule\..*\.path$')
[[ ${#paths[@]} -gt 0 ]] || { echo "No submodules in this repository."; exit 0; }

# Refuse to run over uncommitted work inside a submodule, which an update
# could otherwise discard or leave in a confusing state.
dirty=()
for p in "${paths[@]}"; do
  if [[ -e "$p/.git" && -n "$(git -C "$p" status --porcelain 2>/dev/null)" ]]; then
    dirty+=("$p")
  fi
done
if [[ ${#dirty[@]} -gt 0 ]]; then
  die "uncommitted changes inside: ${dirty[*]} (commit or stash them first)"
fi

echo "Syncing submodule URLs from .gitmodules..."
git submodule sync --quiet

echo "Fetching and checking out the newest upstream commits..."
git submodule update --init --remote

# Submodules of submodules stay at the commits their own repo pins, so each
# project gets the dependency versions it was built and tested against.
git submodule foreach --quiet 'git submodule sync --quiet --recursive && git submodule update --init --recursive'

# Report what moved.
moved=()
for p in "${paths[@]}"; do
  if ! git diff --quiet -- "$p"; then moved+=("$p"); fi
done

echo
if [[ ${#moved[@]} -eq 0 ]]; then
  echo "All submodules were already up to date."
  exit 0
fi

echo "Updated:"
git submodule summary -- "${moved[@]}"

if $commit; then
  git add -- "${moved[@]}"
  git commit -q -m "Update submodules: ${moved[*]}" -- "${moved[@]}"
  echo "Committed: $(git log -1 --format='%h %s')"
else
  echo "Not committed. Review with 'git diff --submodule', then:"
  echo "  git commit -m \"Update submodules\" -- ${moved[*]}"
fi
