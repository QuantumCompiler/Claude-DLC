import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import digest as dg  # noqa: E402

ANSWER = {"answer": "x is set in f()", "lines": "10-12", "confidence": "sure", "read_directly": "no"}


class KeyTest(unittest.TestCase):
    def test_question_spacing_and_case_evened_out(self):
        a = dg.cache_key("fp", "Where is  X set?", "haiku", "v1")
        b = dg.cache_key("fp", "  where is x SET ", "haiku", "v1")
        self.assertEqual(a, b)

    def test_every_part_of_the_key_matters(self):
        base = dg.cache_key("fp", "where is x set", "haiku", "v1")
        self.assertNotEqual(base, dg.cache_key("fp2", "where is x set", "haiku", "v1"))
        self.assertNotEqual(base, dg.cache_key("fp", "where is y set", "haiku", "v1"))
        self.assertNotEqual(base, dg.cache_key("fp", "where is x set", "sonnet", "v1"))
        self.assertNotEqual(base, dg.cache_key("fp", "where is x set", "haiku", "v2"))

    def test_changed_file_changes_fingerprint(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.txt"
            p.write_text("one\n")
            before = dg.file_fingerprint(p)
            p.write_text("two\n")
            self.assertNotEqual(before, dg.file_fingerprint(p))

    def test_instructions_version_is_stable(self):
        self.assertEqual(dg.instructions_version("reader"), dg.instructions_version("reader"))


class RequestTest(unittest.TestCase):
    def test_parse(self):
        f, q = dg.parse_request("FILE: common/arg.cpp\nQUESTION: Which function parses --ctx-size?")
        self.assertEqual((f, q), ("common/arg.cpp", "Which function parses --ctx-size?"))

    def test_missing_field(self):
        with self.assertRaises(dg.DigestRequestError):
            dg.parse_request("just read common/arg.cpp")

    def test_general_questions_turned_back(self):
        for q in ["What does this file do?", "Summarize the file", "what is in this file",
                  "Explain this module", "overview", "how does this code work"]:
            with self.assertRaises(dg.DigestRequestError, msg=q):
                dg.check_specific(q)

    def test_specific_questions_pass(self):
        for q in ["Which function parses the --ctx-size value?",
                  "Explain how the n_batch default is chosen",
                  "Where is LLAMA_ARG_BATCH read and what type does it set?"]:
            dg.check_specific(q)


class AnswerTest(unittest.TestCase):
    def test_round_trip(self):
        self.assertEqual(dg.parse_answer(dg.format_answer(ANSWER)), ANSWER)

    def test_wrong_shape_rejected(self):
        self.assertIsNone(dg.parse_answer("The answer is 42."))
        self.assertIsNone(dg.parse_answer(dg.format_answer({**ANSWER, "confidence": "maybe"})))


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_put_get(self):
        c = dg.Cache(self.data, 1)
        c.put("ab" + "0" * 62, ANSWER, {})
        self.assertEqual(c.get("ab" + "0" * 62), ANSWER)
        self.assertIsNone(c.get("cd" + "0" * 62))

    def test_damaged_entry_ignored_and_replaced(self):
        c = dg.Cache(self.data, 1)
        key = "ab" + "1" * 62
        c.put(key, ANSWER, {})
        path = c._path(key)
        path.write_text("{not json")
        self.assertIsNone(c.get(key))
        self.assertFalse(path.exists())
        c.put(key, ANSWER, {})
        self.assertEqual(c.get(key), ANSWER)

    def test_entry_under_wrong_key_not_trusted(self):
        c = dg.Cache(self.data, 1)
        key, other = "ab" + "2" * 62, "ab" + "3" * 62
        c.put(key, ANSWER, {})
        c._path(other).write_text(c._path(key).read_text())
        self.assertIsNone(c.get(other))

    def test_bad_answer_shape_not_trusted(self):
        c = dg.Cache(self.data, 1)
        key = "ab" + "4" * 62
        c.put(key, {**ANSWER, "confidence": "maybe"}, {})
        self.assertIsNone(c.get(key))

    def test_size_limit_drops_oldest(self):
        c = dg.Cache(self.data, 0.002)  # about 2 KB
        keys = [f"{i:02x}" + "5" * 62 for i in range(12)]
        for i, k in enumerate(keys):
            c.put(k, {**ANSWER, "answer": "x" * 100}, {})
            os.utime(c._path(k), (1000 + i, 1000 + i))
            c.trim()
        total = sum(p.stat().st_size for p in c.entries())
        self.assertLessEqual(total, c.max_bytes)
        self.assertIsNone(c.get(keys[0]))       # oldest gone
        self.assertIsNotNone(c.get(keys[-1]))   # newest kept


class RereadTest(unittest.TestCase):
    def test_marked_at_limit(self):
        with tempfile.TemporaryDirectory() as d:
            data, project = Path(d) / "data", Path(d) / "proj"
            data.mkdir()
            project.mkdir()
            f = project / "big.cpp"
            f.write_text("x\n")
            self.assertEqual(dg.record_full_read_after_digest(data, project, f, 2), (1, False))
            self.assertFalse(dg.is_read_directly(data, project, {"read_directly": []}, f))
            self.assertEqual(dg.record_full_read_after_digest(data, project, f, 2), (2, True))
            self.assertTrue(dg.is_read_directly(data, project, {"read_directly": []}, f))
            self.assertEqual(dg.record_full_read_after_digest(data, project, f, 2), (3, False))
            self.assertEqual(dg.auto_marked(data, project), ["big.cpp"])


class HookTest(unittest.TestCase):
    """The hook script end to end, as Claude Code runs it: JSON in, JSON out."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.data, self.project = base / "data", base / "proj"
        self.data.mkdir()
        self.project.mkdir()
        self.big = self.project / "big.cpp"
        self.big.write_text("".join(f"int f{i}() {{ return {i}; }}\n" for i in range(500)))
        self.small = self.project / "small.cpp"
        self.small.write_text("int main() {}\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, kind, payload, **env):
        mine = {k: v for k, v in os.environ.items()  # the person's own model mapping is not the test's
                if not k.startswith("ANTHROPIC_DEFAULT_") and k != "CLAUDE_CODE_SUBAGENT_MODEL_FORCE"}
        e = {**mine, "CLAUDE_PLUGIN_DATA": str(self.data), "CLAUDE_PROJECT_DIR": str(self.project), **env}
        e.pop("ORCHESTRA", None)
        e.update(env)
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "hook.py"), kind],
                             input=json.dumps(payload), capture_output=True, text=True, env=e)
        self.assertFalse((self.data / "hook-errors.log").exists(),
                         (self.data / "hook-errors.log").read_text() if (self.data / "hook-errors.log").exists() else "")
        return json.loads(out.stdout)["hookSpecificOutput"] if out.stdout.strip() else None

    def agent(self, file, question, tid="t1", agent="foundry:digest"):
        return {"session_id": "s1", "cwd": str(self.project), "tool_name": "Agent", "tool_use_id": tid,
                "tool_input": {"subagent_type": agent, "description": "d",
                               "prompt": f"FILE: {file}\nQUESTION: {question}"}}

    def test_other_agents_untouched(self):
        p = self.agent("big.cpp", "Which function returns 7?", agent="Explore")
        self.assertIsNone(self.run_hook("pre-agent", p))

    def test_miss_then_store_then_hit(self):
        q = "Which function returns 7 exactly?"
        out = self.run_hook("pre-agent", self.agent("big.cpp", q))
        self.assertEqual(out["permissionDecision"], "allow")
        self.assertEqual(out["updatedInput"]["model"], "haiku")  # the family is passed per call
        post = {**self.agent("big.cpp", q), "tool_response": {"content": [
            {"type": "text", "text": dg.format_answer({**ANSWER, "answer": "f7", "lines": "8"})}]}}
        self.run_hook("post-agent", post)
        hit = self.run_hook("pre-agent", self.agent("big.cpp", "  which function RETURNS 7 exactly ", tid="t2"))
        self.assertEqual(hit["permissionDecision"], "deny")
        self.assertIn("from its cache", hit["permissionDecisionReason"])
        self.assertIn("ANSWER: f7", hit["permissionDecisionReason"])
        # editing the file makes the next ask a miss
        with self.big.open("a") as fh:
            fh.write("// edit\n")
        again = self.run_hook("pre-agent", self.agent("big.cpp", q, tid="t3"))
        self.assertEqual(again["permissionDecision"], "allow")

    def test_unsure_not_cached_and_steps_up(self):
        q = "Which function returns 9 exactly?"
        self.run_hook("pre-agent", self.agent("big.cpp", q))
        post = {**self.agent("big.cpp", q), "tool_response": {"content": [
            {"type": "text", "text": dg.format_answer({**ANSWER, "confidence": "unsure"})}]}}
        out = self.run_hook("post-agent", post)
        self.assertIn("foundry:digest-deep", out["additionalContext"])
        self.assertEqual(self.run_hook("pre-agent", self.agent("big.cpp", q, tid="t2"))["permissionDecision"], "allow")

    def test_step_up_uses_step_up_model(self):
        out = self.run_hook("pre-agent", self.agent("big.cpp", "Which function returns 3?",
                                                     agent="foundry:digest-deep"))
        self.assertEqual(out["updatedInput"]["model"], "sonnet")
        self.assertIn("Sonnet 5.6", out["permissionDecisionReason"])

    def test_alias_setting_passed_per_call_and_full_id_left_to_the_mod(self):
        (self.data / "settings.json").write_text('{"digest.reader_model": "sonnet"}')
        out = self.run_hook("pre-agent", self.agent("big.cpp", "Which function returns 4?"))
        self.assertEqual(out["updatedInput"]["model"], "sonnet")
        (self.data / "settings.json").write_text('{"digest.reader_model": "claude-opus-5-5"}')
        out = self.run_hook("pre-agent", self.agent("big.cpp", "Which function returns 4?", tid="t2"))
        self.assertEqual(out["permissionDecision"], "allow")
        self.assertNotIn("model", out["updatedInput"])
        self.assertIn("Opus 5.5", out["permissionDecisionReason"])

    def test_declines(self):
        small = self.run_hook("pre-agent", self.agent("small.cpp", "Which function is the entry point?"))
        self.assertIn("under Digest's threshold", small["permissionDecisionReason"])
        general = self.run_hook("pre-agent", self.agent("big.cpp", "What does this file do?"))
        self.assertIn("too general", general["permissionDecisionReason"])
        off = self.run_hook("pre-agent", self.agent("big.cpp", "Which function returns 7?"), ORCHESTRA="off")
        self.assertIn("Orchestra is off", off["permissionDecisionReason"])

    def test_digest_switch(self):
        (self.data / "settings.json").write_text('{"digest.enabled": false}')
        out = self.run_hook("pre-agent", self.agent("big.cpp", "Which function returns 7?"))
        self.assertIn("switched off", out["permissionDecisionReason"])

    def test_full_read_after_digest_counts_and_marks(self):
        q = "Which function returns 5 exactly?"
        self.run_hook("pre-agent", self.agent("big.cpp", q))
        self.run_hook("post-agent", {**self.agent("big.cpp", q), "tool_response": "ANSWER: f5\nLINES: 6\nCONFIDENCE: sure\nREAD_DIRECTLY: no"})
        read = {"session_id": "s1", "cwd": str(self.project), "tool_name": "Read",
                "tool_input": {"file_path": str(self.big)}, "tool_response": {}}
        ranged = {**read, "tool_input": {"file_path": str(self.big), "offset": 5, "limit": 3}}
        self.assertIsNone(self.run_hook("post-read", ranged))       # a line range is not a miss
        self.assertIsNone(self.run_hook("post-read", read))         # first full read: counted
        out = self.run_hook("post-read", read)                       # second: limit 2 reached
        self.assertIn("read directly", out["additionalContext"])
        declined = self.run_hook("pre-agent", self.agent("big.cpp", "Which function returns 6?", tid="t9"))
        self.assertIn("marked 'read directly'", declined["permissionDecisionReason"])
        events = [json.loads(l) for l in (self.data / "events.jsonl").read_text().splitlines()]
        self.assertEqual(sum(1 for e in events if e["action"] == "read_after_digest"), 2)
        self.assertFalse(any("return 5" in json.dumps(e) for e in events))  # no file contents logged

    def test_reads_inside_subagents_ignored(self):
        read = {"session_id": "s1", "agent_id": "a1", "agent_type": "foundry:digest",
                "cwd": str(self.project), "tool_name": "Read", "tool_input": {"file_path": str(self.big)}}
        self.assertIsNone(self.run_hook("post-read", read))
        self.assertFalse((self.data / "sessions" / "s1.json").exists())


if __name__ == "__main__":
    unittest.main()


class Readers(unittest.TestCase):
    """The readers are Foundry's agents; without them Digest is not offered."""

    def test_the_readers_are_foundrys_agent_files(self):
        for tier, name in (("reader", "digest"), ("deep", "digest-deep")):
            self.assertEqual(dg.agent_file(tier).parts[-3:], ("foundry", "agents", f"{name}.md"))
        self.assertTrue(dg.installed())

    def test_without_foundry_digest_is_not_offered(self):
        from orchestra_core import packs
        with mock.patch.object(packs, "find_plugin", side_effect=packs.PackError("no foundry")):
            self.assertFalse(dg.installed())
            with self.assertRaisesRegex(dg.DigestRequestError, "Foundry is not installed"):
                dg.model_override("reader", "claude-haiku-5-5")
