---
name: port
description: Staged job (port a module, write tests for it) with the cheapest model per stage; the rules file defines the job.
argument-hint: <source> <target> --rules <file>
user-invocable: false
allowed-tools: Skill(orchestra:run *)
---

Orchestra's engine runs this with Foundry's agents and prompts. Call the skill `orchestra:run` with the Skill tool, with the arguments `--pack foundry:port $ARGUMENTS`, and follow it. Run nothing else yourself.
