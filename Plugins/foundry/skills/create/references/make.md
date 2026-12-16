# Make a review skill, a routine or a policy

1. **What can be made.** Run `python3 "<root>/scripts/counsel.py" create kinds`. Each kind says what it writes and, in `guide`, how its draft is shaped. Unless the arguments already say, ask which one, with the AskUserQuestion tool where it is available. A kind with `available: false` can't be made yet.
2. **What there is.** Run `... counsel.py create existing --kind <id>`, then ask one question at a time, in plain words, until the draft is complete.
3. **Check.** `... counsel.py create check --kind <id> --draft '<json>'`; fix every problem it lists, asking the user where only they can answer.
4. **Confirm, then save.** Show the returned `lines` and ask. Only on their yes, `... counsel.py create save --kind <id> --draft '<json>'` and report its `text`.

An automation policy is saved only on the app's Automation page: say what you would fill in there, and do not write the file. Never replace an existing skill, routine or policy; a name already taken means choosing another one.
