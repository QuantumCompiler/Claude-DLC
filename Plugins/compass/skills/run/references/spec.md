# Write a spec from an idea

Orchestra writes the spec: its routine `compass:idea-to-spec` drafts `<specs folder>/<name>.md`, and `compass.py draft-check specs` checks it after each round. This skill only prepares the job and shows the result.

1. **Talk the idea through first.** Ask with the question tool what only the user can decide: who it is for, what is in and out, what must be true when it is done. Do not decide these for them; whatever stays unknown goes into the spec as an open question.
2. **Find the paths**: `compass.py paths` prints JSON with `specs` (the specs folder, `docs/specs` by default), `spec` and `roadmap`. Name the spec `<specs>/<name>.md`, a short lower-case name with hyphens. Say so to the user.
3. **Save the idea as a job file** in the session's scratch folder, outside the repository: the idea in the user's words, then what was settled in the talk, then what is still open.
4. **Run it.** Orchestra off or not installed: say so and stop. Otherwise call the skill `orchestra:run` with `--pack compass:write --routine compass:idea-to-spec --job <the job file> --files <list> --max-usd 2` and follow it. Compass's cap is $2 a run, and `compass:write` is a stage pack whose `max_usd` the engine ignores, so the skill passes `--max-usd 2` itself, or the amount the user asks for. `--files` names the file to write, `<specs>/<name>.md`, and whichever of the `spec` and `roadmap` files from `compass.py paths`, `README.md` and `releases.md` (the queue's) exist.
5. **After the run**, show the user the spec that was written and ask whether it is right. Change what they ask for. Nothing is built from the spec, and no ticket is written, without the user's yes.

The spec has a Goal, a Scope (in and out), Acceptance criteria (each testable), Success measures (what is measured, the target and where the data comes from; never a made-up number) and Open questions (each a decision only the user can make, or "None."). It writes no tickets.
