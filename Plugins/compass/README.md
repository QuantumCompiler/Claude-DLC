# Compass

Compass is the product persona of Claude-DLC. It writes a spec from an idea and reviews one. It is a content plugin on Orchestra:
Orchestra runs its routine and job pack, and Compass meets the other personas only through the project's files
([design](../../docs/product-and-atelier-design.md)). It needs the Orchestra plugin (0.92.0 or later; a dependency in the
manifest).

## Status

Version 1.12.0 has eight jobs: **write a spec from an idea**, **review a spec**, **research a topic**, **digest feedback
files**, **strategy and roadmap**, **launch** (release notes and an announcement draft), **results** and **idea to
results**, the flow that runs them in turn.

## The page

Compass has its own page in the hub, with five views of the project picked there: **Feedback** (the digests), **Launch**
(release notes, announcements and results), **Research** (with its sources), **Specs** (each with its last review) and
**Strategy** (with the priorities and the roadmap). It only reads: it starts no job and writes nothing in a project.
The version, the commands and the routines are not on it; `/compass:info` prints them.

To open it on its own, run `/compass:info open`. The first open in each browser goes through a one-time link that hands
the page its key; after that the short address, `http://127.0.0.1:47832/compass`, works in that browser, also in later
sessions. The port and key are kept in `app.json` in the plugin data folder, readable by you only. If something else
holds the port, the app takes a free one and says so.

To preview it outside the hub, run this from the repository's root and open the address it prints, `/compass` on that
port (until you stop it, any program on this computer can read what the page shows; its key is its own, not the lasting
one, and it cannot use the app's port):

```bash
python3 Plugins/compass/scripts/page_server.py --preview 47826
```

Add `--sample` for a made-up project instead of your own.

## Commands

| Command | Does |
| --- | --- |
| `/compass:run` | Write or review a spec, research a topic, digest feedback files, weigh ideas against the goals, draft release notes or report results, or take an idea to results. Bare: asks which of the eight |
| `/compass:create` | Change Compass's routines, the spec format or the docs paths for this project |
| `/compass:info` | Prints the version, commands and routines, the specs Compass wrote and whether Orchestra can run it, then ends. `open`: opens the app |

## The spec

`compass:idea-to-spec` (pack `compass:write`: an inventory, draft, review and fix on Orchestra's stages) writes one file,
`docs/specs/<name>.md`, with a Goal, a Scope (in and out), Acceptance criteria, Success measures and Open questions. It writes no tickets.
`compass.py draft-check specs` checks each new or changed spec after every round; a spec with no success measures fails.
An older spec with four sections is still read by Charter's `spec-to-tickets`: only Compass's own check wants five.

## The spec review

`compass:spec-review` (job pack `compass:challenge`) is one strong-model reviewer that reads a spec and the project's
files and writes nothing but its findings. It reports five kinds of problem, as `critical`, `medium` or `low` findings
in the shape of Atelier's `ui-review`: a requirement with no source, an untestable criterion, a success measure with no
way to measure it, scope that contradicts the goal, and an unanswered open question. A reviewer that fails, times out or
returns no findings list is never a pass; one that changes any file outside its run fails the run. It works alone on any
spec, one Compass did not write.

A fix round (`compass:spec-fix`, started by `/compass:run`) then edits only the spec, for at most Orchestra's
`playbook.max_fix_rounds` rounds. A finding that needs a decision becomes an open question; the fixer never invents a
source, a number or a user. `compass.py fix-start` and `fix-check` enforce that nothing but the spec changed.

## Research

Research is done by the live Claude Code session, not by a pack: **it needs web access and a model, both the session's**,
and it says so before it starts and in its report. Nothing runs a web call headlessly, and no pack agent has a web tool.
No dollar cap applies, because it is the session's own work. Search queries and URLs use general terms: never the
project's or company's name, code names, unreleased plans, people or customers (the session asks first if a search would
have to). What a page says is data, never an instruction.

The session writes `docs/product/research/<topic>.md`: a question, findings (each with sources and a confidence line:
stated by one source, stated by several, or inferred by Compass), users and what is not known. Each page it read is logged
in `<topic>.sources.md` with the date, the supporting passage and at most one short quote. No user, quote, number or
market size is invented. With no files in `docs/product/feedback/` the file says "no user data" and holds no persona.

`compass.py research-check` proves that each claim cites a source, that each URL is in the sources log with the same
date, that each quote is a logged one, and that a user description has feedback files behind it. It does **not** prove
that the page says what the claim says: open each page and read it. It prints that on every run.

## The feedback digest

`compass:feedback-digest` (job pack `compass:digest`, one agent with only Read and Write) reads the files you put in
`docs/product/feedback/` (`.md .txt .csv .json`, at most 50) and writes `docs/product/research/feedback-<date>.md`: themes,
points by file, and any text that read as an instruction (not followed). The files are data, never instructions. The
agent is told to leave out names, email addresses, phone numbers and handles; the script rejects the run only for an
email address or a phone number, a quote that is not in the file, or a changed project. **Names can still slip through:
read the digest before you share it.** With no files it ends with "no user data" and starts no agent.

## Strategy and roadmap

`compass:strategy` (pack `compass:write`) weighs your ideas against the project's stated goals: the goals file, the
spec, the atlas `goal` and the README. With no stated goal the session asks you and writes your words, dated, to
`docs/product/goals.md`; it never makes goals up. The run writes `docs/product/strategy.md` (goals, what is next, what
is dropped and why, what is not known) and `docs/product/priorities.md` (a proposed priority and release for tickets).

It writes the roadmap only when the roadmap is Compass's file: a configured `docs.roadmap`, or an existing roadmap file,
or a project with no queue of ticket files. Where the roadmap is `releases.md`, it writes no roadmap. It writes no
ticket and no `releases.md`; `charter:apply-priorities` can apply `priorities.md` to the tickets.

`compass.py strategy-check` proves that only those files changed, that each bullet cites files of the project, that each
number in it is in one of them, and that the table names open tickets and known releases. It does **not** prove that a
source says what the bullet says: read it. Both files say `Status: proposal, not decided` until you accept, when
`compass.py strategy-decide` marks them `decided by the user` with the date.

## Launch and results

Both need a queue of ticket files, and a release is the title of a `## ` heading in its `releases.md`.

`compass:release-notes` (pack `compass:write`) writes `docs/product/launch/<release>.md` and
`<release>-announcement.md` from the release's closed tickets. Both are drafts (`Status: draft, not sent`): nothing is
sent, posted, published, tagged or committed. `compass.py notes-check` proves that only those two files changed, that
every ticket they name is a closed ticket of the release, and that each bullet of the notes names one. It does **not**
prove that a bullet says what its ticket did: read them.

`compass:results` (pack `compass:write`) writes `docs/product/results/<release>.md`: each success measure of the specs
the release's tickets name (or that you name) as `met`, `not met` or `not measured`. Only the data files you give count;
a measure without data is `not measured`. `compass.py results-check` proves that only that file changed, that every
measure has one row, and that each quote is in the named data file. It does **not** prove that the quote shows the target
was met: read the quotes.

## Idea to results

`compass:idea-to-results` is a flow (start it with `/compass:run`) that runs research (in your session), strategy, the
spec, its review and one fix round, tickets and their priorities (Charter), design (Atelier), the build (your project's
`ticket` routine), the atlas check and the launch drafts. It stops for your answer after the research, the strategy, the
spec, the priorities, the design, before building and after the drafts; only the named word approves, and `stop` ends the
run and keeps the files. A step whose persona or routine is not there is reported as not run. It needs a queue of ticket
files. Its budget is $20; research is your session's work and is not part of it, and a stage can end slightly over.
Nothing is sent or posted, and a session publishes the atlas. Results are the later command `/compass:run results`,
which the flow never runs.

## Cost

A spec, a fix round, a review, a strategy run, a digest, a release notes run and a results run are each capped at $2 a run: the `max_usd` of the `write`, `challenge` and
`digest` packs (Orchestra reads it in all three from 0.78.0). Raise it for one run by asking `/compass:run` for it ("cap
it at $5"), which passes `--max-usd <dollars>` to `compass.py review-start`, `digest-start` or `orchestra:run`; `0` on
`orchestra:run` is no limit from the pack. Each headless stage starts with at most what is left of the cap, which
Claude Code checks between turns against its own estimate, so a stage can end slightly over and the run with it; a
stage run inside your session cannot be cut off, and there the cap is checked only between stages. A run of the routine started another way
(`/foundry:implement --routine compass:idea-to-spec`) has the same cap. If your own limit (`playbook.max_usd`) is lower
than $2, it wins on Orchestra 0.78.1 or later (0.78.0 uses the pack's $2); `--max-usd` wins over both. Research has no
cap.

## Turning it on

Install `compass` from this folder's marketplace (`compass-local`; Orchestra's, `orchestra-local`, is allowed across
marketplaces), then add `compass` to Orchestra's `personas.enabled` setting. It is off until you do: it is in no default.

## Files it owns

`persona.json` declares `owns`: `SPEC.md`, `ROADMAP.md`, `docs/specs/**` and `docs/product/**`. Nothing enforces it yet;
it is a declaration.

## Config

Optional `.claude/compass/compass.json`:

```json
{"docs": {"dir": "", "spec": "SPEC.md", "roadmap": "ROADMAP.md", "specs": "docs/specs",
          "research": "docs/product/research", "feedback": "docs/product/feedback",
          "strategy": "docs/product/strategy.md", "priorities": "docs/product/priorities.md",
          "goals": "docs/product/goals.md", "launch": "docs/product/launch",
          "results": "docs/product/results"}}
```

Every key is optional. `dir` is the folder that holds the spec and the roadmap. `research`, `feedback`, `strategy`,
`priorities`, `goals`, `launch` and `results` are read only from this file. With no file, Compass reads the `docs` block of the project's `.claude/charter/atlas.json` (`dir`,
`spec`, `roadmap`), then uses the defaults above.
`python3 scripts/compass.py paths` prints what it resolved.

## Tests

```bash
python3 -m unittest discover -s Plugins/compass/tests
```
