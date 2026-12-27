# Writing a plugin

## Hook into the engine; don't add tools the model must remember

A plugin hooks into the engine's control flow: stages, gates, and the hooks the engine applies on its own. It does
not add optional tools or skills that the model has to remember to call.

Features the model must choose to use don't get used. Digest and Gatekeeper never acted in 12 real runs. All of the
saving came from what the engine triggered itself (the playbook).

So: if a behaviour matters, make the engine do it (a stage, a gate, a hook). If it only works when the model decides to
call it, assume it won't run.

## Always-loaded text is a budget

Every skill, agent and command description, and anything injected at SessionStart, loads into every session and
competes for the model's attention. It grows with every plugin.

- Keep descriptions to the trigger: when to use it, in a sentence or two.
- Put long instructions in reference files (`references/…`) that load on demand, not in the description or in
  SessionStart text.
- Prefer fewer skills with clear triggers over many overlapping ones.

`python3 .claude/orchestra/checks/check_context_budget.py` counts each plugin's always-loaded text (bytes ÷ 3.5) and
fails above 600 tokens per plugin. Change the default with `--budget`, `CONTEXT_BUDGET_TOKENS` or
`default_tokens` in `.claude/orchestra/context-budget.json`; an agreed exception for one plugin goes under
`"plugins"` in that file. The [local checks](local-checks.md) run it (`context budget`) when a pull request changes
`Plugins/`, `Skills/`, the script or that settings file.
Orchestra's SessionStart text is counted at its cap (`flavor.max_chars`), an estimate of the worst case.

## MCP servers

Layout, the settings loader, README sections and changelog style for an MCP server are in `docs/mcp-conventions.md`;
start from `Ink/templates/mcp-server/`.
