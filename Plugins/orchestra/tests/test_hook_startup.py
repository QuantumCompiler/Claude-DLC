"""hook.py imports only what a hook's handler touches."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"

RUNNER = """
import json, sys
sys.path.insert(0, {scripts!r})
sys.argv = ["hook.py", "pre-read"]
import hook
hook.main()
names = ["orchestra_core.gates", "orchestra_core.playbook", "orchestra_core.packs"]
sys.stderr.write(json.dumps({{n: n in sys.modules for n in names}}))
"""


class HookStartupTest(unittest.TestCase):
    def test_pre_read_skips_unneeded_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, CLAUDE_PLUGIN_DATA=tmp)
            env.pop("ORCHESTRA_HOOK_TIMING", None)
            payload = {"cwd": tmp, "session_id": "s", "tool_input": {"file_path": str(Path(tmp) / "missing.txt")}}
            proc = subprocess.run(
                [sys.executable, "-c", RUNNER.format(scripts=str(SCRIPTS))],
                input=json.dumps(payload), capture_output=True, text=True, env=env, cwd=tmp, timeout=60,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            loaded = json.loads(proc.stderr.strip().splitlines()[-1])
            for name, present in loaded.items():
                self.assertFalse(present, f"{name} was imported by pre-read")


if __name__ == "__main__":
    unittest.main()
