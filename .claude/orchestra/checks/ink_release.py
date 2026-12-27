#!/usr/bin/env python3
"""Ink's version step, and the checks the carriers' sync routines run. Standard library only, no model.

Run from anywhere in the repository. "Raised" means above the version at the merge base with origin/main.

  ink_release.py version --summary <text> --breaking yes|no
      raise Ink/package.json (a minor step when breaking, else a patch step) and write Ink/CHANGELOG.md;
      run again, it raises nothing twice and adds only a new summary
  ink_release.py check               if anything under Ink/ changed: the version is raised and the CHANGELOG has it
  ink_release.py carriers <name>...  every plugin `sync.mjs --list` names is one of these
  ink_release.py sync Plugins/<name> copy Ink into each of that plugin's copies, then check them
  ink_release.py plugin Plugins/<name>
      the plugin's version is raised (plugin.json and marketplace.json), its CHANGELOG has it, and every copy of
      Ink in it is stamped with Ink's version
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

FLAGS = {"app": [], "mod": ["--mod"], "server": ["--server"]}
VENDORED = {"app": "ink", "mod": "ink-mod", "server": "ink-server"}


def out(*cmd: str) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def fail(message: str):
    sys.exit(f"ink_release: {message}")


def number(version: str) -> tuple[int, ...]:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        fail(f"{version!r} is not a version like 1.2.3")
    return tuple(int(p) for p in version.split("."))


def base_commit() -> str:
    try:
        return out("git", "merge-base", "HEAD", "origin/main").strip()
    except subprocess.CalledProcessError:
        fail("no merge base with origin/main: fetch it first")


def base_version(path: str) -> str | None:
    """The version in a JSON file at the merge base, or None when the file was not there."""
    try:
        text = out("git", "show", f"{base_commit()}:{path}")
    except subprocess.CalledProcessError:
        return None
    return json.loads(text)["version"]


def version_of(path: Path) -> str:
    return json.loads(path.read_text(encoding="utf-8"))["version"]


def raised(version: str, base: str | None) -> bool:
    return base is None or number(version) > number(base)


def has_heading(changelog: Path, version: str) -> bool:
    return changelog.is_file() and re.search(
        rf"^## {re.escape(version)}\s*$", changelog.read_text(encoding="utf-8"), re.M) is not None


def carriers() -> list[tuple[str, str]]:
    """(kind, folder) for every copy of Ink, as sync.mjs lists them."""
    return [tuple(line.split("\t")) for line in out("node", "Ink/scripts/sync.mjs", "--list").splitlines()]


def bump_ink(summary: str, breaking: str) -> None:
    summary = " ".join(summary.split())
    if not summary:
        fail("give a summary of the change")
    if breaking not in ("yes", "no"):
        fail(f"breaking is yes or no, not {breaking!r}")
    package, changelog = Path("Ink/package.json"), Path("Ink/CHANGELOG.md")
    base = base_version("Ink/package.json")
    now = version_of(package)
    major, minor, patch = number(base)
    target = f"{major}.{minor + 1}.0" if breaking == "yes" else f"{major}.{minor}.{patch + 1}"
    # already raised as far or further on this branch: keep it
    version = now if number(now) >= number(target) else target
    if version != now:
        text, count = re.subn(r'("version"\s*:\s*)"[^"]*"', rf'\g<1>"{version}"',
                              package.read_text(encoding="utf-8"), count=1)
        if not count:
            fail("Ink/package.json has no version")
        package.write_text(text, encoding="utf-8")

    log = changelog.read_text(encoding="utf-8") if changelog.is_file() else "# Changelog\n"
    bullet = f"- {'**Breaking.** ' if breaking == 'yes' else ''}{summary}"
    sections = re.split(r"(?m)^(?=## )", log)
    head, rest = sections[0], sections[1:]
    first = re.match(r"## (\d+\.\d+\.\d+)\s*\n", rest[0]) if rest else None
    if first and number(first.group(1)) > number(base):  # this branch's own entry
        lines = rest[0][first.end():].strip().splitlines()
        if bullet not in lines:
            lines.append(bullet)
        rest[0] = f"## {version}\n\n" + "\n".join(lines) + "\n\n"
    else:
        rest.insert(0, f"## {version}\n\n{bullet}\n\n")
    changelog.write_text(head.rstrip() + "\n\n" + "".join(rest).rstrip() + "\n", encoding="utf-8")
    print(f"Ink {base} -> {version}; Ink/CHANGELOG.md has: {bullet}")


def check_ink() -> None:
    base = base_commit()
    changed = out("git", "diff", "--name-only", base, "--", "Ink") + out(
        "git", "ls-files", "--others", "--exclude-standard", "--", "Ink")
    if not changed.strip():
        print("Ink is unchanged: no version needed")
        return
    version, before = version_of(Path("Ink/package.json")), base_version("Ink/package.json")
    if not raised(version, before):
        fail(f"Ink changed but Ink/package.json is still {before}: raise it and add it to Ink/CHANGELOG.md")
    if not has_heading(Path("Ink/CHANGELOG.md"), version):
        fail(f"Ink/CHANGELOG.md has no '## {version}' entry")
    print(f"Ink {before} -> {version}, in the CHANGELOG")


def known_carriers(names: list[str]) -> None:
    found = {folder.split("/")[1] for _, folder in carriers()}
    unknown = sorted(found - set(names))
    if unknown:
        fail(f"these plugins carry Ink and have no sync routine: {', '.join(unknown)}. "
             "Add .claude/orchestra/routines/ink-sync-<name>.toml and its step in ink-carriers.toml.")
    print("every carrier has a sync routine: " + ", ".join(sorted(found)))


def copies(plugin: str) -> list[tuple[str, str]]:
    found = [(kind, folder) for kind, folder in carriers() if folder in (plugin, f"{plugin}/app")]
    if not found:
        fail(f"{plugin} carries no copy of Ink (node Ink/scripts/sync.mjs --list)")
    return found


def sync(plugin: str) -> None:
    for kind, folder in copies(plugin):
        for check in ([], ["--check"]):
            subprocess.run(["node", "Ink/scripts/sync.mjs", *FLAGS[kind], *check, folder], check=True)


def check_plugin(plugin: str) -> None:
    manifest = f"{plugin}/.claude-plugin/plugin.json"
    version, before = version_of(Path(manifest)), base_version(manifest)
    name = json.loads(Path(manifest).read_text(encoding="utf-8"))["name"]
    if not raised(version, before):
        fail(f"{manifest} is still {before}: raise it, in marketplace.json too, and add it to the CHANGELOG")
    market = json.loads(Path(f"{plugin}/.claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    listed = [p.get("version") for p in market["plugins"] if p.get("name") == name]
    if listed != [version]:
        fail(f"{plugin}/.claude-plugin/marketplace.json says {listed}, plugin.json says {version}")
    if not has_heading(Path(f"{plugin}/CHANGELOG.md"), version):
        fail(f"{plugin}/CHANGELOG.md has no '## {version}' entry")
    ink = version_of(Path("Ink/package.json"))
    for kind, folder in copies(plugin):
        stamp = Path(folder, "vendor", VENDORED[kind], "VERSION").read_text(encoding="utf-8")
        if stamp.splitlines()[0] != f"Ink {ink}":
            fail(f"{folder}/vendor/{VENDORED[kind]} is stamped {stamp.splitlines()[0]!r}, Ink is {ink}: sync again")
    print(f"{name} {before} -> {version}, with Ink {ink}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="ink_release.py")
    commands = parser.add_subparsers(dest="command", required=True)
    bump = commands.add_parser("version")
    bump.add_argument("--summary", required=True)
    bump.add_argument("--breaking", required=True)
    commands.add_parser("check")
    commands.add_parser("carriers").add_argument("names", nargs="+")
    commands.add_parser("sync").add_argument("plugin")
    commands.add_parser("plugin").add_argument("plugin")
    args = parser.parse_args()
    import os
    os.chdir(out("git", "rev-parse", "--show-toplevel").strip())
    if args.command == "version":
        bump_ink(args.summary, args.breaking)
    elif args.command == "check":
        check_ink()
    elif args.command == "carriers":
        known_carriers(args.names)
    else:
        {"sync": sync, "plugin": check_plugin}[args.command](args.plugin.rstrip("/"))


if __name__ == "__main__":
    main()
