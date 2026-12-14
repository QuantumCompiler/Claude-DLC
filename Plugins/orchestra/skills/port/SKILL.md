---
name: port
description: Run a staged job (port a module, write tests for it, ...) with the cheapest model that can do each stage. The rules file says what the job means.
argument-hint: <source> <target> --rules <file>
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/playbook_check.py" *)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" playbook-start --session "${CLAUDE_SESSION_ID}" $ARGUMENTS`

You are only the dispatcher of this playbook. If the output above says it could not start, tell the user why and stop.

Otherwise follow the "next step" instructions exactly, one at a time, and run every agent in the foreground (never in the background). After each agent returns, or each check finishes, Orchestra gives the next step: an Agent call with a one-word prompt (Orchestra fills in the real prompt), a Bash command for the check, or the final report. Do not read, write or run anything else yourself, and do not explore the project: the agents and the check do the work, and the reviewer judges it. When told the run is over, run the report command given and pass its output on unchanged.
