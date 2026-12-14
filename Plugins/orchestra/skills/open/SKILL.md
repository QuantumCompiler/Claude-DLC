---
name: open
description: Open the Orchestra app - playbook runs, costs, measurements, activity and settings.
disable-model-invocation: true
allowed-tools: Bash(open http://127.0.0.1:*), Bash(xdg-open http://127.0.0.1:*), mcp__Claude_Browser__preview_start, mcp__ccd_view__show_pane
---

Arguments: `$ARGUMENTS`

**If the arguments are `--open <url>`:** Orchestra's mod has started the app on a local web server, and your only job is to open it. Open `<url>` in the built-in browser pane (`mcp__Claude_Browser__preview_start` with that `url`) and bring the pane into view (`mcp__ccd_view__show_pane` with pane `preview`, if this session has it); without a pane, run `open "<url>"` (macOS) or `xdg-open "<url>"` (Linux). Say in one line that Orchestra is open there, with the address in case it did not open, and stop. Run nothing else.

**Otherwise** the mod did not answer. Say in two lines: the app could not start; `/reload-plugins` or a restart usually brings it back (`claude --debug` says why), and `/orchestra:status` and `/orchestra:cost` work without it. Open and run nothing.
