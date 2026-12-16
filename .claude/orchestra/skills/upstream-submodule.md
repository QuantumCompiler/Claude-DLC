---
name: upstream-submodule
applies: Every build inside an MCP server submodule (MCP/<name>), each a third-party project
---
# MCP submodules: someone else's project

## Rules
- This repository is a git submodule of Claude-DLC pointing at a third-party project (its `origin` is not the user's). The build runs at the submodule's root, and its paths are the submodule's own.
- Follow the project's own contributor rules (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md` where it has them) and match its conventions, formatting and test style. Its rules win over any habit from Claude-DLC.
- Keep the change as small as the job allows: no reformatting, renames, dependency bumps or lockfile churn the job does not ask for.
- Every behaviour change has a test in the project's own test suite, which fails without the change.
- Nothing is pushed to `origin`, and no pull request is opened upstream, without the user's yes through the conductor. A commit here reaches Claude-DLC only when Claude-DLC's pointer to this submodule moves: that is a separate commit in Claude-DLC, named in the reply.
- Secrets, local config and generated files the project ignores stay out of the change.

## Review
- The diff touches only what the job needs, in the project's own style.
