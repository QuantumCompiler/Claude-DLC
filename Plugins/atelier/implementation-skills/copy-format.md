---
name: copy-format
applies: Writing the interface wording of a screen
---
# The format of a copy document

## Rules
- The document is `docs/design/copy/<name>.md`, the listed one. Never edit code, and change nothing outside `docs/design/copy/`.
- The title is `# Copy: <name>`, then a table with the header `| Where | Now | Proposed | Why |`.
- One row for each string a person reads on the screen: headings, labels, buttons, hints, empty and error messages.
- **Where:** `path:line` of the string. **Now:** the words as they are on that line (backticks and quotes around them are allowed; write `|` as `\|`).
- **Proposed** and **Why** are never empty. A string that is right repeats Now, and Why says it is right as it is.
- A screen with no string has the line `No strings: <why>` instead of the table.
- Plain words. An error says what happened and what to do; a button says what it does. Invent no feature, number or promise.

## Review
- Every user-facing string of the listed code has a row, with the right line.
- Each proposed string is plain, true to what the code does and consistent with the others.
- No code changed.
