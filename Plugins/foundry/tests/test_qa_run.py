"""A run from start to end: what it builds and reports, what it leaves behind, and what it never touches."""
import os
import stat
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fixtures'))

from qa_stubs import USERS, QaCase  # noqa: E402
from support import commit, git, write  # noqa: E402
from qa_core import QaError, config, load, record, sim, smoke  # noqa: E402
from qa_core.run import Run  # noqa: E402


class SmokeTest(QaCase):
    def test_ok_run(self):
        result = smoke.run(self.project)
        self.assertEqual(result['status'], 'ok', result['reason'])
        self.assertEqual(result['simulator'], {'device': 'type.iPhone-17', 'runtime': 'iOS-27.1'})
        self.assertEqual((result['bundle_id'], result['running'], result['problems']), ('com.example.app', True, []))
        report = Path(result['report'])
        self.assertEqual(report.parent, self.data / 'qa' / 'reports' / result['run'])
        self.assertEqual(stat.S_IMODE(report.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(report.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(Path(result['screenshots'][0]).stat().st_mode), 0o600)
        self.assertEqual(self.left_over(), [])
        self.assert_users_untouched()

    def test_project_is_unchanged(self):
        write(self.project, 'untracked.txt', 'mine')
        before = (git(self.project, 'status', '--porcelain'), git(self.project, 'rev-parse', 'HEAD'),
                  sorted(str(p) for p in self.project.rglob('*') if '.git' not in p.parts))
        self.assertEqual(smoke.run(self.project)['status'], 'ok')
        after = (git(self.project, 'status', '--porcelain'), git(self.project, 'rev-parse', 'HEAD'),
                 sorted(str(p) for p in self.project.rglob('*') if '.git' not in p.parts))
        self.assertEqual(before, after)

    def test_a_failure_at_any_step_leaves_nothing(self):
        for step in ('build', 'create', 'boot', 'install', 'launch', 'screenshot'):
            with self.subTest(step=step):
                self.stubs.switch(fail=[step])
                result = smoke.run(self.project)
                self.assertEqual(result['status'], 'could not check')
                self.assertTrue(result['reason'])
                self.assertEqual(self.left_over(), [])
                self.assert_users_untouched()

    def test_crash(self):
        self.stubs.switch(crash=True)
        reports = self.tmp / 'home' / 'Library' / 'Logs' / 'DiagnosticReports'
        reports.mkdir(parents=True)
        (reports / 'App-new.ips').write_text('{}')
        os.utime(reports / 'App-new.ips', (time.time() + 60,) * 2)
        result = smoke.run(self.project)
        self.assertEqual((result['status'], result['running']), ('crashed', False), result['reason'])
        self.assertEqual(result['crash_report'], 'App-new.ips')
        self.assertEqual(self.left_over(), [])

    def test_a_crash_after_the_screen_holds_still(self):
        write(self.project, '.claude/foundry/qa.toml', '[limits]\nwait_seconds = 5\nload_wait_seconds = 1\n')
        self.stubs.switch(crash_after=2)
        result = smoke.run(self.project)
        self.assertEqual((result['status'], result['driver']), ('crashed', 'axe'), result['reason'])
        self.assertEqual(self.left_over(), [])

    def test_a_simulator_that_goes_down_is_not_a_crash(self):
        for version in ('2.3.0', '1.0.0'):
            with self.subTest(axe=version):
                self.stubs.switch(axe_version=version, sim_dies=True)
                result = smoke.run(self.project)
                self.assertEqual(result['status'], 'could not check', result['reason'])
                self.assertIn('the simulator went away', result['reason'])
                self.assertEqual(self.left_over(), [])
                self.assert_users_untouched()

    def test_git_variables_do_not_reach_the_project(self):
        write(self.project, 'second.txt', 'two')
        commit(self.project, 'second')

        def head():
            return git(self.project, 'symbolic-ref', 'HEAD'), git(self.project, 'rev-parse', 'HEAD')

        before = head()
        repository = self.project / '.git'
        os.environ.update(GIT_DIR=str(repository), GIT_WORK_TREE=str(self.project),
                          GIT_INDEX_FILE=str(repository / 'index'))
        result = smoke.run(self.project, commit='HEAD~1')
        for name in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE'):
            del os.environ[name]
        self.assertEqual(result['status'], 'ok', result['reason'])
        self.assertEqual(head(), before)
        self.assertEqual(git(self.project, 'status', '--porcelain', '--untracked-files=no'), '')

    def test_ui_tests_in_the_fallback(self):
        for switch, status, outcome in ((True, 'ok', 'passed'), ('fail', 'failed', 'failed'), (False, 'ok', 'none')):
            with self.subTest(uitests=switch):
                self.stubs.switch(axe_version='1.0.0', uitests=switch)
                result = smoke.run(self.project)
                self.assertEqual((result['status'], result['ui_tests']), (status, outcome), result['reason'])

    def test_secrets_reach_neither_the_build_nor_the_app(self):
        os.environ.update(GITHUB_TOKEN='t', ANTHROPIC_API_KEY='k', SSH_AUTH_SOCK='s', SIMCTL_CHILD_X='x')
        self.config('[launch]\nargs = ["-demo"]\nenv = { MODE = "test" }\n[build]\nenv = { CACHE = "~/c" }')
        self.assertEqual(smoke.run(self.project)['status'], 'ok')
        state = self.stubs.state()
        for name in ('GITHUB_TOKEN', 'ANTHROPIC_API_KEY', 'SSH_AUTH_SOCK', 'SIMCTL_CHILD_X'):
            self.assertNotIn(name, state['build_env'])
        self.assertIn('foundry-qa', state['build_env']['HOME'])
        self.assertEqual(state['build_env']['CACHE'], str(self.tmp / 'home' / 'c'))
        self.assertEqual(state['app_env'], {'SIMCTL_CHILD_MODE': 'test'})
        self.assertEqual(state['app_args'], ['-demo'])

    def test_flutter_without_commands(self):
        write(self.project, 'pubspec.yaml', 'name: x\n')
        commit(self.project, 'flutter')
        result = smoke.run(self.project)
        self.assertEqual(result['status'], 'could not check')
        self.assertIn('--config-only', result['reason'])
        self.assertEqual(self.stubs.state()['created'], [])

    def test_bad_commit(self):
        result = smoke.run(self.project, commit='--help')
        self.assertEqual(result['status'], 'could not check')
        self.assertEqual(self.left_over(), [])


class RunTest(QaCase):
    def run_(self):
        return Run(self.project, 'HEAD', config.load(self.project))

    def test_one_simulator_and_one_second_boot(self):
        with self.run_() as one:
            one.make_simulator()
            with self.assertRaises(QaError):
                one.make_simulator()

            def go_down():
                devices = self.stubs.state()['devices']
                for d in devices:
                    if d['udid'] == one.udid:
                        d['state'] = 'Shutdown'
                self.stubs.change(devices=devices)

            go_down()
            one.ensure_booted()
            self.assertTrue(sim.booted(one.udid))
            go_down()
            with self.assertRaisesRegex(QaError, 'went away'):
                one.ensure_booted()
            self.assertFalse(one.owns(USERS[0]['udid']))
        self.assertEqual(self.left_over(), [])

    def test_a_live_run_is_not_swept(self):
        with self.run_() as one:
            one.make_simulator()
            self.assertEqual(record.sweep(), [])
            self.assertTrue(one.work.is_dir())
            self.assertTrue(sim.booted(one.udid))
        self.assertEqual(self.left_over(), [])

    def orphan(self, planned):
        rec, fd = record.new()
        rec['sim'] = {'name': record.sim_name(rec['run']), 'udid': None,
                      'before': [d['udid'] for d in USERS], 'planned': planned}
        record.write(rec)
        os.close(fd)
        return rec

    def test_orphan_with_a_planned_but_unrecorded_udid(self):
        rec = self.orphan(time.time())
        made = {'udid': '33333333-3333-3333-3333-333333333333', 'name': rec['sim']['name'], 'state': 'Booted'}
        self.stubs.change(devices=USERS + [made])
        self.assertEqual(record.sweep(), [{'run': rec['run'], 'problems': []}])
        self.assertEqual(self.left_over(), [])
        self.assert_users_untouched()

    def test_a_create_in_flight_is_waited_for(self):
        rec = self.orphan(time.time())
        self.assertTrue(record.sweep()[0]['problems'])
        self.assertIsNotNone(record.read(rec['run']))
        rec['sim']['planned'] -= 601
        record.write(rec)
        self.assertEqual(record.sweep()[0]['problems'], [])
        self.assertIsNone(record.read(rec['run']))

    def test_a_delete_that_fails_keeps_the_record(self):
        self.stubs.switch(fail=['delete'])
        result = smoke.run(self.project)
        self.assertEqual(result['status'], 'ok', result['reason'])
        self.assertTrue(result['problems'])
        self.assertIsNotNone(record.read(result['run']))
        self.stubs.switch()
        record.sweep()
        self.assertEqual(self.left_over(), [])

    def test_cleanup_does_not_wait_for_load(self):
        self.orphan(0)
        (self.tmp / 'load').write_text('99 0')
        self.assertEqual(record.sweep()[0]['problems'], [])


class LoadTest(unittest.TestCase):
    def test_waits_then_goes_on(self):
        readings = iter([(3.0, 10**11), (1.0, 10**9), (1.0, 10**11)])
        slept = []
        load.wait_for_room(60, sleep=slept.append, reading=lambda: next(readings))
        self.assertEqual(len(slept), 2)

    def test_gives_up(self):
        with self.assertRaisesRegex(QaError, 'too busy'):
            load.wait_for_room(10, sleep=lambda s: None, reading=lambda: (9.0, 10**11))


class ConfigTest(QaCase):
    def test_defaults(self):
        (self.project / '.claude' / 'foundry' / 'qa.toml').unlink()
        cfg = config.load(self.project)
        self.assertEqual((cfg.configuration, cfg.build_seconds, cfg.load_wait_seconds, cfg.wait_seconds),
                         ('Debug', 1800, 900, 10))

    def test_app_may_be_in_the_build_output(self):
        write(self.project, 'other.toml', '[build]\ncommands = [["make"]]\napp = "{derived}/Build/X.app"')
        self.assertEqual(config.load(self.project, self.project / 'other.toml').app, '{derived}/Build/X.app')

    def test_errors_name_the_key(self):
        for text, key in (('colour = "red"', 'colour'), ('[other]\na = 1', 'other'), ('scheme = 3', 'scheme'),
                          ('[build]\ncommands = ["make"]', 'build.commands'),
                          ('[build]\ncommands = [["make"]]', 'build.app'),
                          ('[launch]\nenv = { A = 1 }', 'launch.env'), ('[simulator]\nsize = "x"', 'simulator.size'),
                          ('project = "/abs"', 'project'),
                          ('[build]\ncommands = [["make"]]\napp = "{derived}/../../x.app"', 'build.app')):
            with self.subTest(text=text):
                write(self.project, 'other.toml', text)
                with self.assertRaisesRegex(QaError, key):
                    config.load(self.project, self.project / 'other.toml')


if __name__ == '__main__':
    unittest.main()
