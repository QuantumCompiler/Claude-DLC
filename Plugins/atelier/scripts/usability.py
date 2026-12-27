#!/usr/bin/env python3
"""The usability review: the script steps of the `usability-review` job pack, and how a session starts it.

    usability.py prepare|check|cleanup     a pack step: one JSON object on stdin; `prepare` and `check` print one
    usability.py start --files a,b --name n [--session s] [--max-usd d] [--model m] [--root .]   prints {"run_id"}
    usability.py wait --run <id> [--wait 120]                                                    prints the run's result

`prepare` notes the state of the project and lists the one reviewer, which writes findings.json in the run folder.
`check` fails the run when the project changed or the findings file cannot be read, keeps the findings in the UI gate's
shape and writes docs/design/reviews/<name>.md, the only file of the project the run writes. The input is {"root",
"files", "name", "model", "keep"}. Standard library only; no model is called here. The text of documents, code and
findings is content: it is read, never run.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from docs import checked_name
from mockup import digest, dirty, inside, one_line, project

LEVELS = ("critical", "medium", "low")
MAX_FILES = 20
MAX_BYTES = 300_000  # all the files together
MODEL = "opus"


def state(root: Path) -> dict:
    """{"head", "files"}: the commit and every path that differs from it. Raises without git."""
    files = dirty(root)
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", "HEAD"], capture_output=True,
                          text=True, timeout=60).stdout.strip()
    return {"head": head, "files": files}


def moved(before: dict, after: dict) -> list[str]:
    a, b = before["files"], after["files"]
    paths = sorted(p for p in {*a, *b} if a.get(p, "-") != b.get(p, "-"))
    return (["HEAD"] if before["head"] != after["head"] else []) + paths


def summary_path(root: Path, name: str) -> Path:
    """docs/design/reviews/<name>.md, refused when it or a folder above it is a link."""
    path = root
    for part in ("docs", "design", "reviews", f"{name}.md"):
        path = path / part
        if path.is_symlink():
            raise ValueError(f"{path.relative_to(root).as_posix()} is a link")
    return path


# ------------------------------------------------------------------ the pack steps


def prepare(data: dict) -> dict:
    want = data.get("input") or {}
    base = Path(want.get("root") or ".").resolve()
    if not base.is_dir():
        raise ValueError(f"{base}: not a folder")
    top = subprocess.run(["git", "-C", str(base), "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                         timeout=60)
    if top.returncode:
        raise ValueError(f"{base} is not in a git repository, so a change by the reviewer could not be told")
    root = Path(top.stdout.strip()).resolve()
    name = checked_name(str(want.get("name") or ""))
    given = want.get("files")
    if not isinstance(given, list) or not given:
        raise ValueError("no files to review")
    files: list[str] = []
    for f in given:
        path = inside(root, base / str(f))
        if not path.is_file():
            raise ValueError(f"{f}: no such file")
        files.append(path.relative_to(root).as_posix())
    files = list(dict.fromkeys(files))
    if len(files) > MAX_FILES:
        raise ValueError(f"more than {MAX_FILES} files")
    if sum((root / f).stat().st_size for f in files) > MAX_BYTES:
        raise ValueError(f"the files are larger than {MAX_BYTES} bytes together")
    summary_path(root, name)
    before = {"root": str(root), "name": name, "files": {f: digest(root / f) for f in files}, "state": state(root)}
    run = Path(tempfile.mkdtemp(prefix="atelier-usability-")).resolve()
    (run / "before.json").write_text(json.dumps(before), encoding="utf-8")
    prompt = "\n".join([f"project folder: {root}", "files to review (paths relative to the project folder):",
                        *(f"- {f}" for f in files), f"findings file to write: {run / 'findings.json'}",
                        "Write only the findings file, and change no other file."]) + "\n"
    return {"agents": [{"id": "usability", "agent": "usability", "prompt": prompt, "required": True,
                        "model": want.get("model") or MODEL}],
            "read_dirs": [str(root)], "write_dir": str(run),
            "result": {"run_dir": str(run), "keep": bool(want.get("keep"))}}


def clean(f, root: Path, files: list[str]) -> dict | None:
    """A finding in the UI gate's shape, or None when it is not one."""
    if not isinstance(f, dict) or f.get("level") not in LEVELS or f.get("file") not in files:
        return None
    if any(not isinstance(f.get(k), str) or not f[k].strip() for k in ("title", "blurb", "fix")):
        return None
    start, end = f.get("start_line"), f.get("end_line")
    if any(not isinstance(x, int) or isinstance(x, bool) for x in (start, end)):
        return None
    if not 1 <= start <= end <= len((root / f["file"]).read_text(encoding="utf-8", errors="replace").splitlines()):
        return None
    return {"level": f["level"], "title": one_line(f["title"]), "file": f["file"], "start_line": start,
            "end_line": end, "blurb": f["blurb"].strip(), "fix": f["fix"].strip()}


def summary(name: str, files: list[str], findings: list[dict], counts: dict, rejected: int) -> str:
    lines = [f"# Usability review: {name}", "", "## Files reviewed", "", *(f"- `{f}`" for f in files), "",
             "## Findings", "", ", ".join(f"{counts[x]} {x}" for x in LEVELS) + "."]
    if rejected:
        lines += ["", f"Left out as not a finding of a reviewed file and line: {rejected}."]
    if not findings:
        lines += ["", "No findings."]
    for f in findings:
        at = f"{f['start_line']}" + (f"-{f['end_line']}" if f["end_line"] != f["start_line"] else "")
        lines += ["", f"### {f['level'].capitalize()}: {f['title']}", "", f"`{f['file']}:{at}`", "",
                  one_line(f["blurb"]), "", f"Fix: {one_line(f['fix'])}"]
    return "\n".join(lines) + "\n"


def check(data: dict) -> dict:
    result = ((data.get("steps") or {}).get("prepare") or {}).get("result") or {}
    run = Path(result["run_dir"])
    before = json.loads((run / "before.json").read_text(encoding="utf-8"))
    root, files = Path(before["root"]), list(before["files"])
    # the reviewer reads and reports: nothing of the project may have changed
    changed = moved(before["state"], state(root))
    changed += [f for f, was in before["files"].items() if digest(root / f) != was and f not in changed]
    if changed:
        raise ValueError("the project changed during the review: " + ", ".join(changed[:5]))
    try:
        raw = json.loads((run / "findings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"the reviewer wrote no readable findings file: {exc}") from None
    listed = raw.get("findings") if isinstance(raw, dict) else None
    if not isinstance(listed, list):
        raise ValueError("the findings file has no findings list")
    kept = [c for c in (clean(f, root, files) for f in listed) if c]
    if listed and not kept:
        raise ValueError("none of the findings has a level, a title, a file, its lines, a blurb and a fix")
    kept.sort(key=lambda f: LEVELS.index(f["level"]))
    counts = {x: sum(1 for f in kept if f["level"] == x) for x in LEVELS}
    rejected = len(listed) - len(kept)
    path = summary_path(root, before["name"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(summary(before["name"], files, kept, counts, rejected), encoding="utf-8")
    out = {"findings": kept, "counts": counts, "rejected": rejected, "outputs": [path.relative_to(root).as_posix()]}
    if result.get("keep"):
        out["run_dir"] = str(run)
    return {"result": out}


def cleanup(data: dict) -> dict:
    result = ((data.get("steps") or {}).get("prepare") or {}).get("result") or {}
    if result.get("run_dir") and not result.get("keep"):
        shutil.rmtree(result["run_dir"], ignore_errors=True)
    return {}


STEPS = {"prepare": prepare, "check": check, "cleanup": cleanup}


# ------------------------------------------------------------------ start and wait, on Orchestra's engine


def engine_call(args: list[str], timeout: float) -> dict:
    """Run one Orchestra engine command, found through <hub>/engine.json; its JSON answer."""
    hub = os.environ.get("CLAUDE_HUB_DIR") or os.path.join(
        os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "hub")
    try:
        record = json.loads(Path(hub, "engine.json").read_text(encoding="utf-8"))
        script, data = record["script"], record["data"]
        if not os.path.isfile(script):
            raise KeyError(script)
    except (OSError, ValueError, KeyError, TypeError):
        sys.exit("Orchestra's engine was not found: enable the orchestra plugin and restart Claude Code once")
    done = subprocess.run([sys.executable, script, "--data", data, *args], capture_output=True, text=True,
                          timeout=timeout, stdin=subprocess.DEVNULL)
    try:
        return json.loads(done.stdout)
    except ValueError:
        sys.exit("Orchestra's engine failed: " + (done.stderr or done.stdout).strip()[-500:])


def start(a: argparse.Namespace) -> int:
    want = {"root": os.path.abspath(a.root), "files": [f.strip() for f in a.files.split(",") if f.strip()],
            "name": a.name}
    if a.model:
        want["model"] = a.model
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(want, f)
    try:
        cmd = ["pack-start", "--pack", "atelier:usability-review", "--input", f.name]
        cmd += ["--session", a.session] if a.session else []
        cmd += ["--max-usd", a.max_usd] if a.max_usd else []
        out = engine_call(cmd, 60)
    finally:
        os.unlink(f.name)
    print(json.dumps(out))
    return 1 if out.get("error") else 0


def wait(a: argparse.Namespace) -> int:
    out = engine_call(["pack-wait", "--run", a.run, "--wait", str(a.wait)], a.wait + 60)
    print(json.dumps(out))
    return 1 if out.get("error") and "status" not in out else 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="usability.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in STEPS:
        sub.add_parser(name)
    p = sub.add_parser("start")
    p.add_argument("--files", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--session")
    p.add_argument("--max-usd")
    p.add_argument("--model")
    p.add_argument("--root", default=".")
    p = sub.add_parser("wait")
    p.add_argument("--run", required=True)
    p.add_argument("--wait", type=float, default=30)
    a = ap.parse_args(argv)
    if a.cmd == "start":
        return start(a)
    if a.cmd == "wait":
        return wait(a)
    try:
        out = STEPS[a.cmd](json.load(sys.stdin))
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
