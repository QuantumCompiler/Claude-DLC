import json
import os
import tempfile
import time
import unittest
from pathlib import Path

import support  # noqa: F401  (puts scripts/ on the path)

from counsel_core import move


class MoveTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name).resolve()
        self.old = self.config / 'plugins' / 'data' / move.OLD
        self.new = self.config / 'plugins' / 'data' / move.NEW
        hub = os.environ.pop('CLAUDE_HUB_DIR')
        self.addCleanup(os.environ.__setitem__, 'CLAUDE_HUB_DIR', hub)

    def put(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value))
        return path

    def run_state(self, run, phase, age=0, **more):
        return self.put(self.old / 'runs' / run / 'state.json', {'phase': phase, 'updated_at': time.time() - age, **more})

    def test_copies_once_leaves_the_old_folder_and_rewrites_paths(self):
        clone = f'{self.old}/clones/a'
        self.run_state('a', 'done', repo_root=clone)
        self.put(self.old / 'repos.json', ['/x', clone])
        self.put(self.old / 'ui' / 'custom.css', 'a{}')
        self.put(self.old / 'app.json', {'port': 1})
        self.put(self.old / 'worktrees' / 'w' / 'f', 'x')
        self.put(self.old / 'server.log', 'x')
        (self.old / 'runs' / 'gone').symlink_to(self.config / 'nowhere')
        self.assertEqual(move.data_dir(self.new), self.new)
        self.assertEqual(json.loads((self.new / 'repos.json').read_text()), ['/x', f'{self.new}/clones/a'])
        self.assertEqual(json.loads((self.new / 'runs/a/state.json').read_text())['repo_root'], f'{self.new}/clones/a')
        self.assertEqual((self.new / 'ui/custom.css').read_text(), 'a{}')
        self.assertFalse((self.new / 'worktrees').exists())
        self.assertFalse((self.new / 'server.log').exists())
        self.assertEqual(json.loads((self.old / 'repos.json').read_text()), ['/x', clone])
        self.assertTrue((self.old / move.TO).is_file() and (self.new / move.FROM).is_file())
        self.put(self.old / 'late.txt', 'x')
        move.data_dir(self.new)
        self.assertFalse((self.new / 'late.txt').exists())

    def test_waits_while_a_review_runs(self):
        self.run_state('a', 'reviewing')
        self.assertEqual(move.data_dir(self.new), self.old)
        self.assertFalse(self.new.exists())
        self.run_state('a', 'reviewing', age=move.STALE + 1)  # abandoned
        self.assertEqual(move.data_dir(self.new), self.new)

    def test_renames_the_hub_entries(self):
        self.put(self.old / 'settings.toml', '')
        entry = self.put(self.config / 'hub/projects/k/counsel-review.json', {'plugin': 'counsel-review', 'n': 1})
        self.put(self.config / 'hub/counsel-review.json', {})
        move.data_dir(self.new)
        self.assertEqual(json.loads((entry.parent / 'foundry.json').read_text()), {'plugin': 'foundry', 'n': 1})
        self.assertFalse(entry.exists())
        self.assertFalse((self.config / 'hub/counsel-review.json').exists())

    def test_other_folders_and_fresh_installs_are_left_alone(self):
        self.assertEqual(move.data_dir(self.new), self.new)  # no old folder
        self.put(self.old / 'settings.toml', '')
        inline = self.config / 'plugins' / 'data' / 'foundry-inline'
        self.assertEqual(move.data_dir(inline), inline)
        self.assertFalse(inline.exists())


if __name__ == '__main__':
    unittest.main()
