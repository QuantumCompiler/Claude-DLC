---
name: open
description: Opens counsel-review's web app at the address its mod gives, or brings its open tab forward. Run by the mod; to open the app yourself, use /counsel-review.
disable-model-invocation: true
model: haiku
allowed-tools: Bash(open http://127.0.0.1:*), Bash(xdg-open http://127.0.0.1:*), mcp__Claude_Browser__preview_start, mcp__ccd_view__show_pane
---

Arguments: `$ARGUMENTS`

counsel-review's mod wants its web app in front of the user; that is your only job here.

- **If the arguments start with an address beginning `http://127.0.0.1:`**:
  - **With `already-open` after it** and the built-in browser pane in this session: the app is already in a tab there and has moved to the right page by itself. Make one call, `mcp__ccd_view__show_pane` with pane `preview`, and nothing else. Only if that fails, or this session has no such tool, do as below.
  - **Otherwise**, open the address in the built-in browser pane (`mcp__Claude_Browser__preview_start` with that `url`), then bring the pane into view (`mcp__ccd_view__show_pane` with pane `preview`, if this session has it); without the pane, run `open "<address>"` (macOS) or `xdg-open "<address>"` (Linux), and nothing with `already-open`, since the app already shows there.
  - Then say in one line that counsel-review is open there, with the address in case it did not open, and stop.
- **Otherwise** (no address, or any other one), open nothing and say in one line: run `/counsel-review` to open counsel-review's home page.

Do not ask the user anything, and run nothing else.
