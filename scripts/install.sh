#!/usr/bin/env bash
# Fresh install of this repository's skills, plugins and MCP servers into Claude Code.
#
# Usage:
#   scripts/install.sh [--all] [--mcps] [--plugins] [--skills] [--dry-run]
#
#   --all        Everything below.
#   --mcps       The MCP servers in MCP/: missing submodules are checked out,
#                then each is registered with Claude Code at user scope.
#   --plugins    The plugins in Plugins/: each folder's marketplace is added
#                again and its plugins installed at user scope. Orchestra goes
#                first, since Atelier, Charter, Compass and Foundry need it. Also copies
#                scripts/orchestra-statusline.sh to ~/.claude/orchestra-statusline.sh,
#                a status line command whose path survives Orchestra upgrades.
#   --skills     The skills in Skills/: each is linked into ~/.claude/skills.
#   --dry-run    Print what would run, change nothing.
#   -h, --help   This help.
#
# "Fresh" means each item is installed again from this clone, so it reads
# from here even if it came from somewhere else before. A plugin's data (its
# settings, runs and records) is kept: nothing here removes a marketplace, and
# every uninstall passes --keep-data.
# Restart Claude Code afterwards to load the changes.

set -euo pipefail

# Print git output straight to the terminal instead of opening a pager.
export GIT_PAGER=cat

# The help is the comment block at the top of this file, however long it grows.
usage() { awk 'NR == 1 { next } /^#/ { sub(/^# ?/, ""); print; next } { exit }' "$0"; exit "${1:-0}"; }
die()   { echo "error: $*" >&2; exit 1; }
step()  { printf '\n== %s\n' "$*"; }
note()  { echo "   $*"; }

do_mcps=false; do_plugins=false; do_skills=false; dry=false
[[ $# -eq 0 ]] && usage 0
for arg in "$@"; do
  case "$arg" in
    --all)        do_mcps=true; do_plugins=true; do_skills=true ;;
    --mcps)       do_mcps=true ;;
    --plugins)    do_plugins=true ;;
    --skills)     do_skills=true ;;
    -n|--dry-run) dry=true ;;
    -h|--help)    usage 0 ;;
    *)            echo "error: unknown argument: $arg" >&2; echo >&2; usage 1 ;;
  esac
done
$do_mcps || $do_plugins || $do_skills || usage 0

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

# Runs a command, or only prints it under --dry-run.
run() {
  echo "   + $*"
  $dry || "$@"
}

# Runs a command whose failure is expected and harmless (removing what isn't there).
quietly() {
  echo "   + $* (if present)"
  $dry || "$@" >/dev/null 2>&1 || true
}

need() {
  command -v "$1" >/dev/null 2>&1 || die "$1 is not installed${2:+: $2}"
}

failures=()
fail() { failures+=("$1"); echo "   ! $1" >&2; }

# A marketplace.json field, by a small Python expression over `m`.
marketplace() {
  python3 -c "import json,sys; m=json.load(open(sys.argv[1])); $2" "$1/.claude-plugin/marketplace.json"
}

# Where the configured marketplace named $1 reads from, or nothing when there is none.
marketplace_path() {
  claude plugin marketplace list --json 2>/dev/null |
    python3 -c "import json,sys; print(next((m.get('path','') for m in json.load(sys.stdin) if m['name']==sys.argv[1]), ''))" "$1"
}

# Points the marketplace in folder $1 at this clone and installs every plugin it lists, at user scope.
# One already reading from here is refreshed. One reading from anywhere else is added again from here,
# which re-points it in place. It is never removed first: `marketplace remove`, like an uninstall without
# --keep-data, deletes the plugin's data folder.
install_marketplace() {
  local dir="$1" name plugin current
  name="$(marketplace "$dir" 'print(m["name"])')"
  current="$(marketplace_path "$name")"
  if [[ "$current" == "$dir" ]]; then
    run claude plugin marketplace update "$name" || { fail "marketplace $name ($dir)"; return; }
  else
    [[ -n "$current" ]] && note "$name read from $current; re-pointing it here"
    run claude plugin marketplace add "$dir" || { fail "marketplace $name ($dir)"; return; }
  fi
  for plugin in $(marketplace "$dir" 'print("\n".join(p["name"] for p in m["plugins"]))'); do
    quietly claude plugin uninstall "$plugin@$name" --scope user --keep-data
    run claude plugin install "$plugin@$name" --scope user || fail "plugin $plugin@$name"
  done
}

# Registers a stdio MCP server at user scope afresh: install_mcp <name> -- <command...>
install_mcp() {
  local name="$1"; shift; [[ "${1:-}" == "--" ]] && shift
  quietly claude mcp remove "$name" --scope user
  run claude mcp add --scope user --transport stdio "$name" -- "$@" || fail "MCP server $name"
}

install_skills() {
  step "Skills: linking Skills/* into ~/.claude/skills"
  local dir="$HOME/.claude/skills" src name dest
  run mkdir -p "$dir"
  for src in "$root"/Skills/*/; do
    src="${src%/}"; name="$(basename "$src")"; dest="$dir/$name"
    if [[ -L "$dest" ]]; then
      run rm "$dest"
    elif [[ -e "$dest" ]]; then
      # A real folder of the same name: kept, in the Trash, rather than deleted.
      run mv "$dest" "$HOME/.Trash/$name-$(date +%Y%m%d-%H%M%S)"
      note "moved the old copy of $name to the Trash"
    fi
    run ln -s "$src" "$dest"
  done
}

# Orchestra and Foundry need Python 3.11 as `python3`. Installing still goes ahead: it is a warning, said again at the end.
python_warning=""
check_python() {
  local found
  found="$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>/dev/null || true)"
  if [[ -z "$found" ]]; then
    python_warning="python3 was not found. Orchestra and Foundry need Python 3.11 or later."
  elif ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    python_warning="python3 is $found ($(command -v python3)). Orchestra and Foundry need Python 3.11 or later: until then Orchestra's gates are off."
  else
    note "python3 is $found (3.11 or later is needed)"
    return 0
  fi
  echo "   ! $python_warning" >&2
}

install_plugins() {
  step "Plugins: Plugins/*"
  need claude
  check_python
  local dir
  # Orchestra first: the others depend on it, so it has to be there when they are installed.
  for dir in "$root"/Plugins/orchestra/ "$root"/Plugins/*/; do
    dir="${dir%/}"
    if [[ "$dir" == "$root/Plugins/orchestra" ]]; then
      [[ -n "${orchestra_done:-}" ]] && continue
      orchestra_done=1
    fi
    if [[ -f "$dir/.claude-plugin/marketplace.json" ]]; then
      install_marketplace "$dir"
    elif [[ "$(basename "$dir")" == counsel-review ]]; then
      continue  # only the scripts that keep the old path working; the plugin is Plugins/foundry
    else
      fail "$(basename "$dir") has no .claude-plugin/marketplace.json"
    fi
  done
  # A path with no version in it, for a settings.json "statusLine" command.
  run mkdir -p "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
  run cp "$root/scripts/orchestra-statusline.sh" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/orchestra-statusline.sh"
}

install_mcps() {
  step "MCP servers: checking out the submodules in MCP/ that are missing"
  need claude
  need git
  # Only missing ones: a submodule already checked out stays at the commit it is on.
  local path missing=false
  while read -r _ path; do
    case "$path" in MCP/*) ;; *) continue ;; esac
    if [[ ! -e "$path/.git" ]]; then
      run git submodule update --init --recursive -- "$path"
      missing=true
    fi
  done < <(git config -f .gitmodules --get-regexp '^submodule\..*\.path$' || true)
  $missing || note "all present"

  local dir name
  for dir in "$root"/MCP/*/; do
    dir="${dir%/}"; name="$(basename "$dir")"
    step "MCP: $name"
    case "$name" in
      AutoRAG)
        # Its marketplace holds cloud-agent and Dazzi-app plugins; the local engine is its npm package.
        need npm "it installs AutoRAG's engine"
        run npm install -g @autorag/librarian || { fail "npm install @autorag/librarian"; continue; }
        local config="${AUTORAG_CONFIG:-$HOME/.autorag/config.json}"
        if [[ -f "$config" ]]; then
          install_mcp autorag -- env "AUTORAG_CONFIG=$config" autorag-mcp
        else
          note "not registered yet: AutoRAG needs an index first. Run"
          note "  autorag lite init --search-paths \"\$HOME/Documents\" --workspace \"\$HOME/.autorag/workspace\""
          note "then run this script with --mcps again."
        fi
        ;;
      swiftlens)
        need uvx "install uv from https://docs.astral.sh/uv/"
        install_mcp swiftlens -- uvx --from "$dir" swiftlens
        ;;
      unity-mcp)
        # The server half; the Unity half is a package added inside each Unity project.
        need uvx "install uv from https://docs.astral.sh/uv/"
        install_mcp unity-mcp -- uvx --from "$dir/Server" mcp-for-unity --transport stdio
        note "in Unity, add the MCP for Unity package from $dir/MCPForUnity (Package Manager > Add from disk)"
        ;;
      mcp-unity)
        need npm "it builds mcp-unity's server"
        if run npm --prefix "$dir/Server~" ci && run npm --prefix "$dir/Server~" run build; then
          install_mcp mcp-unity -- node "$dir/Server~/build/index.js"
          note "in Unity, add the package from $dir (Package Manager > Add package from disk > package.json)"
        else
          fail "building mcp-unity's server"
        fi
        ;;
      *)
        if [[ -f "$dir/.claude-plugin/marketplace.json" ]]; then
          install_marketplace "$dir"
        else
          fail "no installer for MCP/$name: add a case for it in scripts/install.sh"
        fi
        ;;
    esac
  done
}

$dry && echo "Dry run: nothing will change."
$do_skills  && install_skills
$do_plugins && install_plugins
$do_mcps    && install_mcps

echo
[[ -n "$python_warning" ]] && echo "WARNING: $python_warning" >&2
if [[ ${#failures[@]} -gt 0 ]]; then
  echo "Finished with ${#failures[@]} problem(s):"
  printf '  - %s\n' "${failures[@]}"
  exit 1
fi
if $dry; then
  echo "Dry run finished: nothing was changed."
else
  echo "Done. Restart Claude Code to load the changes."
fi
