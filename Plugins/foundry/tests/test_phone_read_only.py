"""A look-only phone (`PHONE_RO`, mode 1) is shown nothing that changes something; the server refuses every write
all the same; the Mac and a phone that may change things (mode 2) keep every control. Read from the app's source."""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / 'app' / 'src'
sys.path.insert(0, str(ROOT / 'scripts'))
from counsel_core import phone  # noqa: E402

# (file, the control behind its guard). Each guard is on PHONE_RO alone, so off it the control is drawn as before.
GUARDED = [
    ('views/home/Starter.tsx', 'if (PHONE_RO) return null'),
    ('views/home/Running.tsx', '{!PHONE_RO && <Button variant={newPrimary'),
    ('views/home/Tiles.tsx', "(PHONE_RO && (href === '#/create' || href === '#/reviews/new'))"),
    ('views/home/Search.tsx', "const MAKING = ['#/create', '#/reviews/new', '#/reviews/routines/new']"),
    ('views/home/Inbox.tsx', '{!PHONE_RO && <Button size="s" onClick={review}>'),
    ('views/home/Inbox.tsx', '{!PHONE_RO && <Button size="s" variant="quiet" title="Hide it'),
    ('views/home/Inbox.tsx', '{!PHONE_RO && <Button size="s" disabled={checking}'),
    ('views/home/Inbox.tsx', '{!PHONE_RO && <Button size="s" onClick={restore}>'),
    ('views/reviews/List.tsx', 'lead={PHONE_RO ? undefined : <input type="checkbox"'),
    ('views/reviews/List.tsx', '{!PHONE_RO && groups.length > 0 && ('),  # the delete bar needs a ticked row
    ('views/reviews/RunsPage.tsx', 'lead={PHONE_RO ? undefined : <input type="checkbox"'),
    ('views/reviews/RunsPage.tsx', '{!PHONE_RO && ids.length > 0 && ('),
    ('views/Reviews.tsx', 'PHONE_RO ? <NotOnPhone title="New Review" /> : <NewReview />'),
    ('views/review/Head.tsx', "const actions = PHONE_RO || r.status === 'running' ? undefined"),
    ('views/review/Head.tsx', '{!PHONE_RO && <RunAgainDialog'),
    ('views/review/MetaCard.tsx', "{!PHONE_RO && r.status !== 'running' && <Button variant=\"danger\""),
    ('views/review/FindingRow.tsx', '{!PHONE_RO && <AddToggle'),
    ('views/review/FindingRow.tsx', '{!PHONE_RO && locked && ('),
    ('views/review/Triage.tsx', 'if (PHONE_RO) {'),
    ('views/review/Sections.tsx', '{!PHONE_RO && many && ('),
    ('views/review/Sections.tsx', 'if (PHONE_RO) {'),
    ('views/review/FindingsCard.tsx', '{!PHONE_RO && <a href="#"'),
    ('views/review/FinishCard.tsx', 'if (PHONE_RO) {'),
    ('views/review/HistoryCard.tsx', '{!PHONE_RO && latest && <Actions'),
    ('views/review/HistoryCard.tsx', '{!PHONE_RO && <Button disabled={checking}'),
    ('views/review/HistoryCard.tsx', 'if (!PHONE_RO && hist.posts.length'),  # no write as the page opens
    ('views/routines/RoutinesCard.tsx', 'aside={PHONE_RO ? undefined :'),
    ('views/routines/SkillsCard.tsx', '{!PHONE_RO && <Button onClick={newSkill}>'),
    ('views/routines/SkillsCard.tsx', '{!PHONE_RO && names.length > 0 && ('),
    ('views/routines/SkillsCard.tsx', '{!PHONE_RO && <input type="checkbox"'),
    ('views/routines/RoutineDetail.tsx', '{!PHONE_RO && <ManageBar'),
    ('views/routines/SkillDetail.tsx', '{!PHONE_RO && <ManageBar'),
    ('views/Routines.tsx', 'PHONE_RO ? <NotOnPhone title="New routine" /> : <NewRoutine />'),
    ('views/automation/PolicyList.tsx', '{!PHONE_RO && <Button variant={confirming'),
    ('views/automation/PolicyList.tsx', '{!PHONE_RO && names.length > 0 && ('),
    ('views/automation/PolicyList.tsx', '{!PHONE_RO && <input type="checkbox"'),
    ('views/automation/PolicyList.tsx', '{!PHONE_RO && <Button size="s" onClick={() => onToggle(p)}>'),
    ('views/automation/PolicyList.tsx', '{PHONE_RO ? <strong>'),
    ('views/store/Detail.tsx', '{!PHONE_RO && it.edited && <Check'),
    ('views/store/Detail.tsx', '{!PHONE_RO && installedFoot}'),
    ('views/store/Detail.tsx', '{!PHONE_RO && install && '),
    ('views/settings/Row.tsx', '{!readOnly && row.set && !resetting && <Button'),
    ('views/Settings.tsx', 'readOnly={PHONE_RO}'),
    ('views/Settings.tsx', '{!PHONE_RO && ('),
    ('views/Library.tsx', 'aside={PHONE_RO ? undefined :'),
    ('views/Create.tsx', 'if (PHONE_RO) return <NotOnPhone title="Create" />'),
]

# Pages the phone can't be given, each saying so in one line.
UNAVAILABLE = [
    ('views/Qa.tsx', 'if (PHONE_RO) return <NotOnPhone title="QA runs" />'),
    ('views/Store.tsx', "if (PHONE_RO && (EMBEDDED || rest[0] === 'missing')) return <NotOnPhone title=\"Store\" />"),
    ('views/Automation.tsx', 'if (PHONE_RO && EMBEDDED) return <NotOnPhone title="Automation" />'),
]


def read(name: str) -> str:
    return (SRC / name).read_text(encoding='utf-8')


class ReadOnlyPage(unittest.TestCase):
    def test_only_mode_1_is_read_only(self):
        self.assertIn("export const PHONE_RO = PHONE_MODE === '1'", read('api.ts'))

    def test_every_changing_control_is_behind_the_guard(self):
        for name, guard in GUARDED:
            with self.subTest(file=name, guard=guard):
                self.assertIn(guard, read(name))

    def test_a_page_the_phone_cannot_use_says_so(self):
        for name, line in UNAVAILABLE:
            with self.subTest(file=name):
                self.assertIn(line, read(name))
        self.assertEqual(read('views/NotOnPhone.tsx').count('Not available on your phone.'), 1)

    def test_that_changes_are_made_on_the_mac_is_said_once(self):
        self.assertIn('change settings on your Mac', read('App.tsx'))
        self.assertNotIn('Change settings on your Mac', read('views/Settings.tsx'))
        self.assertNotIn('your Mac', read('views/NotOnPhone.tsx').split('export function')[1])

    def test_inside_the_hub_there_is_no_second_tab_bar(self):
        shell = (ROOT / 'app' / 'vendor' / 'ink' / 'react' / 'components' / 'Nav.tsx').read_text(encoding='utf-8')
        self.assertLess(shell.index('if (EMBEDDED) return page'), shell.index('{tabs}'))


class EveryWriteIsRefused(unittest.TestCase):
    def test_every_path_the_app_posts_to(self):
        paths = set()
        for file in SRC.rglob('*.ts*'):
            paths |= set(re.findall(r"apiPost(?:<[^()]*>)?\('(api/[a-z/-]*)", file.read_text(encoding='utf-8')))
        self.assertIn('api/triage', paths)
        self.assertIn('api/settings', paths)
        for path in sorted(paths):
            with self.subTest(path=path):
                self.assertIsNotNone(phone.allowed('POST', '/' + path, False))


if __name__ == '__main__':
    unittest.main()
