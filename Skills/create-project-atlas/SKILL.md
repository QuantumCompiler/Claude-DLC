---
name: create-project-atlas
description: Use when the user runs /create-project-atlas, or asks for a Project Atlas, or for one page (a Claude artifact) that shows where a project stands against its goal together with its roadmap and every ticket of its work queue — "mirror the tickets in an artifact", "a status page for this project", "put the roadmap and the issues on one page", "consolidate the tickets into the artifact" — for a project whose queue is GitHub Issues or Jira. Also use when an existing atlas must be rebuilt, republished, restyled or re-sectioned, or when a roadmap or ticket changed in a project that has one.
---

# Create a Project Atlas

A **Project Atlas** is one self-contained HTML page, published as a Claude artifact, that a person opens to see where a project stands and to read any ticket whole. A script builds it from the project's documents and its tracker, so it is rebuilt, never edited.

**The rule everything follows from: the tracker is the authority and the page is a copy.** The page is generated in one pass from the tracker as it is now. Nothing on it is typed by hand, nothing is carried over from an older build, and if the tracker cannot be read the build stops.

The builder ships with this skill in `assets/atlas/` (Python 3, standard library only). Copy it into the project; do not write a new one.

## What the page is

Read [references/page.md](references/page.md) before changing the page's shape. In short:

- **Home page**, in this order: the header (project, title, one-liner, the date built and the sentence naming the tracker as the authority); **Where the project stands** (the goal, a few computed status lines, the path to the goal); the **legend** of ticket states; **Find a ticket** (a search over every ticket); one **card per section**.
- **One page per section**, opened from its card. Each has a bar with **← Home** and the other sections, a filter for its tickets, and a **Back to the home page** link at the foot. Five sections: Completed Work, Current Work, Planned Work, Future Work, Maintenance.
- **Every ticket whole**, drawn once, as a closed row that opens: its state, type, priority, what blocks it and what it blocks (links to those cards), a link to the tracker, and its full body rendered.

## Steps

### 1. Ground

Find, without asking: the tracker (a GitHub repository with issues, or a Jira site and project key, usually named in the project's CLAUDE.md or queue page); the roadmap, spec and record-of-finished-work documents; whether an atlas already exists (an artifact link in CLAUDE.md, an `atlas.json`, a builder folder). If one exists, go to **Rebuilding**.

Check the tracker answers now (`gh issue list -R <repo> --limit 1`, or one Jira search). If it does not, stop and say so.

### 2. Settle what is the user's

Ask only what the project does not answer, in one round, recommendation first:

- **The page's title and name** (default "Project Atlas") and the line above it (default: the project's name).
- **The goal**, when the spec has no section that states it: the page opens with it, so do not invent one.
- **Theme**: dark (default) or light.
- **Scope**, for a tracker that holds several applications: one atlas per application (default), or one for all.

Everything else has a default in [references/settings.md](references/settings.md); take it and say so.

### 3. Install the builder

Copy `assets/atlas/` (`build.py`, `render.py`, `sources.py`, `style.css`) into the project's scripts folder as `project-atlas/`, and write `atlas.json` beside it. `atlas.example.json` is a GitHub project's; for Jira replace `source` with `{"kind": "jira", "site": "<site>"}`. Keep `links.blob_base` and `merges.repo` only when the code is on GitHub, and leave out any key whose default suits. Every key is in [references/settings.md](references/settings.md). The built page is never committed; the builder and `atlas.json` are.

### 4. Build

- **GitHub:** `python3 <scripts>/project-atlas/build.py --config <scripts>/project-atlas/atlas.json --out <scratch>/atlas.html` from the repository's root.
- **Jira:** first save the search results to files, as [references/sources.md](references/sources.md) says, then add `--tickets <file> <file> ...`.

The build ends with `checks passed` or `CHECKS FAILED` and an exit code. A failed check is a bug in the settings or the documents: fix the cause. Read every `note:` line it prints (a roadmap that names tickets the tracker did not return; no goal found) and resolve or report each.

### 5. Look at it

Counts in the build's report must equal the tracker's (total, closed, open per release). Then look at the page itself: screenshot the home page, one section page (`#planned`) and one opened ticket, at desktop width and at 400 pixels wide. A ticket's address is `#issue-` plus its key in lower case with other characters as hyphens (`#issue-12`, `#issue-acm-12`); an address that names nothing shows the home page. Headless Chrome will not go narrower than about 500 pixels: for the narrow view, screenshot a small page that holds the atlas in a 400-pixel-wide iframe. Check that the goal reads as a goal, the path's steps are in order, and a ticket's body has no raw markdown. The built-in browser cannot open a local file: use headless Chrome (`--headless=new --screenshot=... file://...`) or another local browser.

### 6. Publish

Read the artifact tools' guide first if this session has not published yet. Publish `atlas.html` as `index.html`:

- **First time:** a new artifact. The artifact's own title is the project's name (the page's heading is the `title` setting). It starts private to the user. Write its link and slug into `atlas.json` (`artifact`).
- **After that:** a new version of the same artifact: read its live version, then publish over it.

**A version conflict** means another publish landed first. The page is fully generated, so nothing of theirs is merged: read the live version id again and publish the fresh build over it. Never publish an older file to resolve a conflict.

Sharing is the user's: the page holds every ticket's text, so say that before they share it.

### 7. Wire the upkeep

Add one rule to the project's root CLAUDE.md, and, where the project has them, to its contributor guide's checklist and to each skill that creates, edits or closes tickets:

> **The roadmap and every ticket are mirrored to the Project Atlas** (`<artifact link>`): the tracker stays the authority. When the roadmap document changes, or a ticket is created, edited or closed, rebuild the page with `<the build command>` and publish it as a new version of that artifact, in the same pass.

For Jira, the rule also says to save the search results afresh first (step 4), since the build command reads files.

### 8. Report

The artifact's link; the counts per section; every `note:` the build printed and what was done about it; what was defaulted; what was not verified (for example, the published page in a browser).

## Rebuilding

Run the build command, check the counts, publish as a new version. A request to change the page's **content** is a change to the tracker or the documents, never to the HTML. A request to change its **shape** (order of the home page's parts, a section's name, the theme) is a change to `atlas.json` (a renamed section keeps its address, so `#planned` still opens it), or, when no setting covers it, to the project's copy of the builder; then rebuild, look, publish. Commit builder and settings changes only when the user asks.

## Quick reference

| To | Do |
|---|---|
| Build (GitHub) | `python3 build.py --config atlas.json --out <scratch>/atlas.html` |
| Build (Jira) | the same, with `--tickets <saved search results>` |
| Keep what was read, for a replay | add `--dump model.json`; replay with `--model model.json` |
| Rename the page or a section | `title`, `sections.<id>.title` in `atlas.json` |
| Change colours | `theme`, `colors` in `atlas.json` |
| Run the skill's own tests | `python3 tests/run.py` in this skill's folder |

## Common mistakes

| Mistake | Instead |
|---|---|
| Editing the HTML, or patching the published page | Change the tracker, the documents or `atlas.json`, and rebuild |
| Writing a fresh builder for the project | Copy `assets/atlas/`; change settings first, the copy second |
| Building from a saved model or old search results after tickets changed | Read the tracker again for every publish |
| Passing ticket text through the conversation to get it into a file (Jira) | Save the search answers as files and pass their paths |
| Drawing a ticket's summary instead of its body | The page shows each ticket whole; the builder already does |
| Publishing when the build said `CHECKS FAILED` | Fix the cause; a failed check is never published |
| Resolving a publish conflict with an old file | Rebuild, read the live version, publish the new build |
| Committing the built page | Only the builder and `atlas.json` are committed, and only when asked |
