import pathlib, re, subprocess, sys, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILLS = ROOT / 'skills'
ATLAS = ROOT / 'scripts' / 'atlas.py'
LINK = re.compile(r'\[[^\]]*\]\(([^)\s]+)\)')
COMMAND = re.compile(r'atlas\.py"?\s+([a-z][a-z-]*)(?:\s+([a-z][a-z-]*))?')


def front_matter(path):
    m = re.match(r'---\n(.*?)\n---\n', path.read_text(encoding='utf-8'), re.S)
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        k, _, v = line.partition(':')
        out[k.strip()] = v.strip()
    return out


def skill_files():
    return sorted(SKILLS.rglob('*.md'))


class FrontMatterTests(unittest.TestCase):
    def test_each_skill_is_named_for_its_folder_and_described(self):
        for d in sorted(p for p in SKILLS.iterdir() if p.is_dir()):
            fm = front_matter(d / 'SKILL.md')
            self.assertEqual(fm.get('name'), d.name)
            self.assertTrue(fm.get('description'), d.name)

    def test_exactly_create_info_and_run_are_visible(self):
        visible = {d.name for d in SKILLS.iterdir() if d.is_dir() and front_matter(d / 'SKILL.md').get('user-invocable') != 'false'}
        self.assertEqual(visible, {'create', 'info', 'run'})

    def test_backlog_is_hidden(self):
        self.assertEqual(front_matter(SKILLS / 'backlog' / 'SKILL.md').get('user-invocable'), 'false')


class LinkTests(unittest.TestCase):
    def test_every_relative_link_resolves(self):
        for f in skill_files():
            for target in LINK.findall(f.read_text(encoding='utf-8')):
                if re.match(r'[a-z][a-z0-9+.-]*:', target) or target.startswith('#'):
                    continue
                self.assertTrue((f.parent / target.split('#')[0]).resolve().exists(), f'{f}: {target}')

    def test_nothing_depends_on_the_old_skill(self):
        for f in skill_files() + sorted((ROOT / 'references').glob('*.md')):
            text = f.read_text(encoding='utf-8')
            for old in ('Skills/', 'create-project-atlas', 'assets/atlas/'):
                self.assertNotIn(old, text, f'{f} names {old}')


class CommandTests(unittest.TestCase):
    def test_every_atlas_command_a_skill_names_is_one_atlas_accepts(self):
        seen = set()
        for f in skill_files():
            for sub, action in COMMAND.findall(f.read_text(encoding='utf-8')):
                seen.add((sub, action if sub == 'queue' and action in ('next', 'init', 'new', 'priorities', 'apply-priorities') else ''))
        self.assertTrue({s for s, _ in seen} >= {'gate', 'plan', 'published', 'status', 'build', 'serve', 'queue', 'check'})
        for sub, action in sorted(seen):
            cmd = [sys.executable, str(ATLAS), sub] + ([action] if action else []) + ['--help']
            r = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f'atlas.py {sub} {action}: {r.stderr.strip()}')


if __name__ == '__main__':
    unittest.main()
