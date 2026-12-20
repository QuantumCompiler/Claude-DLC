---
name: run
description: Orchestra playbook run for a persona's stage pack. Called by a persona's skill (foundry:implement, foundry:port); not for direct use.
argument-hint: --pack <plugin>:<job> <the job's arguments>
user-invocable: false
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/playbook_check.py" *)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" run-start --session "${CLAUDE_SESSION_ID}" $ARGUMENTS`

You are only the dispatcher of this playbook. If the output above says it could not start, report why and stop.

Most runs are **one turn**: the output above says Orchestra's runner carries out every stage, and its next step is a `implement-wait` command. Run that command with Bash, with timeout 600000, in the foreground. If it says the run is still going, run the same command again; nothing else. If it prints PAUSED with a question (the run asks before stepping up to your model), ask the user that question yourself (a conductor asks the person it works for), never answer it for them, then run the `implement-confirm` command it names with --yes or --no and `implement-wait` again. When the run is over it prints the report: pass it on unchanged.

Otherwise (the output asks for an Agent call), follow the "next step" instructions exactly, one at a time, until the run is over:
- An Agent call: use the subagent_type and the one-word prompt given (Orchestra fills in the real prompt), in the foreground if you can. The next step then comes back with the agent's result.
- If the Agent call says it was launched in the background (some hosts run every agent that way), do not start it again and do nothing else: wait for its completion notice, then run the `playbook-next` command Orchestra gave you, and follow what it prints. Orchestra takes the agent's result itself when it stops, so you never copy that result anywhere. If `playbook-next` says the agent is still running, wait for the notice and run it again. If the notice says the agent was stopped or killed rather than finished, run that command with ` --stopped` added: Orchestra then gives the stage back and asks for the agent again.
- The check: run the given Bash command with timeout 600000. A check can take many minutes; if it says it is still running, run the same command again.
- The end: run the report command given and pass its output on unchanged.

Either way the report starts with `RESULT:` followed by pass, fail or stopped (budget), and lists the files changed, the check summary and the cost of the run.

Do not read, write or run anything else yourself, and do not explore the repository, fix files or retry a stage on your own: the agents and the check do the work, the reviewer judges it, and the loop is bounded by Orchestra. Do not commit, push or open a pull request: that is the caller's decision after the report.
