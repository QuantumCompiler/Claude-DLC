---
name: open
description: Opens counsel-review's web app at the address its mod gives. Run by the mod; to open the app yourself, use /counsel-review.
disable-model-invocation: true
allowed-tools: Bash(open http://127.0.0.1:*), Bash(xdg-open http://127.0.0.1:*), mcp__Claude_Browser__preview_start
---

Arguments: `$ARGUMENTS`

counsel-review's mod has started its web app and needs it opened; that is your only job here.

- **If the arguments are an address starting with `http://127.0.0.1:`**, open it in the built-in browser pane (`mcp__Claude_Browser__preview_start` with that `url`) if this session has one; otherwise run `open "<address>"` (macOS) or `xdg-open "<address>"` (Linux). Then say in one line that counsel-review is open there, with the address in case it did not open, and stop.
- **Otherwise** (no address, or any other one), open nothing and say in one line: run `/counsel-review` to open counsel-review's home page.

Do not ask the user anything, and run nothing else.
