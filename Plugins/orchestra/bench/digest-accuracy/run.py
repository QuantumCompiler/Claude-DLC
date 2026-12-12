#!/usr/bin/env python3
"""Twenty file/question pairs through the Digest reader (as the session's agent), scored automatically.

Usage: run.py <bench-copy> <out-dir> [--agent orchestra:orchestra-digest]
Right = every expected term appears in ANSWER (case-insensitive).
Evidence = a cited LINES range overlaps the evidence range. Misses are printed in full for review.
"""
import json, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from orchestra_core import digest as dg  # noqa: E402

bench, out = Path(sys.argv[1]), Path(sys.argv[2])
agent = sys.argv[sys.argv.index("--agent") + 1] if "--agent" in sys.argv else "orchestra:orchestra-digest"
out.mkdir(parents=True, exist_ok=True)
pairs = json.loads((Path(__file__).parent / "pairs.json").read_text())


def ranges(text):
    return [(int(a), int(b or a)) for a, b in re.findall(r"(\d+)\s*(?:-|–|to)?\s*(\d+)?", text)]


def one(p):
    prompt = f"FILE: {p['file']}\nQUESTION: {p['question']}"
    r = subprocess.run(["claude", "-p", prompt, "--agent", agent, "--output-format", "json"],
                       cwd=bench, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600)
    (out / f"{p['id']:02d}.json").write_text(r.stdout)
    d = json.loads(r.stdout)
    a = dg.parse_answer(d.get("result", ""))
    res = {"id": p["id"], "session": d.get("session_id"), "models": list(d.get("modelUsage", {})),
           "shape_ok": a is not None, "right": False, "evidence": False, "confidence": None, "raw": d.get("result", "")}
    if a:
        res["right"] = all(t.lower() in a["answer"].lower() for t in p["expect"])
        lo, hi = p["evidence"]
        res["evidence"] = any(x <= hi + 2 and y >= lo - 2 for x, y in ranges(a["lines"]))
        res["confidence"] = a["confidence"]
    return res


with ThreadPoolExecutor(4) as ex:
    results = list(ex.map(one, pairs))
(out / "results.json").write_text(json.dumps(results, indent=1))
right = sum(r["right"] for r in results); ev = sum(r["right"] and r["evidence"] for r in results)
print(f"right: {right}/20   right with cited lines holding the evidence: {ev}/20   models: {sorted({m for r in results for m in r['models']})}")
for r in results:
    if not (r["right"] and r["evidence"]):
        print(f"\n--- miss #{r['id']} (shape_ok={r['shape_ok']} right={r['right']} evidence={r['evidence']} conf={r['confidence']})\n{r['raw'][:900]}")
