# Review a change

The gate and this command run the same check. It reads the lines a change adds to UI files (`.css`, `.scss`, `.tsx`, `.jsx`, `.html`, `.vue`, `.svelte`) and judges them against Ink and the ticket's `## Design` section. It takes no screenshots and costs nothing.

1. **Find what to check**: the base (a branch, a commit, or `HEAD` for uncommitted work) and the ticket file, if there is one.
2. **Run** `atelier.py ui-review --repo . --base <base> --ticket <ticket file>`. It prints `{"findings", "counts", "ui_files"}`.
3. **Say the result plainly**, by level: critical (a remote font, style or script) and medium (a raw colour or font, an incomplete design) stop a build; low (a raw size or space, `!important`, no design to check against) only warns. Give each finding's file and line and its fix.
4. **Offer to record it** in `docs/design/reviews/<date>-<name>.md`, and write it only on a yes.

To make a build run the gate, name it in the routine's `review_gate`, after Foundry's: `review_gate = "foundry sovereign\natelier ui-review"`. See [/atelier:create](../../create/SKILL.md).
