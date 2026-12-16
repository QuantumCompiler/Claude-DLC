# The servers list

The desktop app reads a project's servers from `.claude/launch.json`. Orchestra writes one entry, **Hub**, which shows every plugin and only reads from them, plus one for Orchestra and one for each installed plugin whose app declares a preview.

```bash
python3 "<root>/scripts/orchestra.py" --data "<data>" --project "<the project folder>" servers
```

It prints JSON: `path`, `changed`, `entries` (Orchestra's), `kept` (the person's own) and `notes`. Tell the person the entries and the notes in a few lines.

- Entries Orchestra did not write are kept, even one with the same name. Add `--adopt` only when the person asks to replace their own entries of those names.
- Orchestra's entries carry `"managedBy": "orchestra"`. At each session start a list that has such entries is brought up to date; no other list is touched.
- A tracked `launch.json`, a linked one and one that is not valid JSON are left as they are; say why, from the error.
- Git is told to ignore the file through `.git/info/exclude` when nothing ignores it yet.
