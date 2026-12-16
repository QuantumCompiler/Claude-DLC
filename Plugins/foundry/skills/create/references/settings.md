# Settings

Counsel Review's web app normally answers this command (its Settings view). You are reading this because the app could not start (the mod is not loaded, or its server failed), so show the settings as text instead. Run `python3 "<root>/scripts/counsel.py" settings --all`, and from its JSON show two short tables: the settings (setting, value, and "set" or "default"), and the review skills (name, on or off). Then say, in two or three lines:

- The settings did not open in the app, so the settings are shown as text. `/reload-plugins` or a restart of Claude Code usually brings it back; `claude --debug` says why it did not start.
- To change a setting without the app, edit the `file` named in the JSON (TOML, `key = "value"`; lists as `["a", "b"]`).
- If the user named a change in their message (`$ARGUMENTS`), offer to make it with `python3 "<root>/scripts/counsel.py" settings --set <key>=<value>` (lists comma-separated), and do it only on their yes.
