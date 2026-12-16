import json
import unittest
from pathlib import Path

import support
import counsel
from counsel_core import auto, kinds, settings

SKILL = {'name': 'api-contracts', 'title': 'API contracts', 'applies': 'HTTP handlers', 'summary': 'Contracts.',
         'investigate': ['Read the handlers'], 'levels': {'critical': 'a', 'medium': 'b', 'low': 'c'},
         'example': {'level': 'low', 'title': 't', 'blurb': 'b'}}


class KindsTest(support.DataDirCase):
    def run_create(self, *args):
        return counsel.cmd_create(counsel.parser()[0].parse_args(['create', *args]))

    def test_every_available_kind_has_what_the_page_and_chat_need(self):
        listed = kinds.listing()
        self.assertEqual([k['id'] for k in listed if k['available']], ['skill', 'routine', 'policy', 'settings', 'look'])
        self.assertEqual([k['id'] for k in listed if not k['available']], ['build-routine', 'build-skill', 'rules'])
        for k in listed:
            self.assertTrue(k['title'] and k['writes'], k['id'])
            if k['available']:
                self.assertTrue(k['starter'] and k['guide'], k['id'])
                kinds.existing(k['id'])
            else:
                self.assertTrue(k['note'])
                with self.assertRaisesRegex(ValueError, 'nothing of kind'):
                    kinds.check(k['id'], {})
        json.dumps(listed)

    def test_a_skill_is_checked_then_saved(self):
        got = self.run_create('check', '--kind', 'skill', '--draft', json.dumps(SKILL))
        self.assertEqual((got['problems'], got['lines'][0]), ([], 'New skill "api-contracts": HTTP handlers'))
        self.assertIn('api-contracts', self.run_create('save', '--kind', 'skill', '--draft', json.dumps(SKILL))['text'])
        self.assertTrue(kinds.check('skill', SKILL)['problems'])  # the name is taken now

    def test_a_policy_is_off_and_draft_and_only_the_page_saves_it(self):
        draft = {'name': 'mine', 'repos': ['github.com/acme/app'], 'routine': 'default', 'on': True, 'mode': 'post',
                 'copy': 'diff'}
        got = kinds.check('policy', draft)
        self.assertEqual(got['problems'], [])
        self.assertEqual((got['post']['path'], got['post']['body']['policy']['on'], got['post']['body']['policy']['mode']),
                         ('/api/auto', False, 'draft'))
        with self.assertRaisesRegex(ValueError, 'only the app page'):
            kinds.save('policy', draft)
        self.assertEqual(auto.all_policies(), [])
        auto.save(got['post']['body']['policy'])
        self.assertIn('already a policy', kinds.check('policy', draft)['problems'][0])

    def test_settings_the_chat_may_change(self):
        got = kinds.check('settings', {'set': {'inbox': 'off', 'phone_access': 'on'}})
        self.assertIn('phone_access', got['problems'][0])
        self.assertTrue(kinds.check('settings', {'set': {'inbox': 'maybe'}})['problems'])
        self.assertEqual(kinds.check('settings', {'set': {'inbox': 'off'}})['lines'], ['inbox: on → off'])
        kinds.save('settings', {'set': {'inbox': 'off'}})
        self.assertEqual(settings.load()['inbox'], 'off')

    def test_the_look_sets_only_the_apps_own_names_to_plain_values(self):
        names = kinds.tokens()
        self.assertIn('--ink-accent', names)
        for bad in ({'--nope': 'red'}, {'--ink-accent': 'url(http://x)'}, {'--ink-accent': 'red; } body {'}, {'--ink-accent': 'red /*'}):
            self.assertTrue(kinds.check('look', {'both': bad})['problems'], bad)
        f = kinds.look_file()
        support.write(f.parent, f.name, 'body { margin: 0 }\n')
        kinds.save('look', {'both': {'--ink-accent': '#123456'}})
        kinds.save('look', {'dark': {'--ink-radius-m': '2px'}})
        css = f.read_text()
        self.assertIn('body { margin: 0 }', css)
        self.assertEqual(css.count(kinds.LOOK_START), 1)
        self.assertIn('--ink-accent: #123456;', css)
        self.assertIn(':root[data-theme=dark] { --ink-radius-m: 2px; }', css)
        kinds.save('look', {'reset': True})
        self.assertFalse(f.exists())


if __name__ == '__main__':
    unittest.main()
