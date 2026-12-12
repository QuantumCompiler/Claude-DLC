#!/usr/bin/env bash
# Add a git repository as a submodule of the repository you run this in.
#
# Usage:
#   scripts/add-submodule.sh <https-url> [destination] [--branch <name>] [--commit]
#
#   <https-url>    An https:// URL, e.g. https://github.com/morluto/rea.git
#   [destination]  Where to put it, relative to the repo root.
#                  Default: MCP/<repo-name>
#   --branch NAME  Branch to track with `git submodule update --remote`.
#                  Default: the remote's default branch (main, master, ...).
#   --commit       Commit the new submodule. Default: only stage it.
#
# Pull the latest upstream changes later with:
#   git submodule update --remote <destination>

set -euo pipefail

# Print git output straight to the terminal instead of opening a pager.
export GIT_PAGER=cat

usage() { sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }
die()   { echo "error: $*" >&2; exit 1; }

url="" dest="" branch="" commit=false
while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)   usage 0 ;;
    -b|--branch) [[ $# -ge 2 ]] || die "--branch needs a value"; branch="$2"; shift 2 ;;
    --commit)    commit=true; shift ;;
    -*)          die "unknown option: $1" ;;
    *)
      if   [[ -z "$url"  ]]; then url="$1"
      elif [[ -z "$dest" ]]; then dest="$1"
      else die "too many arguments"; fi
      shift ;;
  esac
done

[[ -n "$url" ]] || usage 1
[[ "$url" == https://* ]] || die "expected an https:// URL, got: $url"

# Work from the root of the repository we are inside.
root="$(git rev-parse --show-toplevel 2>/dev/null)" || die "not inside a git repository"
cd "$root"

# Default destination: MCP/<repo-name>, from the last part of the URL.
name="$(basename "${url%/}" .git)"
[[ -n "$name" ]] || die "could not work out a repo name from: $url"
dest="${dest:-MCP/$name}"
dest="${dest%/}"   # a trailing slash would make git add files, not a pointer

if git config -f .gitmodules --get "submodule.$dest.url" >/dev/null 2>&1; then
  die "$dest is already a submodule (see .gitmodules)"
fi
if [[ -e "$dest" && ! -d "$dest/.git" && ! -f "$dest/.git" ]]; then
  if [[ -n "$(ls -A "$dest" 2>/dev/null)" ]]; then
    die "$dest exists and is not an empty folder or a git clone"
  fi
fi

# Find the remote's default branch unless one was given. This also checks
# that the URL is reachable before anything is changed.
if [[ -z "$branch" ]]; then
  branch="$(git ls-remote --symref "$url" HEAD 2>/dev/null \
            | awk '/^ref:/ { sub("refs/heads/", "", $2); print $2; exit }')" \
    || true
  [[ -n "$branch" ]] || die "could not reach $url or read its default branch"
fi

echo "Adding $url"
echo "  at     $dest"
echo "  branch $branch"

mkdir -p "$(dirname "$dest")"
# If $dest already holds a clone, git reuses it instead of cloning again.
git submodule add -b "$branch" "$url" "$dest"
# Move a reused clone's .git folder under .git/modules/, like a fresh add.
git submodule absorbgitdirs -- "$dest"

if $commit; then
  git commit -m "Add $name as a submodule at $dest" -- .gitmodules "$dest"
  echo "Committed."
else
  echo "Staged .gitmodules and $dest. Commit when ready:"
  echo "  git commit -m \"Add $name as a submodule\""
fi
echo "Update later with: git submodule update --remote $dest"
