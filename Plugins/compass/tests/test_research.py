"""Ticket 76: `compass.py research-check`. Temporary git repositories only; no model, no network."""
import pathlib, sys, unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_draft_check import Repo, run  # noqa: E402

LIMIT = ('research-check checks only that each claim cites a source and that URLs are in the sources log. '
         'It does not check that the page says what the claim says: open each page and read it.')
RES, FB = 'docs/product/research', 'docs/product/feedback'
LOG = '''# Sources: kettles
## https://example.com/page
- Read: 2026-12-26
- Passage: Less water in the kettle boils sooner.
- Quote: "less water boils faster in every kettle we tested"
'''
GOOD = '''# Kettles
Date: 2026-12-26
Needs: web access and a model

## Question
Do kettles boil faster with less water?

## Findings
- Less water boils faster.
  - Source: https://example.com/page (read 2026-12-26)
  - Confidence: stated by one source
- The project wants a kettle.
  - Source: README.md
  - Confidence: inferred by Compass

## Users
no user data

## Not known
- Which kettle sells best.
'''


class Research(Repo):
    def setUp(self):
        super().setUp()
        self.put('README.md', '# Kettle\n')
        self.put(f'{RES}/kettles.sources.md', LOG)

    def check(self, text=None, *args):
        if text is not None: self.put(f'{RES}/kettles.md', text)
        return run(self.root, 'research-check', '--topic', 'kettles', *args)

    def fails(self, text, *needles):
        code, out, _ = self.check(text)
        self.assertEqual(code, 1, out)
        for n in needles: self.assertIn(n, out)
        self.assertIn(LIMIT, out)
        return out

    def test_a_good_file_passes_and_the_limit_is_said(self):
        code, out, _ = self.check(GOOD)
        self.assertEqual((code, out), (0, f'0 problems\n{LIMIT}\n'))

    def test_the_limit_is_said_on_a_failure_too(self):
        self.fails(GOOD.replace('  - Source: README.md\n', ''), 'has no Source')

    def test_a_claim_with_no_source_fails(self):
        self.fails(GOOD.replace('  - Source: https://example.com/page (read 2026-12-26)\n', ''), 'claim has no Source')

    def test_a_url_not_in_the_log_fails(self):
        self.fails(GOOD.replace('example.com/page', 'example.com/other'), 'https://example.com/other is not in')

    def test_a_wrong_read_date_fails(self):
        self.fails(GOOD.replace('(read 2026-12-26)', '(read 2026-12-25)'), 'was read 2026-12-25 here but 2026-12-26')
        self.fails(GOOD.replace('(read 2026-12-26)', '(read 2026-13-45)'), 'a real date')

    def test_a_url_with_no_passage_fails(self):
        self.put(f'{RES}/kettles.sources.md', LOG.replace('- Passage: Less water in the kettle boils sooner.\n', ''))
        self.fails(GOOD, 'has no Passage')

    def test_an_uncited_sentence_and_an_extra_section_fail(self):
        self.fails(GOOD.replace('## Users', 'Kettles are great.\n\n## Users'), 'is not a claim with sources')
        self.fails(GOOD.replace('## Users', '## Summary\nAll good.\n\n## Users'), '"## Summary" is not a section')

    def test_text_before_the_first_section_fails(self):
        self.fails(GOOD.replace('## Question', 'A claim with no source.\n\n## Question'), 'before the first')

    def test_a_claim_cannot_hide_in_a_header_line_or_a_subheading(self):
        self.fails(GOOD.replace('Needs: web access and a model', 'Needs: the market is large'), 'is not allowed before')
        self.fails(GOOD.replace('Date: 2026-12-26', 'Date: sales doubled'), 'is not allowed before')
        self.fails(GOOD.replace('## Findings\n', '## Findings\n### Every household owns two kettles\n'), 'is not a claim')

    def test_missing_and_doubled_sections_fail(self):
        self.fails(GOOD.replace('## Not known\n- Which kettle sells best.\n', ''), 'no "## Not known" heading')
        self.fails(GOOD + '\n## Not known\nNone.\n', 'is there twice')

    def test_a_question_must_end_with_a_question_mark(self):
        self.fails(GOOD.replace('less water?', 'less water.'), 'a question ends with "?"')

    def test_confidence_is_one_of_three_and_several_needs_two_sources(self):
        self.fails(GOOD.replace('stated by one source', 'certain'), 'Confidence is one of')
        self.fails(GOOD.replace('stated by one source', 'stated by several sources'), 'needs two different sources')
        self.fails(GOOD.replace('  - Confidence: inferred by Compass\n', ''), 'exactly one Confidence')

    def test_a_project_path_must_be_a_file_inside_the_project(self):
        self.fails(GOOD.replace('Source: README.md', 'Source: nothing.md'), 'is not a file in the project')
        self.fails(GOOD.replace('Source: README.md', 'Source: ../x.md'), 'is outside the project')
        self.fails(GOOD.replace('Source: README.md', f'Source: {RES}/kettles.md'), 'research file or its sources log')
        self.fails(GOOD.replace('Source: README.md', 'Source: /etc/hosts'), 'absolute')

    def test_none_is_allowed_under_findings_only_alone(self):
        text = GOOD.replace(GOOD[GOOD.index('- Less'):GOOD.index('## Users')], 'None.\n\n')
        self.assertEqual(self.check(text)[0], 0)
        self.fails(GOOD.replace('## Users', 'None.\n\n## Users'), '"None." is mixed')

    def test_a_long_quote_must_be_a_logged_one(self):
        quote = 'less water boils faster'
        ok = GOOD.replace('Less water boils faster.', f'Less water boils faster, "{quote} in every kettle".')
        self.assertEqual(self.check(ok)[0], 0)
        self.fails(GOOD.replace('Less water boils faster.', 'It says "kettles are the best thing since sliced bread".'), 'is not the Quote')
        self.assertEqual(self.check(GOOD.replace('Less water boils faster.', 'It says "kettles are great".'))[0], 0)   # under five words

    def test_a_long_quote_and_two_quotes_in_the_log_fail(self):
        long = ' '.join(['word'] * 26)
        self.put(f'{RES}/kettles.sources.md', LOG.replace('less water boils faster in every kettle we tested', long))
        self.fails(GOOD, 'a Quote of 26 words')
        self.put(f'{RES}/kettles.sources.md', LOG + '- Quote: "another short one"\n')
        self.fails(GOOD, 'more than one Quote')

    def test_the_same_url_twice_in_the_log_fails(self):
        self.put(f'{RES}/kettles.sources.md', LOG + LOG.split('\n', 1)[1])
        self.fails(GOOD, 'is in the log twice')

    def test_a_user_description_with_no_feedback_file_fails(self):
        users = '- Cooks who boil water daily.\n  - Based on: 1 items: ' + FB + '/a.md\n'
        self.fails(GOOD.replace('no user data\n', users), 'no files in', 'exactly "no user data"')

    def test_user_descriptions_need_existing_feedback_files_and_a_right_count(self):
        self.put(f'{FB}/a.md', 'It is slow.\n'); self.put(f'{FB}/b.md', 'It is loud.\n'); self.put('README.md', 'x')
        base = lambda based: GOOD.replace('no user data\n', f'- Cooks who boil water daily.\n  - Based on: {based}\n')
        self.assertEqual(self.check(base(f'2 items: {FB}/a.md, {FB}/b.md'))[0], 0)
        self.fails(base(f'3 items: {FB}/a.md, {FB}/b.md'), 'with N the number of paths')
        self.fails(base(f'1 items: {FB}/gone.md'), 'is not a file in')
        self.fails(base('1 items: README.md'), 'is not a file in')
        self.fails(GOOD.replace('no user data\n', '- Cooks who boil water daily.\n'), 'needs one "Based on:"')
        self.fails(GOOD.replace('no user data\n', 'Cooks like it.\n'), 'is not a user description')
        self.assertEqual(self.check(GOOD)[0], 0)   # "no user data" is still allowed

    def test_one_file_named_twice_is_not_two_sources_nor_two_items(self):
        twice = GOOD.replace('  - Source: README.md\n  - Confidence: inferred by Compass',
                             '  - Source: README.md\n  - Source: ./README.md\n  - Confidence: stated by several sources')
        self.fails(twice, 'needs two different sources')
        self.put(f'{FB}/a.md', 'It is slow.\n'); self.put(f'{FB}/.keep', 'x')
        base = lambda based: GOOD.replace('no user data\n', f'- Cooks who boil water daily.\n  - Based on: {based}\n')
        self.fails(base(f'2 items: {FB}/a.md, {FB}/a.md'), 'named twice')
        self.fails(base(f'2 items: {FB}/a.md, {FB}/./a.md'), 'named twice')
        self.fails(base(f'1 items: {FB}/.keep'), 'is not a file in')

    def test_with_no_feedback_files_only_no_user_data_passes_and_a_persona_fails(self):
        self.assertEqual(self.check(GOOD.replace('no user data', 'No user data.'))[0], 0)
        self.fails(GOOD.replace('no user data', 'Everybody.'), 'exactly "no user data"')
        self.fails(GOOD.replace('- Which kettle sells best.', '- Persona: Sam, a cook'), 'a persona needs user data')
        self.fails(GOOD.replace('# Kettles', '# Kettles\n\n# Personas'), 'before the first')

    def test_hidden_feedback_files_do_not_count(self):
        self.put(f'{FB}/.keep', ''); self.put(f'{FB}/.hidden/a.md', 'x')
        self.fails(GOOD.replace('no user data', 'Everybody.'), 'exactly "no user data"')

    def test_with_no_topic_the_new_research_files_are_checked(self):
        self.put(f'{RES}/kettles.md', GOOD); self.put(f'{RES}/feedback-2026-12-26.md', 'not research at all\n')
        code, out, _ = run(self.root, 'research-check')
        self.assertEqual((code, out), (0, f'0 problems\n{LIMIT}\n'))
        self.commit()
        code, out, _ = run(self.root, 'research-check')
        self.assertEqual(code, 1); self.assertIn('no research file is new or changed', out); self.assertIn(LIMIT, out)

    def test_a_named_file_is_checked(self):
        self.put('notes/other.md', GOOD)
        code, out, _ = run(self.root, 'research-check', '--file', 'notes/other.md')
        self.assertEqual(code, 1); self.assertIn('is not in notes/other.sources.md', out)


if __name__ == '__main__':
    unittest.main()
