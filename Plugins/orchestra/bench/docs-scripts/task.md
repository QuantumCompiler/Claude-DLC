# docs-scripts (documentation)

Written 2026-12-27, before any run.

**Task.** Document the command line scripts of `gguf-py` in `gguf-py/README.md`. The work text given to a Drafter is
`bench/drafter/tasks/docs-scripts.md`.

**Acceptance check** (`check.sh`, hidden from both arms, all must hold):

1. Only `gguf-py/README.md` changed.
2. Every line the README had before is still there, in the same order.
3. A `## Command line tools` section holds one `###` heading per script in `gguf-py/gguf/scripts`, naming its file.
4. Under each heading: at least 15 words of text outside code blocks and lists; a code block that names the script and
   each positional argument; every option the script's `argparse` defines.
5. Under each heading, no `--option` that the script does not define (`--help` excepted).

The options and positionals are read from the pinned sources when the check runs, so none are typed here.
