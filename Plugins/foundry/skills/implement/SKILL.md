---
name: implement
description: Run Orchestra's staged playbook for one change in place in this git repository (a GitHub issue, a feature, a fix across several files and docs) - Haiku 5.5 takes the inventory, Sonnet 5.5 drafts and fixes, the rules file's check runs, this session's model reviews, and a script writes the final report. Use only when a skill or the user asks for an Orchestra implementation with a rules file or an implementation routine; the caller only relays next steps.
argument-hint: --rules <file> | --routine <name> --job <file> --files a,b [--root <dir>] [--max-rounds <n>] [--check-timeout <seconds>] [--counsel <routine>]
user-invocable: false
allowed-tools: Skill(orchestra:run *)
---

Orchestra's engine runs this with Foundry's agents and prompts. Call the skill `orchestra:run` with the Skill tool, with the arguments `--pack foundry:implement $ARGUMENTS`, and follow it. Run nothing else yourself.
