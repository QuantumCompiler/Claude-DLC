"""The model call and the budget, with a stand-in `claude`."""
import json
import os
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fixtures'))

from qa_stubs import FakeClaude  # noqa: E402
from qa_core import model  # noqa: E402

CONTENT = [{'type': 'text', 'text': 'hello'}]


class ModelTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def call(self, fake, **env):
        with mock.patch.dict(os.environ, {'FOUNDRY_QA_CLAUDE_BIN': str(fake.path), **env}):
            return model.call('Say', CONTENT, Decimal('0.30'), model='sonnet')

    def test_the_command_line_and_environment(self):
        fake = FakeClaude(self.folder, {'Say': 'fine'})
        answer = self.call(fake, ANTHROPIC_API_KEY='k', CLAUDE_CODE_X='1', CLAUDE_CONFIG_DIR='/c', AXE_X='1',
                           GIT_DIR='/g')
        self.assertEqual(answer, model.Answer('fine', Decimal('0.01'), None))
        sent = fake.calls()[0]
        argv = sent['argv']
        for flag, value in (('--model', 'sonnet'), ('--effort', 'low'), ('--tools', ''), ('--setting-sources', ''),
                            ('--max-budget-usd', '0.30'), ('--input-format', 'stream-json'),
                            ('--output-format', 'stream-json'), ('--system-prompt', 'Say')):
            self.assertEqual(argv[argv.index(flag) + 1], value, flag)
        for flag in ('-p', '--strict-mcp-config', '--no-session-persistence', '--verbose'):
            self.assertIn(flag, argv)
        for name in ('ANTHROPIC_API_KEY', 'CLAUDE_CODE_X', 'AXE_X', 'GIT_DIR'):
            self.assertNotIn(name, sent['env'])
        self.assertEqual(sent['env']['CLAUDE_CONFIG_DIR'], '/c')
        self.assertEqual(sent['env']['CLAUDE_CODE_MAX_OUTPUT_TOKENS'], '8000')
        self.assertEqual(sent['files'], [])
        self.assertFalse(Path(sent['cwd']).exists())
        self.assertEqual(json.loads(sent['stdin'])['message'], {'role': 'user', 'content': CONTENT})

    def test_errors(self):
        self.assertIsNotNone(self.call(FakeClaude(self.folder, {'Say': ''})).error)
        over = self.call(FakeClaude(self.folder, {'Say': 'x'}, subtype='error_max_budget_usd'))
        self.assertEqual((over.text, over.cost), (None, Decimal('0.01')))
        self.assertIsNone(self.call(FakeClaude(self.folder, {'Say': 'x'}, cost=None)).cost)

    def test_answer_json(self):
        self.assertEqual(model.answer_json('```json\n{"a": 1}\n```'), {'a': 1})
        self.assertEqual(model.answer_json('[1] and {"b": 2}'), [1])
        self.assertIsNone(model.answer_json('no'))
        self.assertIsNone(model.answer_json('{broken'))

    def test_the_budget(self):
        budget = model.Budget(Decimal('1.00'))
        asked = []

        def call(cost):
            def run(limit):
                asked.append(limit)
                return model.Answer('x', cost, None)
            return run

        budget.spend('a', Decimal('0.30'), call(Decimal('0.35')))
        self.assertIsNone(budget.spend('b', Decimal('0.20'), call(Decimal('0'))))  # 0.15 is left
        budget.spend('c', Decimal('0.15'), call(Decimal('0.01')))
        self.assertEqual(asked, [Decimal('0.30'), Decimal('0.15')])
        summary = budget.summary()
        self.assertEqual((summary['spent'], summary['calls'][0]['over'], summary['stopped_at_cap']),
                         (0.36, 0.05, True))

    def test_an_unknown_cost_closes_the_budget(self):
        budget = model.Budget(Decimal('5'))
        budget.spend('a', Decimal('0.30'), lambda limit: model.Answer(None, None, 'lost'))
        self.assertIsNone(budget.spend('b', Decimal('0.01'), lambda limit: self.fail('called')))
        summary = budget.summary()
        self.assertEqual((summary['spent'], summary['unknown_cost'], summary['calls'][0]['over']), (0.3, True, None))


if __name__ == '__main__':
    unittest.main()
