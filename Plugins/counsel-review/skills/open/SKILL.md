---
name: open
description: Opens counsel-review's web app at the address its mod gives, or brings its open tab forward. Run by the mod; to open the app yourself, use /counsel-review.
disable-model-invocation: true
allowed-tools: Bash(open http://127.0.0.1:*), Bash(xdg-open http://127.0.0.1:*), mcp__Claude_Browser__preview_start, mcp__Claude_Browser__tabs_context, mcp__Claude_Browser__tabs_select, mcp__ccd_view__show_pane
---

Arguments: `$ARGUMENTS`

counsel-review's mod wants its web app in front of the user; that is your only job here.

- **If the arguments start with an address beginning `http://127.0.0.1:`**:
  - **With `already-open` after it** and the built-in browser pane in this session: the app is open in a tab and has already moved to the right page by itself, so don't load the address again. Find the tab whose origin is that address's `http://127.0.0.1:<port>` (`mcp__Claude_Browser__tabs_context`), front it (`mcp__Claude_Browser__tabs_select`), and bring the pane into view (`mcp__ccd_view__show_pane` with pane `preview`, if this session has it). If no tab has that origin, do as below.
  - **Otherwise**, open the address in the built-in browser pane (`mcp__Claude_Browser__preview_start` with that `url`), then bring the pane into view as above; without the pane, run `open "<address>"` (macOS) or `xdg-open "<address>"` (Linux), and nothing with `already-open`, since the app already shows there.
  - Then say in one line that counsel-review is open there, with the address in case it did not open, and stop.
- **Otherwise** (no address, or any other one), open nothing and say in one line: run `/counsel-review` to open counsel-review's home page.

Do not ask the user anything, and run nothing else.
