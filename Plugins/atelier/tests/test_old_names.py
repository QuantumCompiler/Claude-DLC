import json, pathlib, subprocess, sys, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts' / 'old_names.py'


def run(stdin):
    return subprocess.run([sys.executable, str(SCRIPT)], input=stdin, capture_output=True, text=True, timeout=60)


class OldNamesTests(unittest.TestCase):
    def context(self, prompt):
        done = run(json.dumps({'hook_event_name': 'UserPromptSubmit', 'prompt': prompt}))
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)['hookSpecificOutput']
        self.assertEqual(out['hookEventName'], 'UserPromptSubmit')
        for part in ('old name /atelier:review', 'one line', 'now /atelier:design', 'Skill tool', 'atelier:design'):
            self.assertIn(part, out['additionalContext'])
        return out['additionalContext']

    def assert_silent(self, stdin):
        done = run(stdin)
        self.assertEqual((done.returncode, done.stdout), (0, ''), stdin)

    def test_the_old_name_alone(self):
        self.assertIn('no arguments', self.context('/atelier:review'))

    def test_the_old_name_passes_its_arguments_as_typed(self):
        for args in ('design ticket 12 --max-usd 5', 'check  "this"\nagainst Ink'):
            for gap in (' ', '\n'):
                self.assertTrue(self.context(f'/atelier:review{gap}{args}').endswith(f'\n{args}'), args)

    def test_other_prompts_are_left_alone(self):
        for prompt in ('/atelier:design', '/atelier:reviewer', '/atelier:review-all', '/counsel-review:review',
                       'what does /atelier:review do?', ' /atelier:review', 'review the UI', ''):
            self.assert_silent(json.dumps({'prompt': prompt}))

    def test_bad_or_missing_json_is_left_alone(self):
        for stdin in ('', 'not json', '{', '[]', '"/atelier:review"', 'null', '{}', '{"prompt": 3}'):
            self.assert_silent(stdin)

    def test_the_hook_runs_this_script(self):
        hooks = json.loads((ROOT / 'hooks' / 'hooks.json').read_text())['hooks']
        self.assertEqual(list(hooks), ['UserPromptSubmit'])
        self.assertEqual(hooks['UserPromptSubmit'], [{'hooks': [{
            'type': 'command', 'command': 'python3', 'args': ['${CLAUDE_PLUGIN_ROOT}/scripts/old_names.py'],
            'timeout': 10}]}])


if __name__ == '__main__':
    unittest.main()
