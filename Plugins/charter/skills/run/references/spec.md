# Write a spec from an idea (deprecated)

Deprecated since Charter 0.5.0: this is Compass's job now (`/compass:run`). **If `compass` is in `personas.enabled`, tell the user to run `/compass:run` and stop.** Otherwise (Compass is off or not installed) carry on below: Charter's own copy works as before and stays for two releases.

Orchestra writes the spec: its routine `charter:idea-to-spec` drafts `docs/specs/<name>.md`, and `atlas.py draft-check specs` checks it after each round. This skill only prepares the job and shows the result.

1. **Talk the idea through first.** Ask with the question tool what only the user can decide: who it is for, what is in and out, what must be true when it is done. Do not decide these for them; whatever stays unknown goes into the spec as an open question.
2. **Name the spec**: `docs/specs/<name>.md`, a short lower-case name with hyphens. Say so to the user.
3. **Save the idea as a job file** in the session's scratch folder, outside the repository: the idea in the user's words, then what was settled in the talk, then what is still open.
4. **Run it.** Orchestra off or not installed: say so and stop. Otherwise call the skill `orchestra:run` with `--pack charter:write --routine charter:idea-to-spec --job <the job file> --files <list>` and follow it. `--files` names the file to write, `docs/specs/<name>.md`, and whichever of `SPEC.md`, `ROADMAP.md`, `README.md` and `releases.md` (the queue's) exist.
5. **After the run**, show the user the spec that was written and ask whether it is right. Change what they ask for. Nothing is built from the spec, and no ticket is written, without the user's yes.

The spec has a Goal, a Scope (in and out), Acceptance criteria (each testable) and Open questions (each a decision only the user can make, or "None."). It writes no tickets: for those, see [Turn a spec into tickets](tickets.md).
