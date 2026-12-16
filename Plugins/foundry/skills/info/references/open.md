# Open the app

Counsel Review's mod wants its web app in front of the user; that is your only job here.

- **If the words after `open` start with an address beginning `http://127.0.0.1:`**:
  - **With `already-open` after it** and the built-in browser pane in this session: the app is already in a tab there and has moved to the right page by itself. Make one call, `mcp__ccd_view__show_pane` with pane `preview`, and nothing else. Only if that fails, or this session has no such tool, do as below.
  - **Otherwise**, open the address in the built-in browser pane (`mcp__Claude_Browser__preview_start` with that `url`), then bring the pane into view (`mcp__ccd_view__show_pane` with pane `preview`, if this session has it); without the pane, run `open "<address>"` (macOS) or `xdg-open "<address>"` (Linux), and nothing with `already-open`, since the app already shows there.
  - Then say in one line that Counsel Review is open there, with the address in case it did not open, and stop.
- **With no address**, run `python3 "<root>/scripts/cli.py" open` with Bash and relay what it prints.

Do not ask the user anything, and run nothing else.
