"""Looking for new models: the pages, the schedule, the proposals and the prices. No test touches the network: every
check is given its pages."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.request
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import orchestra  # noqa: E402
from orchestra_core import discovery, ledger, models  # noqa: E402

NOW = 1_800_000_000.0
NEW = "claude-sonnet-9-1"

OVERVIEW = """# Models
| Feature | Claude Fable 1.1 | Claude Opus 1.1 | Claude Sonnet 9.1 | Claude Haiku 1.1 |
|:--|:--|:--|:--|:--|
| Claude API ID | `claude-fable-1-1` | `claude-opus-1-1` | `claude-sonnet-9-1` | `claude-haiku-1-1` |
"""

PRICING = """# Pricing
| Model | Base input tokens | 5m cache writes | 1h cache writes | Cache hits and refreshes | Output tokens |
|---|---|---|---|---|---|
| Claude Fable 1.1 | $8 / MTok | $10 / MTok | $16 / MTok | $0.20 / MTok | $40 / MTok |
| Claude Opus 1.1 ([note](/docs/note)) | $4 / MTok | $5 / MTok | $8 / MTok | $0.20 / MTok | $20 / MTok |
| Claude Sonnet 9.1 | $3 / MTok | $3.75 / MTok | $6 / MTok | $0.30 / MTok<sup>2</sup> | $15 / MTok |
| Claude Haiku 1.1 (for prompts up to 100,000 tokens) | $0.10 / MTok | $0.125 / MTok | $0.20 / MTok | $0.01 / MTok | $0.50 / MTok |
| Claude Haiku 1.1 (for prompts over 100,000 tokens) | $0.50 / MTok | $0.625 / MTok | $1 / MTok | $0.05 / MTok | $2.50 / MTok |
"""

CONFIG = """# Model configuration
Use Claude Code v3.0.5 or later with Opus 1.1 and Sonnet 9.1.
Fable 1.1 requires Claude Code v3.0.2 or later, and Fable 1.0 requires v3.0.1 or later.

| Version | Change |
|---|---|
| v3.0.9 | `haiku` resolves to Haiku 1.1 on the Anthropic API |
| v3.0.7 | `haiku` resolves to Haiku 1.1 and `sonnet` to Sonnet 9.1. |
"""


def pages(overview=OVERVIEW, pricing=PRICING, config=CONFIG):
    held = {discovery.OVERVIEW_URL: overview, discovery.PRICING_URL: pricing, discovery.CONFIG_URL: config}
    return held.__getitem__


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.data.mkdir()
        env = mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_DATA": str(self.data)})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_HUB_DIR", None)

    def held(self):
        return json.loads((self.data / "models.json").read_text())

    def approve(self, family, model_id):
        data = self.held()
        data.setdefault("approved", {})[family] = model_id
        (self.data / "models.json").write_text(json.dumps(data))


class CheckTest(Base):
    def test_a_new_sonnet_is_proposed_with_its_price_and_minimum_version(self):
        before = models.approved(self.data)
        state = discovery.check(self.data, pages(), NOW)
        self.assertEqual((state["ok"], state["error"]), (True, None))
        [found] = discovery.proposals(self.data)
        self.assertEqual((found["proposed"], found["current"], found["source"]), (NEW, before["sonnet"], "page"))
        self.assertEqual(found["proposed_price"], {"input": "3", "output": "15", "cache_read": "0.30"})
        self.assertEqual(found["min_claude"], "3.0.5")
        self.assertEqual(self.held()["approved"], before)
        haiku = state["models"]["claude-haiku-1-1"]
        self.assertEqual((haiku["long_prompt_tokens"], haiku["long_prompt"]["output"]), (100000, "2.50"))
        self.assertEqual(haiku["min_claude"], "3.0.7")
        self.assertEqual(state["models"]["claude-fable-1-1"]["min_claude"], "3.0.2")
        self.assertIn("Sonnet 9.1 is available", discovery.notice([found]))

    def test_no_minimum_version_is_not_a_failure(self):
        state = discovery.check(self.data, pages(config="# nothing"), NOW)
        self.assertTrue(state["ok"])
        self.assertIsNone(state["models"][NEW]["min_claude"])

    def test_pages_that_are_not_as_expected_change_nothing(self):
        approved = models.approved(self.data)
        good = discovery.check(self.data, pages(), NOW)["models"]

        def timeout(_url):
            raise TimeoutError()

        def redirect(url):
            raise discovery.DiscoveryError(f"{url} redirected")

        bad = [
            pages(overview=OVERVIEW.replace("| Claude Sonnet 9.1 |", "| Claude Opus 9.1 |")),
            pages(overview=OVERVIEW.replace("`claude-sonnet-9-1`", "`claude-sonnet-9-1; rm`")),
            pages(overview="<html>moved</html>"),
            pages(pricing=PRICING.replace("| Base input tokens | 5m cache writes |",
                                          "| 5m cache writes | Base input tokens |")),
            pages(pricing=PRICING.replace("| $40 / MTok |", "|")),
            timeout,
            redirect,
        ]
        for n, get in enumerate(bad):
            with self.subTest(n):
                state = discovery.check(self.data, get, NOW + n)
                self.assertFalse(state["ok"])
                self.assertTrue(state["error"])
                self.assertEqual(state["models"], good)
                self.assertEqual(self.held()["approved"], approved)

    def test_a_price_that_cannot_be_one_rejects_that_model(self):
        approved = models.approved(self.data)
        for price in ("$5000 / MTok", "$0 / MTok", "$1 / MTok", "free"):
            with self.subTest(price):
                state = discovery.check(self.data, pages(pricing=PRICING.replace("$15 / MTok", price)), NOW)
                self.assertNotIn(NEW, state["models"])
                self.assertIn("Sonnet 9.1", state["error"])
                self.assertEqual(discovery.proposals(self.data), [])
                self.assertEqual(self.held()["approved"], approved)

    def test_other_keys_are_kept_and_a_broken_file_is_left_alone(self):
        path = self.data / "models.json"
        path.write_text('{"mine": 1}')
        discovery.check(self.data, pages(), NOW)
        self.assertEqual(self.held()["mine"], 1)
        path.write_text("{broken")
        self.assertFalse(discovery.check(self.data, pages(), NOW)["ok"])
        self.assertEqual(path.read_text(), "{broken")

    def test_the_plugin_proposes_a_newer_shipped_model(self):
        (self.data / "models.json").write_text(json.dumps({"approved": {"sonnet": "claude-sonnet-1-0"}}))
        [found] = discovery.proposals(self.data)
        self.assertEqual((found["proposed"], found["source"]), (models.shipped()["sonnet"], "plugin"))


class FetchTest(unittest.TestCase):
    def opener(self, body):
        opener = mock.Mock()
        opener.open.return_value = io.BytesIO(body)
        return opener

    def test_the_request_says_nothing_about_anyone(self):
        opener = self.opener(b"text")
        self.assertEqual(discovery.fetch(discovery.PRICING_URL, opener), "text")
        request = opener.open.call_args[0][0]
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(dict(request.header_items()),
                         {"User-agent": "orchestra-model-check", "Accept": "text/markdown"})
        self.assertEqual(opener.open.call_args[1], {"timeout": 10})

    def test_refuses_other_addresses_long_pages_and_timeouts(self):
        with self.assertRaises(discovery.DiscoveryError):
            discovery.fetch("https://example.com/", self.opener(b""))
        with self.assertRaises(discovery.DiscoveryError):
            discovery.fetch(discovery.PRICING_URL, self.opener(b"x" * (discovery.MAX_BYTES + 1)))
        slow = mock.Mock()
        slow.open.side_effect = TimeoutError()
        with self.assertRaises(discovery.DiscoveryError):
            discovery.fetch(discovery.PRICING_URL, slow)

    def test_a_redirect_to_another_host_or_to_http_is_refused(self):
        request = urllib.request.Request(discovery.PRICING_URL)
        for to in ("https://example.com/x", discovery.PRICING_URL.replace("https:", "http:")):
            with self.assertRaises(discovery.DiscoveryError):
                discovery.SameHostRedirect().redirect_request(request, None, 302, "Found", {}, to)


class ScheduleTest(Base):
    def test_due_after_a_week_and_one_session_claims_it(self):
        self.assertTrue(discovery.due(self.data, NOW))
        self.assertTrue(discovery.claim(self.data, NOW))
        self.assertFalse(discovery.claim(self.data, NOW + 60))
        self.assertTrue(discovery.due(self.data, NOW + 60), "the started check has still to run")
        discovery.check(self.data, pages(), NOW + 60)
        self.assertFalse(discovery.due(self.data, NOW + 6 * 86400))
        self.assertTrue(discovery.due(self.data, NOW + 8 * 86400))
        self.assertTrue(discovery.claim(self.data, NOW + 8 * 86400))

    def run_scheduled(self):
        asked = []

        def get(url):
            asked.append(url)
            return pages()(url)
        with mock.patch.object(discovery, "fetch", get), contextlib.redirect_stdout(io.StringIO()):
            code = orchestra.main(["--data", str(self.data), "--project", str(self.data), "models", "check",
                                   "--scheduled"])
        self.assertEqual(code, 0)
        return asked

    def test_scheduled_runs_once_and_not_when_off(self):
        (self.data / "settings.json").write_text('{"models.check_weekly": false}')
        self.assertEqual(self.run_scheduled(), [])
        (self.data / "settings.json").write_text("{}")
        self.assertEqual(self.run_scheduled(), list(discovery.URLS))
        self.assertEqual(self.run_scheduled(), [])

    def test_a_session_start_starts_it_detached_only_for_the_own_hub(self):
        popen = mock.Mock()
        self.assertFalse(discovery.start_if_due(self.data, self.data, popen))
        with mock.patch.object(discovery.pkey, "real_hub", return_value=True):
            self.assertTrue(discovery.start_if_due(self.data, self.data, popen))
            self.assertFalse(discovery.start_if_due(self.data, self.data, popen))
        popen.assert_called_once()
        self.assertEqual(popen.call_args[0][0][-3:], ["models", "check", "--scheduled"])
        self.assertTrue(popen.call_args[1]["start_new_session"])


class PriceTest(Base):
    def call(self, model, speed="standard"):
        tokens = {k: 0 for k in ledger.KINDS}
        tokens["input"] = 1_000_000
        return ledger.Call("main", model, speed, "global", tokens, 0, "", "t:1")

    def test_only_an_approved_found_model_gets_its_price(self):
        discovery.check(self.data, pages(), NOW)
        self.assertFalse(ledger.is_known_model(ledger.load_rates(), NEW))
        self.approve("sonnet", NEW)
        rates = ledger.load_rates()
        self.assertEqual(ledger.price_call(self.call(NEW), rates)["input"], Decimal(3))
        fast = self.call(NEW, "fast")
        self.assertTrue(ledger.is_estimate(fast, rates))
        self.assertGreater(ledger.price_call(fast, rates)["input"], 0)
        self.assertEqual(ledger.cost_of_calls([fast], rates).as_dict()["estimated_calls"], 1)

    def test_an_approved_price_outlives_the_pages_moving_on(self):
        discovery.check(self.data, pages(), NOW)
        self.approve("sonnet", NEW)
        later = [t.replace("Sonnet 9.1", "Sonnet 9.2").replace("sonnet-9-1", "sonnet-9-2")
                 for t in (OVERVIEW, PRICING, CONFIG)]
        discovery.check(self.data, pages(*later), NOW + 1)
        self.assertTrue(ledger.is_known_model(ledger.load_rates(), NEW))

    def test_a_broken_file_changes_nothing(self):
        (self.data / "models.json").write_text("{broken")
        with mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_DATA": ""}):
            shipped = ledger.load_rates()
        self.assertEqual(ledger.load_rates(), shipped)


if __name__ == "__main__":
    unittest.main()
