---
name: build
description: The old name of foundry:implement, kept for two releases for briefs and project instructions that name it.
argument-hint: --rules <file> | --routine <name> --job <file> --files a,b [--root <dir>] [--max-rounds <n>] [--check-timeout <seconds>] [--counsel <routine>]
user-invocable: false
allowed-tools: Skill(orchestra:run *)
---

This is now `foundry:implement`. Call the skill `orchestra:run` with the Skill tool, with the arguments `--pack foundry:implement $ARGUMENTS`, and follow it. Run nothing else yourself.
