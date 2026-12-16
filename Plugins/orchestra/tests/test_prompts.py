"""The stage prompts, to the byte: they moved from playbook.py into Foundry's templates (step B1) and must tell the
agents what they did before. `python3 tests/test_prompts.py --write` rewrites the expected text."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import playbook as pb  # noqa: E402

EXPECTED = Path(__file__).resolve().parent / "fixtures" / "prompts.txt"
RULES = {"title": "T", "job": "Do {it} with $x.", "draft": "", "inventory": "", "review": "", "open_questions": "",
         "check_commands": ["make test", "make lint"]}
FULL = dict(RULES, draft="Keep the API.", inventory="List the classes.", review="Look at errors.", open_questions="Why?")


def prompts() -> str:
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        project = root / "project"
        (project / "out").mkdir(parents=True)
        (project / "src.py").write_text("a\nb\n")
        (project / "out" / "a.py").write_text("x\n")
        data = root / "data"
        data.mkdir()

        def add(name, text):
            out.append(f"=== {name}\n{text.replace(str(root), '<tmp>')}\n")

        with mock.patch.object(pb, "changed_files", lambda state: state["changed"]), \
                mock.patch.object(pb, "write_diff", lambda state, d: (str(root / "d.patch"), state["patch"])):
            for full in (False, True):
                rules = FULL if full else RULES
                for kind in ("port", "build"):
                    st = {"kind": kind, "rules": rules, "session": "s", "run_id": "r", "project": str(project),
                          "source": "src.py", "source_abs": str(project / "src.py"), "target": "out",
                          "target_abs": str(project / "out"), "area": ["src.py"], "area_new": ["new.py"] if full else [],
                          "rounds": 1, "max_rounds": 3, "next": {}, "checks": [], "review_history": [],
                          "changed": ["src.py"] if full else [], "patch": "+a\n" if full else "+" * 20000}
                    k = f"{kind}{' full' if full else ''}"
                    add(f"{k} inventory", pb.inventory_prompt(st))
                    brief = pb.build_change_brief(st, "inv\n") if kind == "build" else pb.build_brief(st, "inv\n")
                    add(f"{k} brief", brief)
                    for name in ("inventory", "brief"):
                        (root / name).write_text("the inventory\n" if name == "inventory" else brief)
                    st |= {"inventory_path": str(root / "inventory"), "brief_path": str(root / "brief")}
                    add(f"{k} review, no check", pb.review_prompt(st, data if full else None))
                    add(f"{k} draft", pb.draft_prompt(st, "draft"))
                    st["checks"] = [{"summary": "exit 1: boom", "log": str(root / "log") if full else ""}]
                    st["review_history"] = [{"issues": "1. fix it"}]
                    for mode, source in (("fix", "check"), ("step_up", "check"), ("fix", "review")):
                        st["next"] = {"from": source} if source == "review" else {}
                        add(f"{k} {mode} from {source}", pb.draft_prompt(st, mode))
                    add(f"{k} review", pb.review_prompt(st, data))
    return "".join(out)


class Prompts(unittest.TestCase):
    def test_every_prompt_reads_as_before(self):
        self.maxDiff = None
        self.assertEqual(prompts(), EXPECTED.read_text())


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        EXPECTED.write_text(prompts())
    else:
        unittest.main()
