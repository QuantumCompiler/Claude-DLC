# Open the app

**If the arguments are `open --open <url>`:** Orchestra's mod has started the app on a local web server, and your only job is to open it. Open `<url>` in the built-in browser pane (`mcp__Claude_Browser__preview_start` with that `url`) and bring the pane into view (`mcp__ccd_view__show_pane` with pane `preview`, if this session has it); without a pane, run `open "<url>"` (macOS) or `xdg-open "<url>"` (Linux). `<url>` works once, for a few minutes. Say in one line that Orchestra is open there and that `/orchestra` at the same host and port works in that browser from now on; give `<url>` only if it did not open. Stop. Run nothing else.

**Otherwise** (`open` alone) the mod did not answer. Say in two lines: the app could not start; `/reload-plugins` or a restart usually brings it back (`claude --debug` says why), and `/orchestra:info status` and `/orchestra:info cost` work without it. Open and run nothing.
