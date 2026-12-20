---
name: implement
description: Orchestra's staged playbook for one change (issue, feature, multi-file fix) with a rules file or routine. Called by foundry:run or a skill; the caller relays next steps.
argument-hint: --rules <file> | --routine <name> --job <file> --files a,b [--root <dir>] [--max-rounds <n>] [--check-timeout <seconds>] [--counsel <routine>]
user-invocable: false
allowed-tools: Skill(orchestra:run *)
---

Orchestra's engine runs this with Foundry's agents and prompts. Call the skill `orchestra:run` with the Skill tool, with the arguments `--pack foundry:implement $ARGUMENTS`, and follow it. Run nothing else yourself.
