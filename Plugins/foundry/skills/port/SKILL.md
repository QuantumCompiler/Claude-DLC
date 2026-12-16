---
name: port
description: Run a staged job (port a module, write tests for it, ...) with the cheapest model that can do each stage. The rules file says what the job means.
argument-hint: <source> <target> --rules <file>
user-invocable: false
allowed-tools: Skill(orchestra:run *)
---

Orchestra's engine runs this with Foundry's agents and prompts. Call the skill `orchestra:run` with the Skill tool, with the arguments `--pack foundry:port $ARGUMENTS`, and follow it. Run nothing else yourself.
