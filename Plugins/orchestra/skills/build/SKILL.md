---
name: build
description: The old name of foundry:build, kept for two releases for briefs and project instructions that name it. Builds and ports are Foundry's (/foundry:run).
argument-hint: --rules <file> | --routine <name> --job <file> --files a,b [--root <dir>] [--max-rounds <n>] [--check-timeout <seconds>] [--counsel <routine>]
user-invocable: false
allowed-tools: Skill(orchestra:run *)
---

This is now `foundry:build`. Call the skill `orchestra:run` with the Skill tool, with the arguments `--pack foundry:build $ARGUMENTS`, and follow it. If it says Foundry is missing, pass on what it says to install, and stop.
