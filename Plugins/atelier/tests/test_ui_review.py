import json, pathlib, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts' / 'atelier.py'
sys.path.insert(0, str(ROOT / 'scripts'))
import atelier  # noqa: E402

DESIGN = """## Design

- **Screens:** a list of runs.
- **Ink parts:** `Card`, `Table`, `--surface-1`.
- **States:** empty, loading, error, filled.
- **Checked at:** desktop, iPhone Duo both ways, iPhone, light and dark.
"""


def sh(repo, *args):
    subprocess.run(args, cwd=repo, check=True, capture_output=True)


class Repo(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.repo = pathlib.Path(t.name)
        for cmd in (("git", "init", "-q"), ("git", "config", "user.email", "t@t"), ("git", "config", "user.name", "t")):
            sh(self.repo, *cmd)
        (self.repo / "app").mkdir()
        (self.repo / "app" / "a.css").write_text(".a { color: var(--text); }\n")
        (self.repo / "tickets").mkdir()
        (self.repo / "tickets" / "1.md").write_text("---\nnumber: 1\n---\nA ticket.\n\n## Acceptance criteria\n\n- x\n")
        sh(self.repo, "git", "add", "-A")
        sh(self.repo, "git", "commit", "-qm", "base")

    def run_review(self, job="", ticket=None):
        return atelier.review(str(self.repo), "HEAD", job, ticket)

    def levels(self, r):
        return sorted((f["level"], f["title"]) for f in r["findings"])


class GateTests(Repo):
    def test_no_ui_change_passes_with_nothing(self):
        (self.repo / "README.md").write_text("# hi\n")
        r = self.run_review()
        self.assertEqual((r["findings"], r["ui_files"]), ([], []))

    def test_tokens_only_passes(self):
        (self.repo / "app" / "a.css").write_text(".a { color: var(--text); padding: var(--space-2); font-family: var(--font-ui); }\n")
        r = self.run_review(DESIGN)
        self.assertEqual(r["findings"], [])

    def test_raw_colour_and_font_are_medium_and_found_on_the_added_line(self):
        (self.repo / "app" / "a.css").write_text(".a { color: var(--text); }\n.b { color: #ff00aa; font-family: Arial; }\n.c { background: rgb(1,2,3); }\n")
        r = self.run_review(DESIGN)
        self.assertEqual(self.levels(r), [("medium", "raw colour"), ("medium", "raw colour"), ("medium", "raw font")])
        self.assertEqual(r["findings"][0]["start_line"], 2)

    def test_ink_font_tokens_pass_in_css_jsx_and_inline_style(self):
        for name in ("ui", "mono"):
            v = f"var(--ink-font-{name})"
            for line in (f"a {{ font-family: {v}; }}", f"a {{ font-family:{v}}}", f"  font-family: {v} !important;",
                         f"const s = {{ fontFamily: '{v}' }};", f'  fontFamily: "{v}",', f"  fontFamily: `{v}`,",
                         f'<p style="font-family: {v}">x</p>', f"<p style='font-family: {v}; color: var(--text)'>x</p>"):
                self.assertFalse(atelier.raw_font_family(line), line)

    def test_anything_but_an_exact_ink_font_token_is_still_a_raw_font(self):
        v = "var(--ink-font-mono)"
        values = ["var(--ink-font-mono, Arial)", "var(--ink-font-mono,)", "var(--ink-font-ui, var(--ink-font-mono))",
                  "var(--ink-font-serif)", "var(--ink-font-mono-x)", "var(--ink-font-)", "var(--ink-font-MONO)",
                  "var(--Ink-font-mono)", "VAR(--ink-font-mono)", "var(--ink-fontmono)", "var(--xink-font-mono)",
                  "var(--ink-font-mono )x", f"{v}, Arial", f"Arial, {v}", f"{v} Arial", f"{v},", f"x{v}",
                  "'var(--ink-font-mono)\"", "Arial", "--ink-font-mono"]
        lines = [f"a {{ font-family: {x}; }}" for x in values]
        lines += [f"a {{ font-family: {v}", f"a {{ font-family: {v},", f"a {{ font-family: {v}\"Arial\"; }}",
                  "const s = { fontFamily: 'var(--ink-font-mono, Arial)' };", f"const s = {{ fontFamily: '{v}' + x }};",
                  f"const s = {{ fontFamily: '{v}, Arial' }};", '<p style="font-family: var(--ink-font-mono), Arial">x</p>',
                  f"a {{ font-family: {v}; }} b {{ font-family: Arial; }}"]
        for line in lines:
            self.assertTrue(atelier.raw_font_family(line), line)

    def test_the_accepted_font_tokens_are_the_ones_ink_defines(self):
        tokens = ROOT.parent.parent / "Ink" / "tokens" / "tokens.json"
        if not tokens.is_file():
            self.skipTest("Ink is not beside this plugin")
        names = {k for k in json.loads(tokens.read_text())["base"] if k.startswith("font-")}
        for name in names:
            self.assertFalse(atelier.raw_font_family(f"a {{ font-family: var(--ink-{name}); }}"), name)
        self.assertEqual(names, {"font-ui", "font-mono"})

    def test_remote_asset_is_critical(self):
        (self.repo / "app" / "a.css").write_text("@import url('https://fonts.example.com/x.css');\n")
        self.assertEqual(self.levels(self.run_review(DESIGN)), [("critical", "remote asset")])

    def test_low_ones_only_warn(self):
        (self.repo / "app" / "a.css").write_text(".a { font-size: 13px; padding: 12px; color: var(--text) !important; }\n")
        r = self.run_review(DESIGN)
        self.assertEqual({f["level"] for f in r["findings"]}, {"low"})
        self.assertEqual(r["counts"], {"critical": 0, "medium": 0, "low": 3})

    def test_untracked_ui_files_are_read_whole_and_vendor_and_tokens_are_skipped(self):
        (self.repo / "app" / "new.tsx").write_text("const s = { color: '#abc' }; // rgb(0,0,0)\n")
        (self.repo / "vendor").mkdir()
        (self.repo / "vendor" / "x.css").write_text("a { color: #fff }\n")
        (self.repo / "Ink" / "tokens").mkdir(parents=True)
        (self.repo / "Ink" / "tokens" / "tokens.css").write_text(":root { --a: #fff; }\n")
        r = self.run_review(DESIGN)
        self.assertEqual(r["ui_files"], ["app/new.tsx"])

    def test_design_is_read_from_the_ticket_and_missing_one_only_warns(self):
        (self.repo / "app" / "a.css").write_text(".a { color: var(--text); margin: var(--space-1); }\n")
        none = self.run_review("", "tickets/1.md")
        self.assertEqual(self.levels(none), [("low", "no design to check against")])
        (self.repo / "tickets" / "1.md").write_text("A ticket.\n\n" + DESIGN)
        self.assertEqual(self.run_review("", "tickets/1.md")["findings"], [])
        (self.repo / "tickets" / "1.md").write_text("A ticket.\n\n## Design\n\n- **Screens:** one.\n")
        self.assertEqual(self.levels(self.run_review("", "tickets/1.md")), [("medium", "the design is incomplete")])


class StepTests(Repo):
    def test_pack_step_reads_stdin_and_prints_a_result(self):
        (self.repo / "app" / "a.css").write_text(".a { color: #fff; }\n")
        out = subprocess.run([sys.executable, str(SCRIPT), "ui-review"], input=json.dumps({"input": {"repo": str(self.repo), "base": "HEAD", "job": DESIGN}}),
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        res = json.loads(out.stdout)["result"]
        self.assertEqual([f["level"] for f in res["findings"]], ["medium"])

    def test_pack_step_without_a_repo_fails_so_it_is_never_a_pass(self):
        out = subprocess.run([sys.executable, str(SCRIPT), "ui-review"], input="{}", capture_output=True, text=True)
        self.assertNotEqual(out.returncode, 0)


class DesignCheckTests(Repo):
    def run_check(self):
        return subprocess.run([sys.executable, str(SCRIPT), "design-check", "--repo", str(self.repo)], capture_output=True, text=True)

    def test_a_complete_section_passes(self):
        (self.repo / "tickets" / "1.md").write_text((self.repo / "tickets" / "1.md").read_text() + "\n" + DESIGN)
        r = self.run_check()
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_missing_labels_and_other_changes_fail(self):
        (self.repo / "tickets" / "1.md").write_text("---\nnumber: 1\n---\nChanged.\n\n## Design\n\n- **Screens:** x\n")
        r = self.run_check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("no `ink parts` item", r.stdout)
        self.assertIn("outside `## Design`", r.stdout)

    def test_nothing_changed_fails(self):
        self.assertEqual(self.run_check().returncode, 1)


if __name__ == '__main__':
    unittest.main()
