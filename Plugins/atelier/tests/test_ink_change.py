"""`atelier:ink-change`: the script that decides from the diff what needs approval, and the flow around it.

Real git repositories in temporary folders. No model: the flow's implementation steps are finished by a fake drive
function, and the project's routines are small stand-ins."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent.parent
SCRIPT = ROOT / 'scripts' / 'ink_change.py'
sys.path.insert(0, str(ROOT.parent / 'orchestra' / 'scripts'))
sys.path.insert(0, str(ROOT / 'scripts'))

import ink_change  # noqa: E402

TOKENS = {'$description': 'x', 'base': {'space-1': '4px'}, 'light': {'accent': '#111111'},
          'dark': {'accent': '#222222'}}
INDEX = "export { Button, type ButtonProps } from './components/Button'\n"
BUTTON = """export type ButtonProps = {
  variant?: 'primary' | 'quiet'
}

export function Button({ variant = 'quiet' }: ButtonProps) {
  return <button className={variant}>Don't</button>
}
"""
BUTTON_PATH = 'Ink/react/src/components/Button.tsx'
PROPOSAL = 'docs/design/ink-proposals/tone.md'

# the shape of the first real run's false alarm: `Block` is used only inside the module, `Level` shares its name with
# an export of another module
MARKDOWN_PATH = 'Ink/react/src/components/Markdown.tsx'
MARKDOWN = """type Block =
  | { t: 'p'; text: string }
  | { t: 'ul'; items: string[] }

type Level = { indent: number }

function blocks(text: string): Block[] {
  return [{ t: 'p', text }]
}

export function Markdown({ text }: { text: string }) {
  return <div>{blocks(text).length}</div>
}
"""
MARKDOWN_FIXED = (MARKDOWN.replace('items: string[]', 'items: Item[]').replace('indent: number', 'indent: number; last: number')
                  .replace('type Level', 'type Item = { text: string }\n\ntype Level'))
MARKDOWN_FILES = {
    MARKDOWN_PATH: MARKDOWN,
    'Ink/react/src/components/Badge.tsx': "export type Level = 'low' | 'high'\n",
    'Ink/react/src/index.ts': (INDEX + "export { Markdown } from './components/Markdown'\n"
                               "export { type Level } from './components/Badge'\n"),
}

ROUTINES = {
    'ink-version': '''kind = "flow"
[[step]]
id = "version"
check = ["python3 -c \\"import pathlib,sys; pathlib.Path('Ink/package.json').write_text(sys.argv[1])\\" {breaking}"]
''',
    'ink-carriers': '''kind = "flow"
[[step]]
id = "x"
run = "ink-sync-x"
input = { change = "{summary}" }
''',
    'ink-sync-x': 'description = "Made up."\ncheck = ["true"]\nfiles = ["Plugins/x/CHANGELOG.md"]\n',
}


def git(repo, *args):
    subprocess.run(['git', '-c', 'user.email=t@example.invalid', '-c', 'user.name=t', *args], cwd=repo, check=True,
                   capture_output=True)


def write(repo, path, text):
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


# the shape of Ink's Icon: the exported names are the keys of an object the module does not export
ICON_PATH = 'Ink/react/src/components/Icon.tsx'
ICON = """const PATHS = {
  search: 'M11 11l3.5 3.5M12.5 7a5.5 5.5 0 11-11 0z',
  close: 'M4 4l8 8M12 4l-8 8',
} as const

export type IconName = keyof typeof PATHS

export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  return (
    <svg width={size}>
      <path d={PATHS[name]} />
    </svg>
  )
}
"""
ICON_FILES = {ICON_PATH: ICON,
              'Ink/react/src/index.ts': INDEX + "export { Icon, type IconName } from './components/Icon'\n"}


class InkRepo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = pathlib.Path(tmp.name).resolve()
        self.repo = self.base / 'repo'
        self.repo.mkdir()
        files = {
            'Ink/tokens/tokens.json': json.dumps(TOKENS),
            'Ink/react/src/index.ts': INDEX,
            BUTTON_PATH: BUTTON,
            'Ink/gallery/src/Page.tsx': 'export const page = 1\n',
            'Ink/README.md': '# Ink\n',
            'Ink/package.json': '{"version": "1.0.0"}\n',
            'Plugins/x/app/src/App.tsx': "import { Button } from '@ink/react'\nconst c = 'var(--ink-accent)'\n",
            'Plugins/x/CHANGELOG.md': '# Changelog\n',
            'job.md': '# A tone\n\nAdd a second accent.\n',
            **{f'.claude/orchestra/routines/{n}.toml': text for n, text in ROUTINES.items()},
        }
        for path, text in files.items():
            write(self.repo, path, text)
        git(self.repo, 'init', '-q')
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-qm', 'init')
        git(self.repo, 'update-ref', 'refs/remotes/origin/main', 'HEAD')

    def on_main(self, files):
        for path, text in files.items():
            write(self.repo, path, text)
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-qm', 'more')
        git(self.repo, 'update-ref', 'refs/remotes/origin/main', 'HEAD')

    def tokens(self, **changes):
        data = json.loads(json.dumps(TOKENS))
        for section, values in changes.items():
            data[section].update(values)
        write(self.repo, 'Ink/tokens/tokens.json', json.dumps(data))


class ScriptTests(InkRepo):
    def run_script(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.repo, capture_output=True, text=True,
                              timeout=120)

    def items(self, *args):
        done = self.run_script('items', *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        listed = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertLessEqual(len(listed), 1)
        return listed[0] if listed else ''

    def breaking(self):
        done = self.run_script('breaking')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(done.stdout, ('yes', 'no'))  # exactly, with no newline
        return done.stdout

    def fails(self, said, *args):
        done = self.run_script(*(args or ('items',)))
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertEqual(done.stdout, '')
        self.assertIn(said, done.stderr)

    def test_a_new_token_is_listed_also_once_committed(self):
        self.tokens(light={'accent-2': '#333333'}, dark={'accent-2': '#444444'})
        self.assertIn('new token --ink-accent-2', self.items())
        self.assertEqual(self.breaking(), 'no')
        git(self.repo, 'commit', '-qam', 'more')
        self.assertIn('new token --ink-accent-2', self.items())

    def test_a_changed_value_is_listed(self):
        self.tokens(dark={'accent': '#999999'})
        self.assertIn('--ink-accent (dark) changes from #222222 to #999999', self.items())
        self.assertEqual(self.breaking(), 'no')

    def test_a_removed_token_names_its_users(self):
        write(self.repo, 'Ink/tokens/tokens.json', json.dumps({**TOKENS, 'light': {}, 'dark': {}}))
        item = self.items()
        self.assertIn('removed token --ink-accent, with no alias', item)
        self.assertIn('Plugins/x/app/src/App.tsx:2', item)
        self.assertEqual(self.breaking(), 'yes')

    def test_a_brand_value_is_listed(self):
        write(self.repo, 'Ink/brands/work.json', json.dumps({'light': {'accent': '#abcdef'}}))
        self.assertIn('brand work: light.accent', self.items())

    def test_a_new_export_in_an_untracked_file_is_listed(self):
        write(self.repo, 'Ink/react/src/components/Card.tsx', 'export function Card() {\n  return null\n}\n')
        write(self.repo, 'Ink/react/src/index.ts', INDEX + "export { Card } from './components/Card'\n")
        self.assertIn('new export Card', self.items())
        self.assertEqual(self.breaking(), 'no')

    def test_a_removed_export_names_its_users(self):
        write(self.repo, 'Ink/react/src/index.ts', "export { type ButtonProps } from './components/Button'\n")
        item = self.items()
        self.assertIn('removed export Button, with no alias', item)
        self.assertIn('Plugins/x/app/src/App.tsx:1', item)
        self.assertEqual(self.breaking(), 'yes')

    def test_a_changed_prop_breaks_and_an_added_optional_one_only_asks(self):
        write(self.repo, BUTTON_PATH, BUTTON.replace("'primary' | 'quiet'", "'primary'"))
        self.assertIn('props or signature of ButtonProps changed', self.items())
        self.assertEqual(self.breaking(), 'yes')
        write(self.repo, BUTTON_PATH, BUTTON.replace("'quiet'\n}", "'quiet'\n  busy?: boolean\n}")
              .replace("{ variant = 'quiet' }", "{ variant = 'quiet', busy }"))
        self.assertIn('ButtonProps', self.items())
        self.assertEqual(self.breaking(), 'no')

    def test_a_changed_default_breaks(self):
        write(self.repo, BUTTON_PATH, BUTTON.replace("variant = 'quiet'", "variant = 'primary'"))
        self.assertIn('props or signature of Button changed', self.items())
        self.assertEqual(self.breaking(), 'yes')

    def test_a_gallery_only_change_and_a_bug_fix_list_nothing(self):
        write(self.repo, 'Ink/gallery/src/Page.tsx', 'export const page = 2\n')
        self.assertEqual(self.items(), '')
        write(self.repo, BUTTON_PATH, BUTTON.replace('className={variant}', 'type="button" className={variant}'))
        self.assertEqual(self.items(), '')
        self.assertEqual(self.breaking(), 'no')

    def test_a_type_used_only_inside_a_module_lists_nothing(self):
        self.on_main(MARKDOWN_FILES)
        write(self.repo, MARKDOWN_PATH, MARKDOWN_FIXED)
        self.assertEqual(self.items(), '')
        self.assertEqual(self.breaking(), 'no')

    def test_an_unexported_props_type_still_stops(self):
        path = 'Ink/react/src/components/Tag.tsx'
        tag = ("type Tone = 'info' | 'warn'\ntype TagProps = { tone: Tone }\n\n"
               "export function Tag({ tone }: TagProps) {\n  return <b>{tone}</b>\n}\n")
        self.on_main({path: tag, 'Ink/react/src/index.ts': INDEX + "export { Tag } from './components/Tag'\n"})
        write(self.repo, path, tag.replace("'info' | 'warn'", "'info'"))
        self.assertIn('props or signature of Tone changed', self.items())
        self.assertEqual(self.breaking(), 'yes')

    def test_a_props_type_renamed_on_import_still_stops(self):
        tone = "export type Tone = 'info' | 'warn'\n"
        self.on_main({
            'Ink/react/src/tone.ts': tone,
            'Ink/react/src/components/Chip.tsx': ("import { type Tone as Kind } from '../tone'\n\n"
                                                  "export function Chip({ tone }: { tone: Kind }) {\n"
                                                  "  return <b>{tone}</b>\n}\n"),
            'Ink/react/src/index.ts': INDEX + "export { Chip } from './components/Chip'\n",
        })
        write(self.repo, 'Ink/react/src/tone.ts', tone.replace(" | 'warn'", ''))
        self.assertIn('props or signature of Tone changed', self.items())
        self.assertEqual(self.breaking(), 'yes')

    def test_an_unwritten_return_type_counts_its_files_types(self):
        util = ("type Out = { a: string }\n\nexport function make(x: string) {\n  const o: Out = { a: x }\n"
                "  return o\n}\n")
        self.on_main({'Ink/react/src/util.ts': util,
                      'Ink/react/src/index.ts': INDEX + "export { make } from './util'\n"})
        write(self.repo, 'Ink/react/src/util.ts', util.replace('a: string', 'a: number'))
        self.assertIn('props or signature of Out changed', self.items())

    def test_a_rename_that_keeps_the_old_name_is_not_breaking(self):
        write(self.repo, 'Ink/react/src/index.ts',
              "export { Button, Button as PushButton, type ButtonProps } from './components/Button'\n")
        self.assertIn('new export PushButton', self.items())
        self.assertEqual(self.breaking(), 'no')

    def icons(self, old, new):
        self.on_main(ICON_FILES)
        self.assertIn(old, ICON)
        write(self.repo, ICON_PATH, ICON.replace(old, new))

    def test_an_added_icon_asks_and_is_not_breaking(self):
        self.icons("} as const", "  plus: 'M8 3v10M3 8h10',\n} as const")
        self.assertEqual(self.items(), "Ink changes:\n- new value 'plus' of IconName")
        self.assertEqual(self.breaking(), 'no')

    def test_a_removed_icon_asks_and_is_breaking(self):
        self.icons("  close: 'M4 4l8 8M12 4l-8 8',\n", '')
        self.assertEqual(self.items(), "Ink changes:\n- removed value 'close' of IconName, with no alias")
        self.assertEqual(self.breaking(), 'yes')

    def test_a_renamed_icon_is_one_removed_and_one_new(self):
        self.icons('close:', 'dismiss:')
        item = self.items()
        self.assertIn("new value 'dismiss' of IconName", item)
        self.assertIn("removed value 'close' of IconName", item)
        self.assertEqual(self.breaking(), 'yes')

    def test_a_redrawn_icon_asks_nothing(self):
        self.icons('M4 4l8 8M12 4l-8 8', 'M3 3l10 10')
        self.assertEqual(self.items(), '')
        self.assertEqual(self.breaking(), 'no')

    def test_icon_names_that_cannot_be_read_fail(self):
        self.on_main(ICON_FILES)
        for member in ('...MORE,', "[EXTRA]: 'M0 0',"):
            write(self.repo, ICON_PATH, ICON.replace("} as const", f"  {member}\n}} as const"))
            self.fails('cannot be read for certain')

    def test_what_cannot_be_told_fails(self):
        write(self.repo, 'Ink/tokens/tokens.json', '{"base": ')
        self.fails('is not valid JSON')
        self.tokens()
        write(self.repo, 'Ink/react/src/index.ts', "export * from './components/Button'\n")
        self.fails('not understood')
        (self.repo / 'Ink/react/src/index.ts').write_bytes(b'\xff\xfe')
        self.fails('could not be read')

    def test_no_merge_base_fails(self):
        self.tokens(light={'accent': '#000000'})
        git(self.repo, 'update-ref', '-d', 'refs/remotes/origin/main')
        self.fails('git merge-base failed')

    def test_no_change_a_stop_and_a_package_file_fail(self):
        self.fails('nothing under Ink')
        self.tokens(light={'accent': '#000000'})
        write(self.repo, PROPOSAL, '## Need\nx\n\n## Stopped\nThe prop `variant` cannot keep its meaning.\n')
        self.fails('cannot keep its meaning', 'items', '--proposal', PROPOSAL)
        write(self.repo, 'Ink/react/package.json', '{}')
        self.fails('plumbing')

    def test_confirm_fails_on_more_than_was_approved(self):
        self.tokens(light={'accent': '#000000'})
        approved = self.items()
        self.assertEqual(self.run_script('confirm', '--approved', approved).returncode, 0)
        self.tokens(light={'accent': '#000000'}, base={'space-2': '8px'})
        self.fails('new token --ink-space-2', 'confirm', '--approved', approved)
        self.fails('new token --ink-space-2', 'confirm', '--approved')

    def test_start_takes_only_the_design_layers(self):
        done = self.run_script('start', '--name', 'tone', '--files', 'Ink/tokens/tokens.json,Ink/react/src')
        self.assertEqual((done.returncode, done.stdout), (0, PROPOSAL), done.stderr)
        self.fails('missing or empty', 'proposal-check')
        for outside in ('Ink/server/x.py', 'Ink/package.json', 'Ink/react/package.json', 'Plugins/x/app/src/App.tsx',
                        'Ink/tokens/../server/x.py', 'Ink'):
            self.fails('not in Ink', 'start', '--name', 'tone', '--files', outside)

    def test_only_yes_approves(self):
        self.assertEqual(self.run_script('approved', '--answer', 'Yes').returncode, 0)
        for answer in ('nope', 'wait', ''):
            self.fails('not approved', 'approved', '--answer', answer)


@unittest.skipUnless((REPO / 'Ink' / 'react' / 'src' / 'index.ts').is_file(), 'Ink is not here')
class RealInkTests(unittest.TestCase):
    def test_every_source_file_of_ink_can_be_read(self):
        index = (REPO / ink_change.INDEX).read_text()
        public = set(ink_change.exports(index))
        self.assertIn('Button', public)
        seen = set()
        for path in sorted((REPO / 'Ink' / 'react' / 'src').rglob('*.ts*')):
            seen |= set(ink_change.declarations(path.read_text(), str(path), public))
        self.assertLessEqual({'Button', 'ButtonProps', 'DataTable', 'DataColumn', 'formatUsd', 'useTheme'}, seen)

    def test_the_names_of_inks_icons_are_read(self):
        sources = {p.relative_to(REPO).as_posix(): p.read_text() for p in (REPO / 'Ink' / 'react' / 'src').rglob('*.ts*')}
        sources = {p: t for p, t in sources.items() if p == ink_change.INDEX or ink_change.is_source(p)}
        decls, found = ink_change.reachable(sources, ink_change.exports(sources[ink_change.INDEX]))
        names = ink_change.key_names(sources, decls, found)
        self.assertLessEqual({'search', 'close', 'check', 'clip'}, names['IconName'])

    def test_markdowns_internal_types_are_not_part_of_what_ink_exports(self):
        sources = {p.relative_to(REPO).as_posix(): p.read_text() for p in (REPO / 'Ink' / 'react' / 'src').rglob('*.ts*')}
        sources = {p: t for p, t in sources.items() if p == ink_change.INDEX or ink_change.is_source(p)}
        _, found = ink_change.reachable(sources, ink_change.exports(sources[ink_change.INDEX]))
        markdown = 'Ink/react/src/components/Markdown.tsx'
        self.assertIn((markdown, 'Markdown'), found)
        self.assertNotIn((markdown, 'Block'), found)
        self.assertLessEqual({'ButtonProps', 'IconName', 'DataColumn'}, {name for _, name in found})


class FlowTests(InkRepo):
    def setUp(self):
        super().setUp()
        from orchestra_core import flows, playbook, settings
        self.flows, self.pb = flows, playbook
        data = self.base / 'data'
        data.mkdir()
        (data / 'settings.json').write_text(json.dumps({'personas.enabled': ['atelier']}))
        self.data = data
        self.settings = settings.load_defaults()
        self.ran = []
        for patch in (mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(self.base / 'config'),
                                                   'CLAUDE_HUB_DIR': str(self.base / 'hub'),
                                                   'CLAUDE_PLUGIN_DATA': str(data)}),
                      # the fake finishes no stage, so the run's own verdict and report are stood in for
                      mock.patch.object(playbook, 'passed', return_value=True),
                      mock.patch.object(flows._Run, 'build_report', lambda *a: None)):
            patch.start()
            self.addCleanup(patch.stop)

    def drive(self, build):
        def fake(data_dir, session, run_id, review_model):
            name = self.pb.load(data_dir, session)['routine']['name']
            self.ran.append(name)
            if name == 'atelier:ink':
                build()
            elif name == 'ink-sync-x':
                write(self.repo, 'Plugins/x/CHANGELOG.md', '# Changelog\n\n## 1.0.1\n')
        return fake

    def go(self, run_id, build):
        return self.flows.execute(self.data, run_id, self.settings, drive_fn=self.drive(build),
                                  price_fn=lambda headless: (Decimal(0), []))

    def start(self, build):
        inputs = {'name': 'tone', 'job': 'job.md', 'files': 'Ink/tokens/tokens.json', 'summary': 'A new tone.'}
        run_id = self.flows.create(self.data, self.repo, 'sess', 'atelier:ink-change', inputs, self.settings)['run_id']
        return run_id, self.go(run_id, build)

    def answer(self, run_id, text):
        with mock.patch.object(self.flows, 'launch'):
            return self.flows.resume(self.data, run_id, text)

    def node(self, state, path):
        return self.flows.find(state['tree'], path)

    def new_token(self):
        self.tokens(light={'accent-2': '#333333'}, dark={'accent-2': '#444444'})

    def test_it_asks_and_yes_goes_on_to_the_version_and_the_carriers(self):
        run_id, state = self.start(self.new_token)
        self.assertEqual(state['status'], 'paused', self.flows.report_text(state))
        self.assertIn('new token --ink-accent-2', state['question']['text'])
        self.assertEqual((self.repo / 'Ink/package.json').read_text(), '{"version": "1.0.0"}\n')
        self.answer(run_id, 'yes')
        state = self.go(run_id, self.new_token)
        self.assertEqual(state['status'], 'pass', self.flows.report_text(state))
        # both of the project's routines wrote outside what atelier owns
        self.assertEqual((self.repo / 'Ink/package.json').read_text(), 'no')
        self.assertIn('1.0.1', (self.repo / 'Plugins/x/CHANGELOG.md').read_text())
        self.assertEqual(self.ran, ['atelier:ink-propose', 'atelier:ink', 'ink-sync-x'])

    def test_no_ends_the_flow(self):
        run_id, _ = self.start(self.new_token)
        self.assertEqual(self.answer(run_id, 'no')['status'], 'stopped')
        self.assertNotIn('ink-sync-x', self.ran)

    def test_another_answer_is_not_a_yes(self):
        run_id, _ = self.start(self.new_token)
        self.answer(run_id, 'not yet')
        state = self.go(run_id, self.new_token)
        self.assertEqual(state['status'], 'fail')
        self.assertNotIn('ink-sync-x', self.ran)

    def test_a_gallery_only_change_goes_through(self):
        _, state = self.start(lambda: write(self.repo, 'Ink/gallery/src/Page.tsx', 'export const page = 2\n'))
        self.assertEqual(state['status'], 'pass', self.flows.report_text(state))
        self.assertIsNone(state['question'])
        self.assertIn('ink-sync-x', self.ran)

    def test_a_bug_fix_goes_through_without_asking(self):
        self.on_main(MARKDOWN_FILES)
        _, state = self.start(lambda: write(self.repo, MARKDOWN_PATH, MARKDOWN_FIXED))
        self.assertEqual(state['status'], 'pass', self.flows.report_text(state))
        self.assertIsNone(state['question'])
        self.assertEqual((self.repo / 'Ink/package.json').read_text(), 'no')  # not marked breaking
        self.assertIn('ink-sync-x', self.ran)

    def test_a_breaking_change_stops_before_the_version_step(self):
        _, state = self.start(lambda: write(self.repo, BUTTON_PATH, BUTTON.replace("'primary' | 'quiet'", "'primary'")))
        self.assertEqual(state['status'], 'paused', self.flows.report_text(state))
        self.assertIn('props or signature of ButtonProps changed', state['question']['text'])
        self.assertEqual((self.repo / 'Ink/package.json').read_text(), '{"version": "1.0.0"}\n')
        self.assertNotIn('ink-sync-x', self.ran)

    def test_a_build_that_changes_a_plugins_app_fails_the_run(self):
        def build():
            self.new_token()
            write(self.repo, 'Plugins/x/app/src/App.tsx', 'export const changed = 1\n')

        _, state = self.start(build)
        self.assertEqual(state['status'], 'fail')
        node = self.node(state, 'build')
        self.assertEqual((node['status'], node['owns']['outside']), ('fail', ['Plugins/x/app/src/App.tsx']))
        self.assertNotIn('ink-sync-x', self.ran)

    def test_a_writer_that_stopped_fails_the_run(self):
        def stop():
            with open(self.repo / PROPOSAL, 'a') as out:
                out.write('\n## Stopped\nNo alias is possible for `variant`.\n')

        _, state = self.start(stop)
        self.assertEqual(state['status'], 'fail')
        self.assertIn('No alias is possible', self.node(state, 'decide')['note'])
        self.assertNotIn('ink-sync-x', self.ran)

    def test_a_build_that_changes_the_plumbing_fails_the_run(self):
        def build():
            self.new_token()
            write(self.repo, 'Ink/server/x.py', 'x = 1\n')

        self.settings['personas.owns_mode'] = 'off'  # the flow requires the check whatever the setting says
        _, state = self.start(build)
        self.assertEqual(state['status'], 'fail')
        node = self.node(state, 'build')
        self.assertEqual((node['status'], node['owns']['outside']), ('fail', ['Ink/server/x.py']))
        self.assertNotIn('ink-sync-x', self.ran)


class RoutineTests(unittest.TestCase):
    def test_the_flow_requires_owns_and_leaves_the_review_to_the_build(self):
        from orchestra_core import routines
        path = ROOT / 'routines' / 'ink-change.toml'
        flow = routines.parse_routine(path.read_text(), path)
        self.assertEqual(flow['owns'], 'enforce')
        self.assertNotIn('review_required', flow)
        self.assertEqual([s.get('run') for s in flow['step'] if 'run' in s],
                         ['atelier:ink-propose', 'atelier:ink', 'atelier:ink-approve', 'ink-version', 'ink-carriers'])
        self.assertNotIn('ui-review', path.read_text())

    @unittest.skipUnless((REPO / '.claude' / 'orchestra' / 'routines' / 'ink-carriers.toml').is_file(),
                         "the project's Ink routines are not here")
    def test_orchestra_finds_no_problem_with_the_projects_routines(self):
        from orchestra_core import personas, routines
        with tempfile.TemporaryDirectory() as data, mock.patch.object(personas, 'enabled', return_value=['atelier']):
            for name in ('ink-change', 'ink-approve', 'ink-propose'):
                self.assertEqual(routines.check(REPO, pathlib.Path(data), f'atelier:{name}'), [], name)


if __name__ == '__main__':
    unittest.main()
