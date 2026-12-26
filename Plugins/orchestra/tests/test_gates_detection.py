import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import gates  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

from orchestra_core import approvals, provenance  # noqa: E402

provenance.refusal = lambda how: None  # a test is not the user's session; test_provenance covers the check



class _Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        (root / "data").mkdir()
        (root / "project").mkdir()
        self.data = root / "data"
        self.ctx = SimpleNamespace(settings=cfg.load_defaults(), data_dir=self.data, project=root / "project",
                                   session="s1", nested=False)

    def bash(self, command):
        return {"tool": "Bash", "input": {"command": command}}

    def action(self, command, gate="destructive"):
        return gates.evaluate(gate, self.bash(command), self.ctx).action

    def state(self):
        return json.loads((self.data / "gates" / "state.json").read_text())


class TwoStepsTest(_Base):
    both = "git reset --hard && rm -rf build"

    def test_two_steps_get_a_combined_id_that_lists_each(self):
        d = gates.evaluate("destructive", self.bash(self.both), self.ctx)
        reset = gates.evaluate("destructive", self.bash("git reset --hard"), self.ctx)
        rm = gates.evaluate("destructive", self.bash("rm -rf build"), self.ctx)
        self.assertEqual(d.action, "ask")
        self.assertEqual(d.covers, [d.id, reset.id, rm.id])
        self.assertEqual(len({d.id, reset.id, rm.id}), 3)
        self.assertIn("git reset --hard", d.reason)
        self.assertIn("rm -rf build", d.reason)
        self.assertEqual(reset.covers, [])  # one step: unchanged
        swapped = gates.evaluate("destructive", self.bash("rm -rf build; git reset --hard"), self.ctx)
        self.assertEqual(swapped.id, d.id)  # the sorted set of steps
        self.assertEqual(gates.evaluate("destructive", self.bash("git reset --hard && git reset --hard"),
                                        self.ctx).id, reset.id)  # one step twice is one step

    def test_check_logs_the_covers(self):
        d = gates.check(self.bash(self.both), self.ctx)
        entry = gates.asker(self.data, d.id)
        self.assertEqual(entry["covers"], d.covers)

    def test_a_once_yes_covers_the_combination_or_one_step_and_is_used_once(self):
        first = gates.check(self.bash(self.both), self.ctx)
        self.assertEqual(gates.approval_from_prompt(f"approve {first.id}", self.ctx), first.id)
        self.assertEqual(gates.check(self.bash("git reset --hard"), self.ctx).action, "allow")
        self.assertEqual(gates.check(self.bash("rm -rf build"), self.ctx).action, "ask")  # the one use is gone
        self.assertEqual(gates.check(self.bash(self.both), self.ctx).action, "ask")
        self.assertEqual(approvals.open_grants(approvals.read(self.ctx.data_dir)), [])

    def test_a_once_yes_to_the_combination_runs_it_once(self):
        first = gates.check(self.bash(self.both), self.ctx)
        gates.approval_from_prompt(f"approve {first.id} once", self.ctx)
        self.assertEqual(gates.check(self.bash(self.both), self.ctx).action, "allow")
        self.assertEqual(gates.check(self.bash(self.both), self.ctx).action, "ask")
        self.assertEqual(gates.check(self.bash("rm -rf build"), self.ctx).action, "ask")

    def test_a_typed_run_yes_covers_every_step_and_the_combination(self):
        first = gates.check(self.bash(self.both), self.ctx)
        gates.approval_from_prompt(f"approve {first.id} run", self.ctx)
        for command in (self.both, "git reset --hard", "rm -rf build", self.both):
            self.assertEqual(gates.check(self.bash(command), self.ctx).action, "allow", command)
        self.assertTrue(all(a["group"].startswith(first.id) for a in approvals.open_grants(approvals.read(self.ctx.data_dir))))

    def test_an_answer_to_the_question_covers_the_steps_too(self):
        first = gates.check(self.bash(self.both), self.ctx)
        q = f"Allow it? gate call {first.id}"
        tool_input = {"questions": [{"question": q, "options": [{"label": "Approve once"},
                                                               {"label": "Approve for this run"},
                                                               {"label": "Do not run it"}]}]}
        self.assertEqual(gates.approval_from_question(tool_input, {"answers": {q: "Approve for this run"}}, self.ctx),
                         first.id)
        self.assertEqual(gates.check(self.bash("rm -rf build"), self.ctx).action, "allow")
        self.assertEqual(gates.check(self.bash(self.both), self.ctx).action, "allow")

    def test_a_different_combination_asks_again(self):
        first = gates.check(self.bash(self.both), self.ctx)
        gates.approval_from_prompt(f"approve {first.id} run", self.ctx)
        other = gates.check(self.bash("git reset --hard && rm -rf dist"), self.ctx)
        self.assertEqual(other.action, "ask")
        self.assertNotEqual(other.id, first.id)
        three = gates.check(self.bash(self.both + " && git clean -fd"), self.ctx)
        self.assertEqual(three.action, "ask")
        self.assertEqual(len(three.covers), 4)

    def test_a_single_approved_step_does_not_cover_a_combination(self):
        step = gates.check(self.bash("git reset --hard"), self.ctx)
        gates.approve(self.data, step.id, "run", session="s1")
        self.assertEqual(gates.check(self.bash("git reset --hard"), self.ctx).action, "allow")
        self.assertEqual(gates.check(self.bash(self.both), self.ctx).action, "ask")


class ScriptViewTest(_Base):
    def test_scripts_that_run_something_destructive_ask(self):
        for command in (
                "python3 - <<'EOF'\nimport subprocess\nsubprocess.run(['git', 'reset', '--hard'])\nEOF",
                'python3 - <<EOF\nimport subprocess\nsubprocess.run(["rm", "-rf", x])\nEOF',
                "python <<EOF\nimport shutil\nshutil.rmtree(path)\nEOF",
                "python3 -c \"import os; os.system('rm -rf build')\"",
                "python3 -c 'import os; os.system(\"git reset --hard\")'",
                "python3 -c 'import shutil; shutil.rmtree(d)'",
                "python3 -c 'import os; os.remove(p)'",
                "python3 -c 'import os; os.unlink(p)'",
                "python3 -c 'from pathlib import Path; Path(a, b).unlink()'",
                "node -e \"require('child_process').execSync('git reset --hard')\"",
                "node -e \"const fs = require('fs'); fs.rmSync(dir, { recursive: true })\"",
                "node <<EOF\nconst fs = require('fs')\nfs.rmdirSync(dir)\nEOF",
                "node --eval \"fs.rm(dir, { force: true }, cb)\"",
                "ruby -e 'system(\"rm -rf build\")'",
                "perl -e 'system(\"git push --force origin x\")'",
                "deno <<EOF\nDeno.run({cmd: ['git', 'clean', '-fd']})\nEOF",
                "bun -e \"Bun.spawnSync(['git', 'reset', '--hard'])\"",
                "cd x && python3.11 - <<EOF\nshutil.rmtree(p)\nEOF"):
            self.assertEqual(self.action(command), "ask", command)

    def test_a_quoted_list_reads_as_command_text(self):
        view = gates._script_view("python3 - <<EOF\nrun(['git', 'reset', '--hard'])\nrun([\"rm\", \"-rf\", x])\n"
                                  "run('a, b')\nEOF")
        self.assertIn("run(git reset --hard)", view)
        self.assertIn("run(rm -rf x)", view)
        self.assertIn("run('a, b')", view)
        self.assertEqual(gates._script_view("ls -la"), "")

    def test_text_only_scripts_and_commit_messages_stay_allowed(self):
        for command in ("python3 -c \"print('hello')\"",
                        "python3 - <<EOF\nprint('hello')\nEOF",
                        "node -e \"console.log('hi')\"",
                        'git commit -m "stop calling shutil.rmtree( here"',
                        "git commit -m \"python3 -c 'shutil.rmtree(x)'\"",
                        "echo 'shutil.rmtree(x)' > notes.txt",
                        "cat > a.py <<EOF\nshutil.rmtree(x)\nEOF",
                        "grep -n 'os.remove(' src/a.py"):
            self.assertEqual(self.action(command), "allow", command)

    def test_the_script_patterns_are_not_run_on_shell_commands(self):
        self.assertEqual(self.action("shutil.rmtree(x)"), "allow")
        self.assertEqual(self.action("echo hi && fs.rmSync(x)"), "allow")

    def test_a_script_hit_is_named_by_its_line(self):
        a = gates.evaluate("destructive", self.bash("python3 -c 'import shutil; shutil.rmtree(d)'"), self.ctx)
        b = gates.evaluate("destructive", self.bash(
            "cd /tmp && python3 - <<EOF\nimport shutil;   shutil.rmtree(d)\nEOF"), self.ctx)
        c = gates.evaluate("destructive", self.bash("python3 -c 'import shutil; shutil.rmtree(e)'"), self.ctx)
        self.assertEqual(a.action, "ask")
        self.assertEqual(a.covers, [])  # one step
        self.assertEqual(a.id, b.id)
        self.assertNotEqual(a.id, c.id)

    def test_a_heredoc_script_does_not_reach_outward_or_config(self):
        self.assertEqual(self.action("python3 - <<EOF\nrun(['gh', 'pr', 'create'])\nEOF", "outward"), "allow")
        self.assertEqual(self.action("python3 - <<EOF\nopen('CLAUDE.md', 'w')\nEOF", "config"), "allow")


class TextFlagsTest(_Base):
    def test_each_text_flag_carries_text(self):
        for flag in ("--note", "--notes", "--summary", "--text", "--msg", "--annotation", "--desc"):
            for command in (f'tool {flag} "git reset --hard"', f"tool {flag} 'rm -rf build'",
                            f'tool {flag}="git reset --hard"'):
                self.assertEqual(self.action(command), "allow", command)
            self.assertEqual(self.action(f'tool {flag} "x" && git reset --hard'), "ask", flag)

    def test_data_flags_stay_commands(self):
        for command in ('tool -d "git reset --hard"', 'tool --data "git reset --hard"',
                        "tool --data 'rm -rf build'"):
            self.assertEqual(self.action(command), "ask", command)


if __name__ == "__main__":
    unittest.main()
