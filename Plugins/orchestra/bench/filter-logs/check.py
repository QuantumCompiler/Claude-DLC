#!/usr/bin/env python3
"""Show each log's summary next to what the full log says, for checking by eye and by rule."""
import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from orchestra_core import gate  # noqa: E402

# Independent extraction from the full log, by different patterns from the filter's own.
TRUTH = {
    "ctest": lambda t: re.findall(r"Test +#\d+: (\S+) \.+\s*\*\*\*", t),
    "pytest": lambda t: re.findall(r"^(?:FAILED|ERROR) \S+::(\S+?)(?: - |$)", t, re.M)
                        + re.findall(r"line \d+ in (test_\w+)$", t, re.M),
    "ninja": lambda t: re.findall(r"^FAILED: (?:\[code=\d+\] )?(\S+)", t, re.M),
}
for log in sorted(Path(sys.argv[1]).glob("*.log")):
    text = log.read_text(errors="replace"); code = int(log.with_suffix(".exit").read_text())
    kind = next(k for k in TRUTH if k in log.name)
    s = gate.summarize(text)
    truth = TRUTH[kind](text)
    got = [n.split("::")[-1] for n in s["failing"]]
    missing = [n for n in truth if not any(n in g for g in got)]
    print(f"=== {log.name}: exit {code}, {s['lines']} lines; failing in log: {len(truth)}, in summary: {len(s['failing'])}, missing: {missing}")
    print(gate.format_summary(kind, code, s, str(log)))
    print()
