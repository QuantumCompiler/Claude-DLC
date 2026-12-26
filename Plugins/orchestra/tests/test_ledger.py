import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from orchestra_core import events, ledger, runs  # noqa: E402
from orchestra_core.ledger import LedgerError  # noqa: E402

RATES = ledger.load_rates()


def usage(inp=0, w5=0, w1=0, read=0, out=0, **extra):
    u = {
        "input_tokens": inp,
        "cache_creation_input_tokens": w5 + w1,
        "cache_read_input_tokens": read,
        "output_tokens": out,
        "cache_creation": {"ephemeral_5m_input_tokens": w5, "ephemeral_1h_input_tokens": w1},
        "service_tier": "standard",
        "speed": "standard",
        "inference_geo": "global",
        "iterations": [{"type": "message"}],
    }
    u.update(extra)
    return u


def record(model="claude-opus-5-5", msg_id="m1", ts="2026-12-10T10:00:00Z", **u):
    return {"type": "assistant", "timestamp": ts,
            "message": {"id": msg_id, "model": model, "usage": usage(**u)}}


def write_jsonl(path: Path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records))


def cost(rec):
    call = ledger.call_from_record(rec, "main", "test:1")
    return sum(ledger.price_call(call, RATES).values(), Decimal(0))


class ArithmeticTest(unittest.TestCase):
    def test_each_kind_at_its_own_price(self):
        # Opus 5.5: input 4, 5m write 5, 1h write 8, read 0.20, output 20 per MTok
        self.assertEqual(cost(record(inp=1_000_000)), Decimal(4))
        self.assertEqual(cost(record(w5=1_000_000)), Decimal(5))
        self.assertEqual(cost(record(w1=1_000_000)), Decimal(8))
        self.assertEqual(cost(record(read=1_000_000)), Decimal("0.20"))
        self.assertEqual(cost(record(out=1_000_000)), Decimal(20))

    def test_matches_claude_codes_own_figure(self):
        # session 503b5fd6: Claude Code reported costUSD 0.1791618
        self.assertEqual(cost(record(inp=2, w1=21670, read=21669, out=73)), Decimal("0.1791618"))

    def test_cache_reads_are_not_priced_as_input(self):
        as_read = cost(record(read=100_000))
        as_input = cost(record(inp=100_000))
        self.assertEqual(as_read, Decimal("0.02"))
        self.assertEqual(as_input, Decimal("0.4"))

    def test_haiku_long_prompt_tier(self):
        short = cost(record(model="claude-haiku-5-5", inp=100_000, out=1000))
        long = cost(record(model="claude-haiku-5-5", inp=50_000, read=50_001, out=1000))
        self.assertEqual(short, Decimal("0.0105"))  # 0.1*0.1 + 0.001*0.5
        # 100,001 prompt tokens -> whole request at long prices
        self.assertEqual(long, Decimal("0.03000005"))  # 0.05*0.5 + 0.050001*0.05 + 0.001*2.5

    def test_fast_mode_and_region(self):
        self.assertEqual(cost(record(out=1_000_000, speed="fast")), Decimal(40))
        self.assertEqual(cost(record(inp=1_000_000, inference_geo="us")), Decimal("4.4"))

    def test_web_search_priced_per_thousand(self):
        rec = record(server_tool_use={"web_search_requests": 3, "web_fetch_requests": 2})
        self.assertEqual(cost(rec), Decimal("0.03"))

    def test_dated_model_id_matches(self):
        self.assertEqual(cost(record(model="claude-haiku-4-5-20251001", out=1_000_000)), Decimal(5))


class BadRecordTest(unittest.TestCase):
    def assertError(self, rec, *words):
        with self.assertRaises(LedgerError) as ctx:
            cost(rec)
        for w in words:
            self.assertIn(w, str(ctx.exception))

    def test_unknown_model_named(self):
        self.assertError(record(model="claude-nimbus-9"), "claude-nimbus-9", "unknown model")

    def test_missing_field(self):
        rec = record()
        del rec["message"]["usage"]["output_tokens"]
        self.assertError(rec, "output_tokens")

    def test_missing_usage(self):
        rec = record()
        del rec["message"]["usage"]
        self.assertError(rec, "no usage")

    def test_non_numeric_count(self):
        rec = record()
        rec["message"]["usage"]["input_tokens"] = None
        self.assertError(rec, "input_tokens")

    def test_cache_write_without_split(self):
        rec = record(w1=10)
        del rec["message"]["usage"]["cache_creation"]
        self.assertError(rec, "5-minute/1-hour")

    def test_split_disagrees_with_total(self):
        rec = record(w1=10)
        rec["message"]["usage"]["cache_creation_input_tokens"] = 11
        self.assertError(rec, "!=")

    def test_unknown_region_speed_tier_iteration(self):
        self.assertError(record(inference_geo="mars"), "mars")
        self.assertError(record(speed="warp"), "warp")
        self.assertError(record(service_tier="priority"), "priority")
        self.assertError(record(iterations=[{"type": "advisor_message", "model": "x"}]), "advisor_message")

    def test_fast_on_model_without_fast_prices(self):
        self.assertError(record(model="claude-sonnet-5-5", speed="fast"), "fast")


def _tier(inp, out, **extra):
    return {"input": Decimal(inp), "cache_write_5m": Decimal(inp), "cache_write_1h": Decimal(inp),
            "cache_read": Decimal(inp), "output": Decimal(out), **extra}


class EstimateTest(unittest.TestCase):
    """A model with no entry in rates.json is priced as an estimate only when the caller asks."""

    def test_real_pricing_stays_strict(self):
        call = ledger.call_from_record(record(model="claude-nimbus-9", inp=1_000_000), "main", "t:1")
        with self.assertRaises(LedgerError):
            ledger.price_call(call, RATES)

    def test_an_estimate_uses_the_dearest_models_entry(self):
        call = ledger.call_from_record(record(model="claude-nimbus-9", out=1_000_000), "main", "t:1")
        dearest = max(m["output"] for m in RATES["models"].values())
        self.assertEqual(sum(ledger.price_call(call, RATES, estimate=True).values(), Decimal(0)), dearest)
        self.assertEqual(ledger.dearest_rates(RATES)["output"], dearest)

    def test_a_known_model_is_not_estimated(self):
        call = ledger.call_from_record(record(inp=1_000_000), "main", "t:1")
        self.assertEqual(sum(ledger.price_call(call, RATES, estimate=True).values(), Decimal(0)), Decimal(4))

    def test_a_fast_call_uses_the_dearest_models_fast_tier_when_it_has_one(self):
        rates = {**RATES, "models": {"cheap": _tier(1, 5), "dear": _tier(1, 10, fast=_tier(3, 30)),
                                     "dearer": _tier(1, 12)}}
        call = ledger.call_from_record(record(model="unknown-1", out=1_000_000, speed="fast"), "main", "t:1")
        # the dearest is "dearer", which has no fast tier: its standard tier
        self.assertEqual(sum(ledger.price_call(call, rates, estimate=True).values(), Decimal(0)), Decimal(12))
        rates["models"]["dearer"] = _tier(1, 12, fast=_tier(3, 30))
        self.assertEqual(sum(ledger.price_call(call, rates, estimate=True).values(), Decimal(0)), Decimal(30))


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.projects = Path(self.tmp.name) / "projects"
        self.sid = "11111111-2222-3333-4444-555555555555"
        main = self.projects / "proj" / f"{self.sid}.jsonl"
        write_jsonl(main, [
            {"type": "user", "message": {"content": "secret prompt"}},
            record(msg_id="a", out=1000, ts="2026-12-10T10:00:00Z"),
            record(msg_id="a", out=1000, ts="2026-12-10T10:00:01Z"),  # same message, second block
            record(msg_id="b", inp=1000, ts="2026-12-10T10:05:00Z"),
            {"type": "assistant", "message": {"model": "<synthetic>", "usage": {}}},
        ])
        sub = main.with_suffix("") / "subagents"
        write_jsonl(sub / "agent-abc.jsonl", [record(model="claude-haiku-5-5", msg_id="c", out=2000)])
        (sub / "agent-abc.meta.json").write_text('{"agentType": "orchestra-digest"}')

    def tearDown(self):
        self.tmp.cleanup()

    def test_split_by_agent_sums_to_total(self):
        b = ledger.session_cost(self.sid, RATES, self.projects)
        self.assertEqual(b.calls, 3)  # duplicate block counted once, synthetic skipped
        self.assertEqual(b.by_agent["main"]["cost"], Decimal("0.024"))  # 1000*20 + 1000*4 per M
        self.assertEqual(b.by_agent["orchestra-digest (abc)"]["cost"], Decimal("0.001"))
        self.assertEqual(sum(v["cost"] for v in b.by_agent.values()), b.total)
        self.assertEqual(sum(b.by_model.values()), b.total)
        self.assertEqual(sum(b.by_kind.values()), b.total)
        self.assertEqual(b.start, "2026-12-10T10:00:00Z")

    def test_tokens_by_model_kind_joins_the_two_cache_write_sizes(self):
        main = self.projects / "proj" / f"{self.sid}.jsonl"
        with main.open("a") as fh:
            fh.write(json.dumps(record(msg_id="w", w5=30, w1=12, read=7)) + "\n")
        out = ledger.session_cost(self.sid, RATES, self.projects).as_dict()["tokens_by_model_kind"]
        self.assertEqual(out["claude-opus-5-5"], {"input": 1000, "output": 1000, "cache_read": 7, "cache_write": 42})
        self.assertEqual(out["claude-haiku-5-5"], {"input": 0, "output": 2000, "cache_read": 0, "cache_write": 0})

    def test_streamed_provisional_record_replaced_by_final(self):
        main = self.projects / "proj" / f"{self.sid}.jsonl"
        with main.open("a") as fh:
            fh.write(json.dumps(record(msg_id="z", inp=100, out=1)) + "\n")
            fh.write(json.dumps(record(msg_id="z", inp=100, out=500)) + "\n")
        b = ledger.session_cost(self.sid, RATES, self.projects)
        self.assertEqual(b.calls, 4)
        self.assertEqual(b.tokens_by_kind["output"], 1000 + 2000 + 500)

    def test_duplicate_with_different_usage_is_an_error(self):
        main = self.projects / "proj" / f"{self.sid}.jsonl"
        with main.open("a") as fh:
            fh.write(json.dumps(record(msg_id="b", inp=999)) + "\n")
        with self.assertRaises(LedgerError):
            ledger.session_cost(self.sid, RATES, self.projects)

    def test_missing_session_is_an_error(self):
        with self.assertRaises(LedgerError):
            ledger.session_cost("nope", RATES, self.projects)

    def test_run_record_has_no_prompt_text(self):
        b = ledger.session_cost(self.sid, RATES, self.projects)
        data = Path(self.tmp.name) / "data"
        path = runs.save_run(data, "demo", "pass", False, self.sid, b, RATES)
        text = path.read_text()
        self.assertNotIn("secret prompt", text)
        saved = json.loads(text)
        self.assertEqual(saved["orchestra"], "off")
        self.assertEqual(Decimal(saved["total_usd"]), Decimal("0.025"))

    def test_compare(self):
        def run(state, usd, check="pass"):
            return {"orchestra": state, "total_usd": usd, "check": check}
        result = runs.compare([run("off", "1.00"), run("off", "1.20"), run("on", "0.80"), run("on", "0.90")])
        self.assertEqual(result["difference"], Decimal("-0.25"))
        self.assertEqual(result["percent"], Decimal("-0.25") / Decimal("1.10") * 100)
        self.assertFalse(result["within_spread"])
        close = runs.compare([run("off", "1.00"), run("off", "1.30"), run("on", "1.10"), run("on", "1.20")])
        self.assertTrue(close["within_spread"])

    def test_digest_then_full_read_counted_against_saving(self):
        sub = self.projects / "proj" / self.sid / "subagents"
        write_jsonl(sub / "agent-dig.jsonl", [record(model="claude-haiku-5-5", msg_id="d", out=4000)])
        (sub / "agent-dig.meta.json").write_text('{"agentType": "orchestra:orchestra-digest", "toolUseId": "tu1"}')
        data = Path(self.tmp.name) / "data"
        data.mkdir()
        evs = [
            {"session": self.sid, "part": "digest", "action": "answered", "file": "a.cpp", "tool_use_id": "tu1"},
            {"session": self.sid, "part": "digest", "action": "read_after_digest", "file": "a.cpp"},
            {"session": "other", "part": "digest", "action": "read_after_digest", "file": "b.cpp"},
        ]
        (data / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in evs))
        b = ledger.session_cost(self.sid, RATES, self.projects)
        ledger_projects = self.projects
        try:
            events.find_transcript = lambda sid: ledger.find_transcript(sid, ledger_projects)
            summary = events.digest_summary(data, self.sid, b)
        finally:
            events.find_transcript = ledger.find_transcript
        self.assertEqual(Decimal(summary["digest_reader_usd"]), Decimal("0.002"))  # 4000 * 0.50 / M
        self.assertEqual(Decimal(summary["digest_wasted_usd"]), Decimal("0.002"))
        self.assertEqual(summary["digested_then_read_in_full"], ["a.cpp"])
        self.assertEqual(summary["events"]["digest.read_after_digest"], 1)

    def test_bad_task_and_check(self):
        b = ledger.Breakdown()
        with self.assertRaises(LedgerError):
            runs.save_run(Path(self.tmp.name), "../x", "pass", True, self.sid, b, RATES)
        with self.assertRaises(LedgerError):
            runs.save_run(Path(self.tmp.name), "ok", "maybe", True, self.sid, b, RATES)


if __name__ == "__main__":
    unittest.main()


class FirstCallSplit(unittest.TestCase):
    def test_first_call_cache_split_is_recorded_per_agent(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.jsonl"
            write_jsonl(p, [
                record(msg_id="a", w1=3000, w5=500, read=100, out=10),
                record(msg_id="b", w1=200, read=3600, out=50),
            ])
            calls = ledger.read_calls(p, "main")
            b = ledger.cost_of_calls(calls, RATES).as_dict()
            f = b["by_agent"]["main"]["first_call"]
            self.assertEqual((f["cache_write_5m"], f["cache_write_1h"], f["cache_read"]), (500, 3000, 100))
            first = ledger.price_call(calls[0], RATES)
            want = first["cache_write_5m"] + first["cache_write_1h"] + first["cache_read"]
            self.assertEqual(Decimal(f["overhead_usd"]), want)
            self.assertLess(Decimal(f["overhead_usd"]), Decimal(b["by_agent"]["main"]["usd"]))


class PrefixReport(unittest.TestCase):
    def test_report_table_shows_overhead_next_to_cost(self):
        import importlib.util
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("bench_report2", root / "bench" / "report.py")
        rep = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rep)
        with tempfile.TemporaryDirectory() as d:
            data = Path(d)
            folder = data / "runs" / "port-regex-partial"
            folder.mkdir(parents=True)
            rec = {"orchestra": "on", "check": "pass", "total_usd": "1.00", "session_id": "abcdef123456",
                   "tokens_by_kind": {"cache_read": 1},
                   "by_agent": {"main": {"usd": "0.50", "models": [], "first_call": {
                       "cache_write_5m": 0, "cache_write_1h": 4000, "cache_read": 0, "overhead_usd": "0.10"}}}}
            (folder / "x-on-abcdef12.json").write_text(json.dumps(rec))
            table = rep.prefix_table(data)
            self.assertIn("| 0 / 4,000 / 0 | $0.10 | $0.50 | 20% |", table)


class HeadlessFirstCalls(unittest.TestCase):
    def test_every_headless_stage_and_gate_subagent_gets_its_first_call(self):
        from orchestra_core import runner
        with tempfile.TemporaryDirectory() as d:
            proj = Path(d)
            sess = proj / "p"
            write_jsonl(sess / "inv.jsonl", [record(msg_id="a", w1=400, read=4000), record(msg_id="b", read=4400)])
            write_jsonl(sess / "rev.jsonl", [record(msg_id="a", w5=7000, read=100)])
            write_jsonl(sess / "gate.jsonl", [record(msg_id="a", w1=900)])
            write_jsonl(sess / "gate" / "subagents" / "agent-h1.jsonl", [record(msg_id="a", w1=2000)])
            write_jsonl(sess / "gate" / "subagents" / "agent-h2.jsonl", [record(msg_id="a", w1=3000)])
            state = {"headless": [{"session": "inv", "stage": "inventory", "mode": "inventory"},
                                  {"session": "rev", "stage": "review", "mode": "review"},
                                  {"session": "gate", "stage": "review", "mode": "gate"}]}
            out = runner.headless_prefix(state, RATES, proj)
            self.assertEqual((out["inventory"]["cache_write_1h"], out["inventory"]["cache_read"]), (400, 4000))
            r = out["review"]
            self.assertEqual((r["cache_write_5m"], r["cache_write_1h"], r["first_calls"]), (7000, 900 + 2000 + 3000, 4))
            self.assertLess(Decimal(r["overhead_usd"]), Decimal(r["usd"]) + 1)


class PrefixReportStages(unittest.TestCase):
    def test_report_reads_headless_stages_and_falls_back_to_by_agent(self):
        import importlib.util
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("bench_report3", root / "bench" / "report.py")
        rep = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rep)
        fc = {"cache_write_5m": 7000, "cache_write_1h": 0, "cache_read": 100, "overhead_usd": "0.05",
              "usd": "0.20", "first_calls": 1}
        new = {"session_id": "aaaaaaaa1", "orchestra": "on", "check": "pass", "total_usd": "1", "tokens_by_kind": {},
               "playbook": {"headless_first_calls": {"inventory": fc, "review": dict(fc, usd="0.10")}},
               "by_agent": {"main": {"usd": "9.00", "first_call": {"cache_write_5m": 1, "cache_write_1h": 1,
                                                                    "cache_read": 1, "overhead_usd": "9.00"}}}}
        old = {"session_id": "bbbbbbbb1", "orchestra": "on", "check": "pass", "total_usd": "1", "tokens_by_kind": {},
               "by_agent": {"main": {"usd": "0.50", "first_call": {"cache_write_5m": 0, "cache_write_1h": 4000,
                                                                    "cache_read": 0, "overhead_usd": "0.10"}}}}
        rows = list(rep.prefix_rows(new)) + list(rep.prefix_rows(old))
        self.assertEqual([r[0] for r in rows], ["stage inventory", "stage review", "main"])
        self.assertEqual(rows[1][2], "0.10")
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "runs" / "port-regex-partial"
            folder.mkdir(parents=True)
            (folder / "n.json").write_text(json.dumps(new))
            t = rep.prefix_table(Path(d))
            self.assertIn("stage inventory | 7,000 / 0 / 100 | $0.05 | $0.20 | 25%", t)
            self.assertIn("stage review | 7,000 / 0 / 100 | $0.05 | $0.10 | 50%", t)
            self.assertNotIn("9.00", t)
