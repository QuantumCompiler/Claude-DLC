"""The Drafter bench's runner (bench/drafter/bench.py) on a made-up source repository, data folder and transcripts."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "bench" / "drafter" / "bench.py"
GATE = ROOT / "scripts" / "drafter_gate.py"
TASKS = ("implement-weight-notation", "llama-size-suffix", "port-regex-partial", "docs-scripts")
CAPS = (1.5, 1.5, 2.5, 1.5)
README = "gguf-py/README.md"


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(os.path.realpath(temp.name))
        self.data = self.root / "data"
        self.config = self.root / "config"
        self.source = self.root / "source"
        self.runs = self.root / "runs"
        self.files = self.root / "files"
        for folder in (self.data, self.config, self.root / "home", self.source / "gguf-py", self.files / "drafter"):
            folder.mkdir(parents=True)
        (self.source / "code.txt").write_text("old\n")
        (self.source / "CLAUDE.md").write_text("rules\n")
        (self.source / README).write_text("readme\n")
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "one")
        self.pin = self.git("rev-parse", "HEAD").strip()
        self.write_tasks()
        self.sessions = 0
        self.spend("lead", 0)

    def git(self, *args: str, folder=None) -> str:
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-C",
                               str(folder or self.source), *args], check=True, capture_output=True, text=True).stdout

    def write_tasks(self):
        tasks = []
        for name, cap in zip(TASKS, CAPS):
            judge = self.files / name / "check.sh"
            judge.parent.mkdir(parents=True)
            judge.write_text('cd "$ORCHESTRA_BENCH" && echo HIDDEN-OUTPUT && grep -q new code.txt\n')
            work = self.files / "drafter" / "tasks" / f"{name}.md"
            work.parent.mkdir(parents=True, exist_ok=True)
            work.write_text(f"Do {name}.\n")
            tasks.append({"name": name, "cap": cap, "work": f"tasks/{name}.md", "judge": f"../{name}/check.sh",
                          "visible": [] if name == "docs-scripts" else ["grep -q new code.txt"]})
        (self.files / "drafter" / "tasks.json").write_text(json.dumps({"pin": self.pin, "tasks": tasks}))

    def env(self, session="lead") -> dict:
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_HUB_DIR", "ORCHESTRA", "ORCHESTRA_GATES")}
        env.update(CLAUDE_PLUGIN_DATA=str(self.data), CLAUDE_CONFIG_DIR=str(self.config),
                   HOME=str(self.root / "home"), CLAUDE_CODE_SESSION_ID=session)
        return env

    def bench(self, *args: str, code: int = 0, session="lead", cwd=None) -> str:
        ran = subprocess.run([sys.executable, "-B", str(BENCH), "--data", str(self.data), "--source",
                              str(self.source), "--runs-dir", str(self.runs), "--tasks",
                              str(self.files / "drafter" / "tasks.json"), *args],
                             capture_output=True, text=True, timeout=60, env=self.env(session),
                             cwd=str(cwd or self.root))
        self.assertEqual(ran.returncode, code, ran.stdout + ran.stderr)
        self.assertNotIn("HIDDEN-OUTPUT", ran.stdout + ran.stderr)
        return ran.stdout

    def spend(self, session: str, dollars: float, model: str = "claude-sonnet-5-6") -> None:
        """Give a session a transcript that costs `dollars` in output: $10 a million on Sonnet, $0.50 on Haiku."""
        each = 2_000_000 if "haiku" in model else 100_000
        usage = {"input_tokens": 0, "output_tokens": round(dollars * each), "cache_read_input_tokens": 0,
                 "cache_creation_input_tokens": 0}
        path = self.config / "projects" / "p" / f"{session}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"type": "assistant", "message": {"id": "m1", "model": model,
                                                                    "usage": usage}}) + "\n")

    def start(self, made: dict, dollars: float = 0.1) -> str:
        """Mark a Drafter from its start prompt, as the hook does."""
        self.sessions += 1
        session = f"d{self.sessions}"
        self.spend(session, dollars, made["model"])
        subprocess.run([sys.executable, "-B", str(GATE), "user-prompt"], check=True, capture_output=True, text=True,
                       input=json.dumps({"session_id": session, "prompt": made["prompt"]}), env=self.env(session))
        return session

    def begin(self, dollars: float = 0.1):
        made = json.loads(self.bench("next"))
        session = self.start(made, dollars)
        self.bench("work")
        return made, session, Path(made["prompt"].splitlines()[2].partition(": ")[2])

    def state(self) -> dict:
        return json.loads((self.data / "bench" / "drafter" / "state.json").read_text())

    def cap_file(self, name: str) -> float:
        return json.loads((self.data / "bench" / "drafter" / "caps" / f"{name}.json").read_text())["other_usd"]


class RunTest(Base):
    def test_a_session_id_and_init_are_needed(self):
        self.assertIn("CLAUDE_CODE_SESSION_ID", self.bench("init", code=1, session=""))
        self.assertTrue(self.bench("next", code=1).startswith("Refused:"))
        self.bench("init")
        self.assertIn("not a bench Lead", self.bench("next", code=1, session="other"))

    def test_order_of_runs(self):
        self.bench("init")
        runs = self.state()["runs"]
        self.assertEqual([r["id"] for r in runs], [f"r{n:02d}" for n in range(1, 17)])
        self.assertEqual([r["task"] for r in runs], [t for t in TASKS for _ in range(4)])
        self.assertEqual("".join(r["arm"] for r in runs), "ABBA" * 4)

    def test_next_makes_the_copy_and_the_start(self):
        self.bench("init")
        made = json.loads(self.bench("next"))
        copy = self.runs / "r01" / "llama.cpp"
        self.assertEqual(made["title"], "Orchestra Drafter - bench r01 Coding")
        self.assertTrue(made["model"].startswith("claude-haiku"))
        self.assertEqual(made["prompt"].splitlines()[:5], [
            "[orchestra: drafter]", "job: bench-r01-d1", f"area: {copy}", "bench-cap: 1.5", "bench-run: r01"])
        self.assertFalse((copy / "CLAUDE.md").exists())
        self.assertEqual(self.git("status", "--porcelain", folder=copy), "")
        self.assertIn("is open", self.bench("next", code=1))
        self.assertIn("marks have the job", self.bench("work", code=1))

    def test_a_dropped_run_is_taken_again(self):
        self.bench("init")
        self.begin()
        self.bench("drop", "--reason", "it hung")
        made = json.loads(self.bench("next"))
        self.assertIn("job: bench-r01-2-d1", made["prompt"])

    def test_money_stops_next(self):
        self.bench("init")
        self.spend("lead", 28.6)
        self.assertIn("stop: report", self.bench("next", code=1))
        self.spend("lead", 28.4)
        self.bench("next")

    def test_a_kept_figure_is_used_and_an_unpriced_session_refuses(self):
        self.bench("init")
        self.spend("lead", 2)
        self.assertIn("$2.00", self.bench("status"))
        (self.config / "projects" / "p" / "lead.jsonl").unlink()
        self.assertIn("$2.00", self.bench("status"))
        self.bench("init", session="second")
        self.assertIn("cannot be priced", self.bench("status", code=1))

    def test_check_applies_the_changes_and_resets(self):
        self.bench("init")
        _, _, copy = self.begin()
        self.assertIn("Check: fail", self.bench("check"))
        (copy / "code.txt").write_text("new\n")
        (copy / "added.txt").write_text("more\n")
        said = self.bench("check")
        self.assertIn("+new", said)
        self.assertIn("+more", said)
        self.assertIn("Check: pass", said)
        self.assertEqual((self.source / "code.txt").read_text(), "old\n")
        self.assertFalse((self.source / "added.txt").exists())
        self.assertFalse((self.source / "CLAUDE.md").exists())

    def test_a_symlink_is_not_applied(self):
        self.bench("init")
        _, _, copy = self.begin()
        (copy / "code.txt").unlink()
        (copy / "code.txt").symlink_to(self.root / "elsewhere")
        said = self.bench("check")
        self.assertIn("symlink", said)
        self.assertIn("Check: fail", said)
        self.assertFalse((self.source / "code.txt").is_symlink())

    def test_rounds_then_move_up(self):
        self.bench("init")
        made, _, copy = self.begin(0.2)
        self.assertIn("run check first", self.bench("round", "--findings", "a", code=1))
        (copy / "code.txt").write_text("new\n")
        for number, finding in ((1, "a"), (2, "b")):
            self.bench("check")
            self.assertEqual(self.bench("round", "--findings", finding).strip(),
                             f"Round {number} of 2: send it by message")
        self.bench("check")
        self.assertIn("Move up: the limit of 2 rounds", self.bench("round", "--findings", "c"))
        self.spend("lead", 0.3)
        moved = json.loads(self.bench("move-up"))
        self.assertTrue(moved["title"].endswith(" (Sonnet)"))
        self.assertTrue(moved["model"].startswith("claude-sonnet"))
        self.assertIn("job: bench-r01-d2", moved["prompt"])
        self.assertAlmostEqual(self.cap_file("r01"), 0.5)
        self.start(moved)
        self.assertIn("Open findings: a, b, c", self.bench("work"))
        self.bench("check")
        self.assertIn("Round 1 of 2", self.bench("round", "--findings", "a"))
        self.bench("check")
        self.assertIn("Stop: finish the run", self.bench("round", "--cannot"))

    def test_the_same_finding_twice_and_a_refused_move_up(self):
        self.bench("init")
        made, _, _ = self.begin()
        self.bench("started", "--session-id", "local_1")
        self.bench("check")
        self.bench("round", "--findings", "a")
        self.bench("check")
        self.assertIn("the same finding twice", self.bench("round", "--findings", "a"))
        self.bench("move-up")
        kept = json.loads(self.bench("move-up", "--refused"))
        self.assertEqual(kept["session_id"], "local_1")
        self.assertTrue(kept["model"].startswith("claude-sonnet"))
        self.assertIn("Open findings: a", self.bench("work"))

    def test_a_drafter_on_the_wrong_model_does_not_count(self):
        self.bench("init")
        _, session, _ = self.begin()
        self.spend(session, 0.1, "claude-sonnet-5-6")
        self.assertIn("not haiku: drop the run", self.bench("finish", code=1))

    def test_two_failed_checks(self):
        self.bench("init")
        self.begin()
        self.bench("check")
        self.bench("check")
        self.assertIn("two failed checks in a row", self.bench("round", "--findings", "a"))


class FixedTest(Base):
    def test_next_is_refused_from_a_folder_that_does_not_hold_the_copies(self):
        self.bench("init")
        self.assertIn("outside this folder", self.bench("next", code=1, cwd=self.source))
        self.assertFalse(self.runs.exists())

    def test_the_copies_hide_themselves_from_git(self):
        self.bench("init")
        self.bench("next")
        self.assertEqual((self.runs / ".gitignore").read_text(), "*\n")

    def test_copies_inside_a_repository_are_not_picked_up_by_git(self):
        self.git("init", "-q", folder=self.root / "files")
        self.runs = self.files / ".bench-runs"
        self.bench("init")
        self.bench("next")
        self.assertTrue((self.runs / "r01" / "llama.cpp" / "code.txt").is_file())
        seen = self.git("add", "--dry-run", "--all", folder=self.files)
        self.assertNotIn(".bench-runs", seen)
        self.assertIn("drafter/tasks.json", seen)

    def test_a_changed_bench_file_stops_the_bench(self):
        self.bench("init")
        with (self.files / "llama-size-suffix" / "check.sh").open("a") as out:
            out.write("true\n")
        self.assertIn("changed since init", self.bench("next", code=1))
        self.assertIn("changed since init", self.bench("init", code=1))
        self.bench("status")


class ReportTest(Base):
    def run_all(self, a_cost: float, b_cost: float, failing=()) -> None:
        """Finish all 16 runs; those named in `failing` fail their hidden check."""
        self.bench("init")
        for number in range(16):
            arm = "ABBA"[number % 4]
            _, _, copy = self.begin(a_cost if arm == "A" else b_cost)
            (copy / "code.txt").write_text("bad\n" if f"r{number + 1:02d}" in failing else "new\n")
            said = self.bench("finish")
            self.assertRegex(said, r"^Recorded r\d\d\. Spent so far \$\d+\.\d\d of \$30\.\n$")
            if number == 0:
                self.assertNotIn("pass", self.bench("status"))
                self.assertIn("unfinished", self.bench("report", code=1))
                stopped = self.bench("report", "--stopped")
                self.assertIn("not decided", stopped)
                self.assertIn("nest.haiku_kinds gets: nothing", stopped)

    def timed(self, a: float, b: float) -> str:
        """The report with every A run taking `a` seconds and every B run `b`: real times are too noisy to judge."""
        state = self.state()
        for run in state["runs"]:
            run["seconds"] = a if run["arm"] == "A" else b
        (self.data / "bench" / "drafter" / "state.json").write_text(json.dumps(state))
        return self.bench("report")

    def test_cheaper_haiku_takes_the_kinds_unless_slower(self):
        self.run_all(0.01, 0.9)
        self.assertIn("nest.haiku_kinds gets: foundry:implement, foundry:port", self.timed(15, 10))
        self.assertIn("nest.haiku_kinds gets: nothing", self.timed(16, 10))
        self.assertEqual((self.source / "code.txt").read_text(), "old\n")

    def test_a_failing_a_run_loses_the_kind_and_a_failing_b_run_does_not(self):
        # r04 is an A run of implement-weight-notation, r10 a B run of port-regex-partial.
        self.run_all(0.01, 0.9, failing=("r04", "r10"))
        said = self.timed(10, 10)
        self.assertIn("| r04 | A | fail |", said)
        self.assertIn("| r10 | B | fail |", said)
        self.assertIn("nest.haiku_kinds gets: foundry:port\n", said)

    def test_dearer_haiku_takes_nothing(self):
        self.run_all(0.9, 0.01)
        self.assertIn("nest.haiku_kinds gets: nothing", self.timed(10, 10))


if __name__ == "__main__":
    unittest.main()
