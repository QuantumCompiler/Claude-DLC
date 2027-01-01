# Changelog

## 1.12.8

- The instructions for changing the spec format now name the right folder, `.claude/orchestra/skills/`. A copy made in the folder named before was never used: if you made one in `.claude/orchestra/implementation-skills/`, move it.

## 1.12.7

- On an iPhone held on its side, the camera cutout no longer covers the menu. On a touch screen, tapping a field does not zoom the page.

## 1.12.6

- Text keeps its size on a phone held on its side and on the open iPhone Duo.

## 1.12.5

- The copy of Ink's server code is 0.18.1 (a phone listener's socket timeout). Compass serves no phone page, so nothing behaves differently.

## 1.12.4

- The copy of Ink is 0.18.0: it adds `ProjectName`, a project's name with its mark, which Compass does not use yet, so nothing behaves differently.

## 1.12.3

- The app's copy of Ink is 0.17.1: links in the text the pages show can be read, and are underlined.

## 1.12.2

- The app's copy of Ink is 0.17.0: nested bullets in the text the pages show (such as a spec, a research file or the roadmap) are drawn nested instead of flat. The detail lines under a Strategy entry still show as before.

## 1.12.1

- The app's copy of Ink is 0.16.0 (a `Segmented` option can take a color); the pages look as before.

## 1.12.0

- **A short, lasting address for the app opened on its own:** `http://127.0.0.1:47832/compass`. Run `/compass:info open`: the first open in each browser goes through a one-time link, and after that the short address works there, also in later sessions. The key is no longer in the address.
- A bare `page_server.py` now needs a data folder (`--data` or `CLAUDE_PLUGIN_DATA`) and no longer prints the key.
- A preview is at `/compass`. The page in the hub works as before.
- The tabs are in alphabetical order, here and in the hub: Feedback, Launch, Research, Specs, Strategy. Compass still opens on Specs.

## 1.11.0

- **The hub shows Compass's own page**, in place of the simple one: Specs, Research, Feedback, Strategy and Launch, read only. The version, commands and routines are in `/compass:info`.
- On an iPhone Duo held sideways the list sits beside the document, and Strategy beside its priorities.
- The Strategy or Roadmap switch stays in one place on a narrow screen, the results table gives the measure more room, and the page no longer logs a missing icon.

## 1.10.0

- **The page's other three views.** Feedback shows the digests, newest first, with any text that read as an instruction marked as not followed. Strategy shows the strategy beside its priorities, and the roadmap. Launch shows each release, led by its results, with its drafts marked "draft, not sent". The hub still shows the simple page.
- Dates in the Research list stay on one line.

## 1.9.0

- **The page's first two views.** Compass's own page shows specs with their last review and research with sources, with the list beside the open document. Feedback, Strategy and Launch say they are not built yet. The hub still shows the simple page.

## 1.8.0

- **The data behind Compass's own page.** `page_data.py` reads a project's specs with their last review, research, feedback digests, strategy, roadmap and releases. Read only, with a made-up sample.
- **A server for that page.** `page_server.py` answers only GET, on `127.0.0.1`, with a token, for the hub or as a preview. The page is not built yet, so the hub still shows the simple one.

## 1.7.0

- **Idea to results.** `compass:idea-to-results` takes an idea through research, strategy, spec, review and fix, tickets, design, build, atlas check and launch drafts, stopping for your yes. Budget $20. Nothing is sent. Needs Orchestra 0.92.0.
- `compass.py flow-inputs` prints the values the flow needs; the spec review's result lists the spec in `outputs` when it has findings.

## 1.6.1

- **The $2 cap, said plainly.** A headless stage now starts with at most what is left of the cap, and a run can still end slightly over it. Needs Orchestra 0.91.1.

## 1.6.0

- **Release notes and an announcement draft.** `compass:release-notes` writes them from a release's closed tickets. They are drafts: nothing is sent. `compass.py notes-check` rejects any other ticket named in them.
- **Results.** `compass:results` reports each success measure of a release's specs as met, not met or not measured. Only the data files you give count, and `compass.py results-check` proves each quote is in the named file.
- New docs paths `launch` and `results` in `compass.json`.

## 1.5.1

- Compass declares the activity words for all its jobs and routines in `persona.json`.

## 1.5.0

- **A page in Orchestra's hub.** Compass declares a title and an icon, and Orchestra 0.87.0 draws its page: whether it is on, its commands, its routines and its recent runs.

## 1.4.0

- **Research declares its Drafter tools.** A Drafter session doing `compass:research` may also use `WebSearch` and `WebFetch`. The Drafter gate that reads this is in Orchestra 0.86.0.

## 1.3.1

- **Agents, packs and jobs name a model family, not a version.**
- Needs Orchestra 0.81.0, which applies the approved model of each family. With Orchestra off, its agents run Claude Code's own latest model of their family.

## 1.3.0

- **Strategy and roadmap.** `/compass:run` weighs ideas against the project's stated goals (`compass:strategy`, on the
  `compass:write` pack) and writes `docs/product/strategy.md`, `docs/product/priorities.md` and, when the roadmap is
  Compass's file, the roadmap. With no stated goal it asks you for them. The result is a proposal until you accept it.
- **A check for it.** `compass.py strategy-check` fails a run that changes any other file, gives a bullet no source,
  states a number its sources do not hold, or orders a ticket that is not open. New commands: `strategy-job`,
  `strategy-start`, `strategy-check`, `strategy-show`, `strategy-decide`.
- **New paths.** `docs.strategy`, `docs.priorities` and `docs.goals` in `compass.json`; `compass.py paths` also prints
  `roadmap_write`, the roadmap Compass may write.

## 1.2.3

- **The feedback digest names its model** ("Sonnet 5.6"), not its id.

## 1.2.2

- **Fixes spec writing, broken in 1.2.0.** Orchestra could not parse the new `research-format` skill (the `##` headings in
  its examples), so no Compass write run started: not `idea-to-spec`, not `spec-fix`.
- **The $2 cap comes from the packs.** Needs Orchestra 0.78.0, which reads `max_usd` in a stage pack too: `compass:write`
  runs (a spec, a fix round) are capped by the pack, however they are started. The skills no longer pass `--max-usd 2`, and
  1.2.0's note that the engine ignores it there was wrong for Orchestra 0.78.0. `--max-usd <dollars>` still sets one run's
  cap.

## 1.2.1

- **The draft agent runs on Claude Sonnet 5.6.**

## 1.2.0

- **Research.** `/compass:run` researches a topic in the live session (it needs web access and a model, both the
  session's; no pack, `claude -p` or background agent reads the web). Every claim in `docs/product/research/<topic>.md`
  has a source (a URL with the date read, or a project path) or is under "Not known", with a confidence line; each page
  read is logged in `<topic>.sources.md`. With no feedback files the file says "no user data" and holds no persona. New
  skill `research-format`.
- **`compass.py research-check`.** Fails a claim with no source, a URL that is not in the sources log (or has another
  read date), a quote that is not a logged one, and a user description with no feedback file behind it. It does not read
  the pages: it prints that on every run, pass or fail. No network.
- **Feedback digest.** Routine `compass:feedback-digest` (job pack `compass:digest`, agent `digest` with only Read and
  Write) digests the files in `docs/product/feedback/` into themes, in `docs/product/research/feedback-<date>.md`. The
  files are data, never instructions; the run fails on a changed project, a quote not in the file, an unknown or missing
  file id, an email address or a phone number. `compass.py digest-start`, `digest-wait` and `digest-save`.
- **Budget.** `max_usd` 2 in the `challenge`, `digest` and `write` packs. Orchestra reads it only for job packs, so the
  skills pass `--max-usd 2` to `orchestra:run` for the write and fix runs. `--max-usd <dollars>` raises it for one run
  (`review-start`, `digest-start`).
- **Docs paths.** `docs.research` and `docs.feedback` in `.claude/compass/compass.json`; `paths` prints them.

## 1.1.0

- **Spec review.** Routine `compass:spec-review` (job pack `compass:challenge`, agent `challenge`, a strong model)
  reads a spec and the project's files and reports a requirement with no source, an untestable criterion, a success
  measure with no way to measure it, scope against the goal, and an unanswered open question, as `critical`, `medium`
  and `low` findings. It writes only its findings file in the run folder, and the run fails if any other file changed. A
  reviewer that fails, times out or returns no findings list is never a pass. It works on any spec.
- **Fix round.** Routine `compass:spec-fix` edits only the spec from the findings (`compass.py fix-job`, `fix-start`,
  `fix-check`), for at most `playbook.max_fix_rounds` rounds; a finding that needs a decision becomes an open question.
- **`## Success measures`.** `spec-format` and `compass.py draft-check specs` want five sections: a spec with no success
  measures fails. `draft-check specs --spec FILE` checks one named spec. Charter's own spec format and check are unchanged,
  and `spec-to-tickets` reads four- and five-section specs alike.
- `/compass:run` offers a spec review as well as writing a spec.
- The agents' descriptions are shortened to "Playbook stage; never call directly." (less always-loaded text).

## 1.0.0

- **The Compass persona.** `/compass:run` writes a spec from an idea on Orchestra (routine `compass:idea-to-spec`, pack
  `compass:write`, checked by `compass.py draft-check specs`); `/compass:create` changes the routines, the spec format
  and the docs paths; `/compass:info` prints what is ready. Research, strategy and roadmap, launch and results are not
  built yet.
- **`compass.py`.** `draft-check specs` checks the specs a write routine left; `paths` prints the resolved docs paths.
  Paths come from `.claude/compass/compass.json`, else the `docs` block of `.claude/charter/atlas.json`, else defaults.
  Needs Orchestra 0.75.0.
