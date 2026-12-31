"""One pull request per release: the settings in force in words, and the parts a machine does the same way each time
(`orchestra.py release <action>`): the title, the body's skeleton, the commit subject check and the tag. The steps are
in skills/conduct/references/release.md. Nothing here pushes, merges, opens a request or makes a release.

Standard library only. No model calls.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from .settings import PLUGIN_ROOT

RULES_FILE = PLUGIN_ROOT / "skills" / "conduct" / "references" / "release.md"
HOSTS = {"github": ("GitHub", "gh", "pull request"), "gitlab": ("GitLab", "glab", "merge request")}
SECTIONS = ("Summary", "Backlog items", "Decisions made on this branch", "Documentation", "Verification",
            "Review notes", "Before merging", "Open questions")
_VERSION = re.compile(r"v?(\d+\.\d+\.\d+)")
_SUBJECT = re.compile(r"v(\d+\.\d+\.\d+) : (\S.*)")
_BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,100}")


class ReleaseError(Exception):
    """Why an action is refused."""


def _git(project, *args) -> str | None:
    """The command's output, or None when it fails."""
    try:
        done = subprocess.run(["git", "-C", str(project), *args], capture_output=True, text=True, errors="replace",
                              timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def host(project) -> str | None:
    """"github" or "gitlab", by the host name of the origin remote (else the first remote); None for anything else."""
    url = _git(project, "remote", "get-url", "origin")
    if not url:
        names = (_git(project, "remote") or "").split()
        url = _git(project, "remote", "get-url", names[0]) if names else None
    if not url:
        return None
    found = re.match(r"(?:[a-z+]+://)?(?:[^/@]+@)?([^/:]+)[/:]", url, re.IGNORECASE)
    name = found.group(1).lower() if found else ""
    return next((key for key in HOSTS if key in name), None)


def _stop_reason(project) -> str | None:
    """Why no request can be opened here, or None."""
    found = host(project)
    if found is None:
        return "this project's remote is neither GitHub nor GitLab"
    title, tool, _ = HOSTS[found]
    if not shutil.which(tool):
        return f"the remote is on {title} and {tool} is not installed"
    return None


def base_branch(values: dict, project) -> str:
    """The setting's branch; with "auto" the remote's default branch, else main or master."""
    given = values["conduct.pr_base"].strip()
    if given != "auto" and _BRANCH.fullmatch(given):
        return given
    head = _git(project, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if head and head.startswith("origin/"):
        return head[len("origin/"):]
    for name in ("main", "master"):
        if _git(project, "rev-parse", "--verify", "--quiet", "refs/heads/" + name):
            return name
    return "main"


def own_skills(project) -> list:
    """The names of the project's own release skills."""
    return sorted(path.parent.name for path in Path(project).glob(".claude/skills/*/SKILL.md")
                  if "release" in path.parent.name.lower())


def _one_line(text: str) -> str:
    return " ".join(str(text).split())[:200]


def trailers(values: dict) -> list:
    return [line for line in (_one_line(v) for v in values["conduct.commit_trailers"][:10]) if line]


def _optional(values: dict, key: str) -> str:
    """A text setting's line, "" for none."""
    text = _one_line(values[key])
    return "" if text.lower() == "none" else text


def _settings_lines(values: dict, project) -> list:
    base = base_branch(values, project)
    return [f"- Base branch: {base}.",
            f"- Commit trailers: {'; '.join(trailers(values)) or 'none'}. Footer: "
            f"{_optional(values, 'conduct.pr_footer') or 'none'}.",
            f"- Atlas commit straight to {base}: {'on' if values['conduct.atlas_commit_to_base'] else 'off'}. Release "
            f"artefact: {_optional(values, 'conduct.release_artifact') or 'none'}."]


# What the first releases taught, said the same way in the rules file.
LESSON_LINES = (
    "- Review with the project's own review routine where it has one, and check that the review's report names no "
    "unread file.",
    "- Reviews keep finding new Mediums: at most two fix rounds, then what is left is filed as tickets; where a "
    "Critical is left, ask the user.",
    "- Before marking it ready, in this order: review, fixes, tickets filed from the review, atlas, final checks on "
    "that head, then mark ready. A later commit means the final checks again.",
)


def atlas_lines(base: str, version: str = "<x.y.z>") -> list:
    """How the atlas is brought up to date once the merge has deleted the release branch."""
    return [
        "- After the merge deletes the release branch, bring the atlas up to date from a new branch that tracks the "
        f"base: `git fetch origin`, `git worktree add --track -b planning/atlas-v{version} <scratch folder> "
        f"origin/{base}`, then `/charter:run` in that folder.",
        "- Commit the built pages there, push with `git push -u origin HEAD` and open a request for it. Only when the "
        f"setting to commit the atlas straight to {base} is on, and the branch accepts it: `git push origin "
        f"HEAD:{base}` instead.",
    ]


def brief_lines(values: dict, project, added: bool = False) -> list:
    """What a Lead's brief says about requests; `added` for added jobs, whose message grants nothing."""
    if values["conduct.pr_per"] == "job":
        return ["", "Pull requests: one per job (conduct.pr_per job)."]
    lines = ["", "Pull requests (settings in force):",
             f"- One per release version (conduct.pr_per release), not one per job. Before any branch or commit, read "
             f"{RULES_FILE} and follow it."]
    stop = _stop_reason(project)
    if stop:
        lines.append(f"- Stop: {stop}. Say so, open no request and merge nothing.")
    else:
        title, tool, request = HOSTS[host(project)]
        lines.append(f"- Host: {title}: a {request}, with {tool}.")
    lines += _settings_lines(values, project)
    lines += [*LESSON_LINES, *atlas_lines(base_branch(values, project))]
    if not values["conduct.merge_without_asking"]:
        lines.append('- Merging: ask the user before each merge ("Merge it" / "Not yet"), with the link, title and '
                     "finding counts (conduct.merge_without_asking is off).")
    elif not added:
        lines.append("- Merging: without asking is on for this project (conduct.merge_without_asking), once checks "
                     "pass.")
    skills = own_skills(project)
    named = f" ({', '.join(skills)})" if skills else ""
    lines.append(f"- A release skill of this project{named} wins where it says something else.")
    return lines


def conductor_line(values: dict) -> str:
    if values["conduct.pr_per"] == "job":
        return "- One pull request per job (conduct.pr_per job)."
    return (f"- One pull request (merge request on GitLab) per release version, not per job (conduct.pr_per release): "
            f"whoever does the release follows {RULES_FILE}. A release skill of the project wins where it says "
            "something else.")


def session_line(values: dict) -> str:
    """The line of an unnested session's brief; "" keeps the brief as it is."""
    if values["conduct.pr_per"] == "job":
        return ""
    return (f"- One pull request or merge request per release version: read {RULES_FILE} and follow it. A release "
            "skill of the project wins where it says something else.")


def _version(text: str | None) -> str:
    found = _VERSION.fullmatch((text or "").strip())
    if not found:
        raise ReleaseError("--version is needed, as 1.2.3")
    return found.group(1)


def title_case(words: str) -> str:
    """Each word starts with a capital; a word that has one already (API, iOS) is kept."""
    return " ".join(w if any(c.isupper() for c in w) else w[:1].upper() + w[1:] for w in words.split())


def title(version: str, words: str | None) -> str:
    version = _version(version)
    if not (words or "").strip():
        raise ReleaseError("--words is needed")
    return f"v{version} - {title_case(words)}"


def body(values: dict, shipped: list, items: list) -> str:
    lines = []
    for section in SECTIONS:
        lines += [f"## {section}", ""]
        if section == "Backlog items":
            for heading, found in (("Shipped", shipped), ("Not built yet", items)):
                lines += [f"### {heading}", "", *([f"- {_one_line(x)}" for x in found] or ["None."]), ""]
    footer = _optional(values, "conduct.pr_footer")
    if footer:
        lines += [footer, ""]
    return "\n".join(lines).rstrip() + "\n"


def subject_problem(subject: str, version: str) -> str | None:
    found = _SUBJECT.fullmatch(subject)
    if not found or found.group(1) != version:
        return f"not 'v{version} : Title Case Words'"
    if title_case(found.group(2)) != " ".join(found.group(2).split()):
        return "not in Title Case"
    return None


def check(project, version: str, subject: str | None, since: str | None) -> list:
    """One line for each subject that is not as it should be: `subject`, or every commit of `since`..HEAD."""
    version = _version(version)
    if subject is not None:
        subjects = [subject]
    elif since and _BRANCH.fullmatch(since):
        listed = _git(project, "log", "--no-merges", "--format=%s", f"{since}..HEAD")
        if listed is None:
            raise ReleaseError(f"git could not list {since}..HEAD")
        subjects = [line for line in listed.split("\n") if line]
    else:
        raise ReleaseError("--subject or --from <base branch> is needed")
    return [f"{line}: {why}" for line, why in ((s, subject_problem(s, version)) for s in subjects) if why]


def tag(values: dict, project, version: str, commit: str | None, words: str | None) -> str:
    """Make the annotated tag, here only, on a merge commit of the base branch. Returns what to run next."""
    name = "v" + _version(version)
    message = title(version, words)
    stop = _stop_reason(project)
    if stop:
        raise ReleaseError(f"{stop}: stop here")
    if not commit or not _BRANCH.fullmatch(commit):
        raise ReleaseError("--commit is needed: the merge commit")
    sha = _git(project, "rev-parse", "--verify", "--quiet", commit + "^{commit}")
    if not sha:
        raise ReleaseError(f"{commit} is not a commit here: fetch first")
    if len((_git(project, "rev-list", "--parents", "-n", "1", sha) or "").split()) < 3:
        raise ReleaseError(f"{commit} is not a merge commit")
    base = base_branch(values, project)
    if not any(_git(project, "merge-base", "--is-ancestor", sha, ref) is not None
               for ref in (f"refs/remotes/origin/{base}", f"refs/heads/{base}")):
        raise ReleaseError(f"{commit} is not on {base}: fetch first")
    if _git(project, "rev-parse", "--verify", "--quiet", "refs/tags/" + name):
        raise ReleaseError(f"the tag {name} is already there")
    if _git(project, "tag", "-a", name, "-m", message, sha) is None:
        raise ReleaseError(f"git could not make the tag {name}")
    tool = HOSTS[host(project)][1]
    quoted = "'" + message.replace("'", "'\\''") + "'"
    made = (f"gh release create {name} --verify-tag --title {quoted} --notes-file <file>" if tool == "gh"
            else f"glab release create {name} --name {quoted} --notes-file <file>")
    artifact = _optional(values, "conduct.release_artifact")
    return (f"Tag {name} made here; nothing is pushed.\nThen run:\n  git push origin refs/tags/{name}\n  {made}"
            + (f"\nAttach to the release: {artifact}" if artifact else "")
            + "\nWhere the project has an atlas:\n" + "\n".join(atlas_lines(base, name[1:])))


def run(args, values: dict, project: Path) -> int:
    """One `release` action. A refusal is one line, exit 1."""
    try:
        if args.action == "settings":
            print("\n".join(brief_lines(values, project)[1:]))
            stop = _stop_reason(project)
            return 1 if stop and values["conduct.pr_per"] == "release" else 0
        if args.action == "title":
            print(title(args.version, args.words))
        elif args.action == "body":
            print(body(values, args.shipped, args.item), end="")
        elif args.action == "check":
            problems = check(project, args.version, args.subject, args.since)
            print("\n".join(problems) or "Commit subjects: all good.")
            return 1 if problems else 0
        else:
            print(tag(values, project, args.version, args.commit, args.words))
    except ReleaseError as exc:
        print(f"Refused: {exc}.")
        return 1
    return 0
