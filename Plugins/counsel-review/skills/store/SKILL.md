---
name: store
description: Open counsel-review's Store to browse, install, update or remove review skills and routines others shared.
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" store *)
---

Arguments: `$ARGUMENTS`

counsel-review's web app normally answers this command (its Store view). You are reading this because the app could not start (the mod is not loaded, or its server failed), so work with the store here instead. Below, `counsel` means `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py"`; every command prints JSON, and on `{"error": ...}` tell the user the error in one sentence and stop.

1. Run `counsel store list`. Show one short table per kind: name, what it is for (`summary`), author, version and `state` (available, installed, update, edited, shadowed). If `offline` is true, say the store couldn't be reached (`error`) and that the list is the one saved at `fetched_at`. Then say in one line that the app didn't open, and that `/reload-plugins` or a restart of Claude Code usually brings it back.
2. If the user asked to install something (in `$ARGUMENTS` or later), run `counsel store install <kind>/<name>` without `--yes`. Show every file in its `plan` in full, in a code block each, and say which ones are skills a routine needs. Ask whether to install them. **Only if they say yes**, run `counsel store install <kind>/<name> --yes` and report the files written.
3. To update, run `counsel store update` and show each change's version and `diff`; run it again with `--yes` only after the user says yes. Never pass `--force` unless the user asked to replace their own edits.
4. To remove, run `counsel store remove <kind>/<name>` and relay what it says; pass `--force` or `--with-skills` only when the user asked for that.

Never install, update or remove anything the user didn't ask for, and never pass `--yes` before they have seen every file.
