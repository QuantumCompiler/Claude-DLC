---
name: digest
description: When to ask Orchestra's cheap reader about a large file instead of reading it whole.
user-invocable: false
---

Use Digest when all three hold:

1. The file is large (Orchestra refuses files under its size threshold and says so).
2. You are not editing that file in this session. To edit it, read the lines you will change.
3. You have one specific question whose answer sits in a few places, such as "Which function parses --ctx-size and what type does it store?" Not "what does this file do".

Call it with the Agent tool, `subagent_type: "orchestra:orchestra-digest"`, and a prompt of exactly two lines:

```
FILE: <path>
QUESTION: <one specific question>
```

The answer gives ANSWER, LINES, CONFIDENCE and READ_DIRECTLY. Then:

- Open only the LINES it names, with Read and an offset and limit, if you need the code itself.
- CONFIDENCE: unsure → ask `orchestra:orchestra-digest-deep` the same two lines, once. If it is still unsure, read the file.
- READ_DIRECTLY: yes → read the file yourself.
- A refusal ("too general", "under the threshold", "marked read directly", "Orchestra is off") means read the file directly, or ask a narrower question.
- An answer "from its cache" made no model call: use it as is.

Several questions about the same file are cheaper as several Digest calls than one full read only while the file is large. Once you need most of the file, read it.
