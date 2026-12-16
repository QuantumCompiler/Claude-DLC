# Cost, status and why

Run the command that matches with Bash, then repeat its output exactly as printed, in a code block, with no commentary.

- **cost**: this session's cost so far in dollars, by model, agent and token kind: `python3 "<root>/scripts/orchestra.py" --data "<data>" cost --session "<session>"`
- **status**: Orchestra's version, whether it is on or off, and where its data folder is: `python3 "<root>/scripts/orchestra.py" --data "<data>" status`
- **why**: Gatekeeper's and Digest's most recent decisions in this session: `python3 "<root>/scripts/orchestra.py" --data "<data>" why --session "<session>"`
