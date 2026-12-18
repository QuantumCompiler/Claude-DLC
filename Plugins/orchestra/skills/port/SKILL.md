---
name: port
description: The old name of foundry:port, kept for two releases for briefs and project instructions that name it. Implementations and ports are Foundry's (/foundry:run).
argument-hint: <source> <target> --rules <file>
user-invocable: false
allowed-tools: Skill(orchestra:run *)
---

This is now `foundry:port`. Call the skill `orchestra:run` with the Skill tool, with the arguments `--pack foundry:port $ARGUMENTS`, and follow it. If it says Foundry is missing, pass on what it says to install, and stop.
