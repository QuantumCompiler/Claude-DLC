#!/usr/bin/env python3
"""Foundry's helper. Every subcommand prints one JSON object; a failure prints {"error": ...} and exits 1."""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from counsel_core import catalog, paths, change, comments, coverage, create, findings, kinds, report, routines, runs, safegit, settings  # noqa: E402

COMMANDS = {}
# What a Claude Code run of its own (an automatic, gate or MCP review: COUNSEL_AUTO) may call. It reads other
# people's code, so it never posts, and never changes settings, policies, routines or skills.
UNATTENDED = ('start', 'phase', 'check', 'render', 'judged', 'cleanup', 'git', 'picked', 'decided', 'written',
              'report', 'routines', 'skills', 'status', 'findings', 'paths', 'state', 'info')


def command(name):
    def wrap(fn):
        COMMANDS[name] = fn
        return fn
    return wrap


def _within_reach(a, mode: str) -> None:
    """In a run of its own, a review starts only on what that run may read (COUNSEL_READ)."""
    given = os.environ.get('COUNSEL_READ')
    if given is None:
        return
    allowed = [Path(p).resolve() for p in given.split(os.pathsep) if p]
    for p in [a.repo or a.cwd, *(a.context or [])]:
        real = Path(p).expanduser().resolve()
        if not any(real == r or real.is_relative_to(r) for r in allowed):
            raise ValueError(f'{p} is outside what this review may read')
    if mode != 'self' or a.clone or a.target:
        raise ValueError('this review is of the repository as it is here')


@command('git')
def cmd_git(a):
    return safegit.run(a.args)  # main() calls safegit itself: these arguments belong to git, not to argparse


@command('routines')
def cmd_routines(a):
    if a.action == 'list':
        out = []
        for n in routines.names():
            r = routines.load(n)
            out.append({'name': n, 'source': routines.source(n), 'skills': r['skills'], 'hunter': r['hunter'], 'min_level': r['min_level']})
        return {'routines': out}
    if a.action == 'show':
        if not a.name:
            raise ValueError('routines show needs a routine name')
        r = routines.load(a.name)
        r['pool'] = [s['name'] for s in catalog.pool(r)]
        return r
    raise ValueError(f'unknown routines action {a.action!r}')


@command('skills')
def cmd_skills(a):
    return {'skills': list(catalog.skills().values())}


@command('start')
def cmd_start(a):
    s = settings.load()
    _within_reach(a, a.mode or s['mode'])
    out = runs.start(a.repo or a.cwd, mode=a.mode or s['mode'], target=a.target, routine=a.routine or s['routine'],
                     base=a.base, clone=a.clone, diff_only=a.diff_only, context=a.context, keep_clone=a.keep_clone,
                     skills=[x.strip() for x in (a.skills or '').split(',') if x.strip()] or None,
                     previous=getattr(a, 'from'), carry=a.carry, others=a.others)
    out['models'] = {'hunter': s['hunter_model'], 'reviewer': s['reviewer_model']}
    out['git'] = f'python3 "{Path(__file__).resolve()}" git'  # what the agents read git with
    return out


def _engine_view(run: str, out: dict) -> dict:
    """An engine run (counsel_core.engine) as the review skill reads it."""
    result = dict(out.get('result') or {})
    return {'engine_run': run, 'status': out['status'], 'error': out.get('error'), 'cost_usd': out.get('cost_usd'),
            'failed_agents': [a['id'] for a in out.get('agents') or [] if not a['ok']], **result}


@command('pack-start')
def cmd_pack_start(a):
    """Starts a review on Orchestra's engine and returns at once; pack-wait follows it."""
    from counsel_core import engine
    runs.context_items(a.context)  # a wrong path is said now, not by a step of the run
    inputs = engine.want(a.mode, repo=a.repo or a.cwd, context=a.context, target=a.target, routine=a.routine,
                         base=a.base, clone=a.clone, keep_clone=a.keep_clone, diff_only=a.diff_only,
                         skills=[x.strip() for x in (a.skills or '').split(',') if x.strip()],
                         previous=getattr(a, 'from'), carry=a.carry, others=a.others)
    return {'engine_run': engine.start(inputs, session=a.session)}


@command('pack-wait')
def cmd_pack_wait(a):
    from counsel_core import engine
    return _engine_view(a.run, engine.wait(a.run, a.wait))


@command('pack-stop')
def cmd_pack_stop(a):
    from counsel_core import engine
    return _engine_view(a.run, engine.stop(a.run))


@command('inbox')
def cmd_inbox(a):
    """The PRs/MRs waiting for your review, as last checked, each with its automatic-review status."""
    from counsel_core import auto, inbox
    v = inbox.view()
    try:
        plan = auto.plan(v['items'], inbox._read()['me'])
    except Exception:
        plan = {}
    return v | {'items': [it | {'auto': plan.get(it['key'])} for it in v['items']]}


@command('judged')
def cmd_judged(a):
    from counsel_core import rerun
    return rerun.check_judgments(runs.run_dir(a.run))


@command('phase')
def cmd_phase(a):
    return runs.set_phase(a.run, a.phase, total=a.total, done=a.done)


@command('state')
def cmd_state(a):
    from counsel_core import inbox, phone
    s = runs.state_for(a.cwd, latest=a.latest)
    if s.get('phase') == 'done' and s.get('run_id'):  # for the finished review's notification
        n = len(coverage.of(runs.runs_dir() / s['run_id']))
        s |= {'not_read': n} if n else {}
    return s | {'waiting': inbox.count(), 'phone': phone.wanted()[0]}


@command('info')
def cmd_info(a):
    """The app's addresses, for /foundry:info: printed as text, not JSON."""
    from counsel_core import phone
    return phone.info(a.desktop)


@command('status')
def cmd_status(a):
    """One review's state: its phase, reviewers done, counts and any error."""
    from counsel_core import archive
    d = runs.run_dir(a.run)
    st = runs.load_state(a.run)
    return {'run_id': a.run, **_not_read(d), 'phase': st.get('phase'), 'reviewers': st.get('reviewers'),
            'counts': st.get('counts'), 'started_at': st.get('started_at'), 'error': st.get('error'),
            'inputs': st.get('inputs'), 'run_dir': str(d), 'done': st.get('phase') == 'done'}


def _not_read(d) -> dict:
    """What is said with a review's results when changed files were not read; {} when all were."""
    unread = coverage.of(d)
    if not unread:
        return {}
    return {'not_read': coverage.headline(len(unread), coverage.total(d)), 'unread': unread}


@command('check')
def cmd_check(a):
    state = runs.load_state(a.run)
    with paths.project(state.get('repo_root')):
        min_level = routines.load(state['inputs']['routine'])['min_level']
    out = findings.check(runs.run_dir(a.run), min_level)
    runs.set_counts(a.run, out['counts'])
    return {**_not_read(runs.run_dir(a.run)), 'counts': out['counts'], 'kept': len(out['findings']),
            'rejected': out['rejected']}


@command('findings')
def cmd_findings(a):
    d = runs.run_dir(a.run)
    f = d / 'findings.json'
    if not f.exists():
        return {'findings': [], 'rejected': [], 'counts': None}
    return {**_not_read(d), **json.loads(f.read_text())}


@command('render')
def cmd_render(a):
    d = runs.run_dir(a.run)
    if a.output == 'md':
        path = report.write_md(d, picked=a.picked, from_report=a.report)
        runs.set_report(a.run, str(path))
        return {'path': str(path)}
    if a.report:
        from counsel_core import generated
        rep = generated.latest(d)
        if rep is None:
            raise ValueError('generate a report first')
        return {'markdown': report.render(d, from_report=rep)}
    return {'markdown': report.render(d, picked=a.picked)}


@command('report')
def cmd_report(a):
    """Generate report: freezes the review as it stands in the app (after Claude has written its comments)."""
    from counsel_core import generated
    rep = generated.generate(runs.run_dir(a.run))
    return {'report': rep['n'], 'findings': len(rep['findings']), 'decision': rep['decision']}


@command('comments')
def cmd_comments(a):
    return comments.build(runs.run_dir(a.run), picked=a.picked, from_report=a.report)


@command('picked')
def cmd_picked(a):
    """What the app's Send step works from: the review, how many findings were added, and where they go."""
    from counsel_core import archive, triage
    d = runs.run_dir(a.run)
    state, change = runs.load_state(a.run), runs.load_change(a.run)
    pr = change.get('pr')
    return {'run_id': a.run, 'mode': state['inputs']['mode'], 'phase': state['phase'],
            'pr': {'number': pr['number'], 'url': pr.get('url'), 'title': pr.get('title')} if pr else None,
            'post': archive.post_target(change),
            'report': _latest_report(d),
            'to_decide': _to_decide(d), 'to_write': _to_write(d)} | triage.summary(d)


def _latest_report(d) -> dict | None:
    from counsel_core import generated
    rep = generated.latest(d)
    if rep is None:
        return None
    return {'n': rep['n'], 'decision': rep['decision'], 'findings': len(rep['findings']),
            'post_check': generated.post_check(d)}


def _material(f) -> dict:
    """What Claude may use about one finding: the reviewer's account, and every code spot with its code."""
    from counsel_core import triage
    locs = triage.locations(f)
    return {'id': f['id'], 'level': f['level'], 'title': f['title'], 'summary': f['blurb'],
            'evidence': f.get('evidence') or [], 'reviewer_context': f.get('beyond_diff', ''),
            'spots': [{'index': i, 'file': x['file'], 'lines': [x['start_line'], x['end_line']],
                       'why': x.get('why', ''), 'on_changed_lines': x.get('in_diff', True),
                       'code': '\n'.join((x.get('snippet') or {}).get('lines', []))} for i, x in enumerate(locs)],
            'fix': f.get('fix')}


def _to_decide(d) -> list:
    """The findings left to Claude (Auto) that it decides now: in the review or not."""
    from counsel_core import triage
    found = json.loads((d / 'findings.json').read_text())
    ids = set(triage.undecided(d))
    return [_material(f) for f in found.get('findings', []) if f.get('id') in ids]


def _to_write(d) -> list:
    """The added findings whose comment Claude writes now, each with everything it may use and its brief."""
    from counsel_core import triage
    found = json.loads((d / 'findings.json').read_text())
    tri = triage.load(d)['findings']
    out = []
    for f in found.get('findings', []):
        t = tri.get(f.get('id')) or {}
        if not t.get('added'):
            continue
        h = triage.how(f, t)
        if not h['pending']:
            continue
        out.append({**_material(f),
                    'spot': None if h['brief']['decides'] else h['anchor'],
                    'include_fix': None if h['brief']['decides'] else h['include_fix'],
                    **h['brief']})
    return out


@command('decided')
def cmd_decided(a):
    """Saves Claude's call on a finding left to it (Auto): --add yes or no, with a one-line reason on stdin."""
    from counsel_core import triage
    triage.decided(runs.run_dir(a.run), a.finding, a.add == 'yes', sys.stdin.read())
    return {'saved': a.finding, 'added': a.add == 'yes'}


@command('written')
def cmd_written(a):
    """Saves Claude's comment for one finding (read from stdin), and its spot and fix when it decides them."""
    from counsel_core import triage
    text = sys.stdin.read()
    fix = None if a.fix is None else a.fix == 'yes'
    triage.written(runs.run_dir(a.run), a.finding, text, anchor=a.spot, include_fix=fix)
    return {'saved': a.finding}


@command('post')
def cmd_post(a):
    return comments.post(runs.run_dir(a.run), yes=a.yes)


@command('paths')
def cmd_paths(a):
    d = paths.data_dir()
    return {'data': str(d), 'routines': str(d / 'routines'), 'skills': str(d / 'skills'),
            'settings': str(d / 'settings.toml'), 'store_skills': str(paths.local_dir('store') / 'skills')}


@command('settings')
def cmd_settings(a):
    if a.set or a.reset:
        values = {}
        for pair in a.set:
            key, sep, value = pair.partition('=')
            if not sep:
                raise ValueError(f'--set needs key=value, not {pair!r}')
            values[key.strip()] = value
        return settings.save(values, a.reset)
    if getattr(a, 'all'):
        return settings.describe()
    s = settings.save_defaults(a.mode, a.routine) if (a.mode or a.routine) else settings.load()
    return {k: s[k] for k in ('mode', 'routine')}


@command('attach')
def cmd_attach(a):
    from counsel_core import attach
    try:
        raw = json.loads(a.items)
    except json.JSONDecodeError:
        raise ValueError('--items must be JSON: a list of full paths') from None
    return attach.bundle(raw)


@command('auto')
def cmd_auto(a):
    """Automatic review policies, read only, and their log; policies are made and switched on in the app.
    run: what the page server starts for one request (the review, then the post step)."""
    from counsel_core import auto
    if a.action == 'list':
        return {'policies': auto.all_policies(), 'daily_limit': auto.daily_limit(),
                'started_today': auto.started_today(), 'running': auto.running()}
    if a.action == 'log':
        return {'log': auto.read_log(a.limit)}
    if not (a.policy and a.key):
        raise ValueError('auto run needs --policy and --key')
    try:
        return auto.run(a.policy, a.key)
    except auto.Busy as e:
        return {'skipped': str(e)}


@command('implementation-default')
@command('build-default')  # the old name
def cmd_build_default(a):
    from counsel_core import builds
    return {'routine': builds.default(os.getcwd())}


@command('create')
def cmd_create(a):
    if a.action == 'kinds':
        return {'kinds': kinds.listing()}
    if a.action == 'existing':
        return {'existing': kinds.existing(a.kind)}
    if a.action == 'show-skill':
        if not a.name:
            raise ValueError('create show-skill needs --name')
        return create.show_skill(a.name)
    if a.draft is None:
        raise ValueError(f'create {a.action} needs --draft <json>')
    draft = json.loads(a.draft)
    if a.kind:
        return kinds.check(a.kind, draft) if a.action == 'check' else kinds.save(a.kind, draft)
    if a.action == 'check':
        return {'problems': create.check(draft)}
    return create.save(draft)


@command('store')
def cmd_store(a):
    from counsel_core import store
    if a.action == 'build-index':
        if not a.target:
            raise ValueError('store build-index needs the store folder, like Store/counsel-review')
        return store.write_index(a.target, check=a.check)
    if a.action == 'check':
        if not a.target:
            raise ValueError('store check needs the store folder, like Store/counsel-review')
        problems = store.check_folder(a.target, main=a.main)
        return {'ok': not problems, 'problems': problems, 'flags': store.flags(a.target, main=a.main)}
    if a.action == 'list':
        return store.listing(installed_only=a.installed)
    if a.action == 'update':
        return store.update(a.target, yes=a.yes, force=a.force)
    if not a.target:
        raise ValueError(f'store {a.action} needs an item, like skill/accessibility')
    kind, name = store.parse_key(a.target)
    if a.action == 'show':
        return store.show(kind, name)
    if a.action == 'install':
        return store.install(kind, name, yes=a.yes)
    if a.action == 'remove':
        return store.remove(kind, name, force=a.force, with_skills=[x for x in (a.with_skills or '').split(',') if x])
    if a.action == 'publish':
        if not a.into:
            raise ValueError('store publish needs --into: the folder of your clone of Claude-DLC')
        return store.publish(kind, name, a.into, a.author, version=a.version)
    if a.action == 'copy':
        if not a.new_name:
            raise ValueError('store copy needs the new name: store copy skill/accessibility my-accessibility')
        return store.copy(kind, name, a.new_name)
    raise ValueError(f'unknown store action {a.action!r}')


@command('gate')
def cmd_gate(a):
    """A self review that a script waits for (Orchestra's review stage): runs it in a Claude Code run of its own,
    with the model pinned and the session kept, and prints the findings."""
    from counsel_core import gate
    s = settings.load()
    return gate.run(Path(a.repo).resolve(), a.base, a.routine or s['routine'], context=a.context,
                    skills=[x.strip() for x in (a.skills or '').split(',') if x.strip()] or None,
                    previous=getattr(a, 'from'), carry=a.carry, model=a.model, session_id=a.session_id,
                    timeout=a.timeout)


@command('cleanup')
def cmd_cleanup(a):
    return runs.finish(a.run)


def _review_arguments(st) -> None:
    """What a review is started with: by `start` in a session, and by `pack-start` on the engine."""
    st.add_argument('--mode', choices=['self', 'peer'])
    st.add_argument('--target')
    st.add_argument('--routine')
    st.add_argument('--output', help=argparse.SUPPRESS)  # gone: every review opens in the app; ignored
    st.add_argument('--base')
    st.add_argument('--cwd', default='.')
    st.add_argument('--repo', help='the repository to review, when not the one --cwd is in')
    st.add_argument('--clone', action='store_true', help="peer mode with no local copy: clone the PR/MR link's repository")
    st.add_argument('--keep-clone', action='store_true', help='with --clone: keep the clone after the review (deleted by default)')
    st.add_argument('--diff-only', action='store_true', help='peer mode with no local copy: review only the diff, fetched from the forge')
    st.add_argument('--context', action='append', default=[], help='a folder or file the reviewers read as extra context (repeat it)')
    st.add_argument('--skills', help="the skills to run, comma-separated, in place of the routine's")
    st.add_argument('--from', help='the review this one is run again from')
    st.add_argument('--carry', action='store_true', help="give the reviewers the earlier review's findings, your calls and its posts")
    st.add_argument('--others', choices=['read', 'judge'], help="other people's PR/MR comments: read them as context, or also judge each")


def parser():
    p = argparse.ArgumentParser(prog='counsel.py')
    sub = p.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('routines')
    r.add_argument('action', choices=['list', 'show'])
    r.add_argument('name', nargs='?')
    sub.add_parser('skills')
    sub.add_parser('inbox')
    sub.add_parser('paths')
    sub.add_parser('git', help='read-only git for review agents (see safegit)').add_argument('args', nargs='*')
    st = sub.add_parser('start')
    _review_arguments(st)
    ps = sub.add_parser('pack-start', help="start a review on Orchestra's engine")
    _review_arguments(ps)
    ps.add_argument('--session', help="the calling Claude Code session's id")
    pw = sub.add_parser('pack-wait')
    pw.add_argument('--run', required=True, help="the engine's run id, from pack-start")
    pw.add_argument('--wait', type=float, default=540, help='seconds to wait in this call')
    sub.add_parser('pack-stop').add_argument('--run', required=True)
    sub.add_parser('judged', help="check the judge's verdicts on other people's comments").add_argument('--run', required=True)
    ph = sub.add_parser('phase')
    ph.add_argument('--run', required=True)
    ph.add_argument('--phase', required=True)
    ph.add_argument('--total', type=int)
    ph.add_argument('--done', type=int)
    i = sub.add_parser('info', help="the app's address on this computer and on your phone, as text")
    i.add_argument('--desktop', help="this computer's address, from the running server")
    s = sub.add_parser('state')
    s.add_argument('--cwd', default='.')
    s.add_argument('--latest', action='store_true', help='the newest recent review of any repository')
    sub.add_parser('status').add_argument('--run', required=True)
    for name in ('cleanup', 'check', 'findings'):
        sub.add_parser(name).add_argument('--run', required=True)
    cm = sub.add_parser('comments')
    cm.add_argument('--run', required=True)
    cm.add_argument('--picked', action='store_true', help='only the findings added in the app, with their notes')
    cm.add_argument('--report', action='store_true', help="the latest generated report's findings not posted before")
    sub.add_parser('report', help='generate the report from the choices in the app').add_argument('--run', required=True)
    sub.add_parser('picked').add_argument('--run', required=True)
    dc = sub.add_parser('decided', help="Claude's call on a finding left to it (Auto); a one-line reason on stdin")
    dc.add_argument('--run', required=True)
    dc.add_argument('--finding', required=True)
    dc.add_argument('--add', required=True, choices=('yes', 'no'))
    wr = sub.add_parser('written', help="Claude's comment for one finding, on stdin")
    wr.add_argument('--run', required=True)
    wr.add_argument('--finding', required=True)
    wr.add_argument('--spot', type=int, help='when Claude decides: the index of the code spot')
    wr.add_argument('--fix', choices=['yes', 'no'], help='when Claude decides: whether the fix goes')
    po = sub.add_parser('post')
    po.add_argument('--run', required=True)
    po.add_argument('--yes', action='store_true', help='only after the user agreed to the draft')
    se = sub.add_parser('settings', help='show the defaults; with flags, save them')
    se.add_argument('--mode', choices=['self', 'peer'])
    se.add_argument('--routine')
    se.add_argument('--output', help=argparse.SUPPRESS)  # gone; ignored
    se.add_argument('--all', action='store_true', help='every setting and review skill, for the settings pane')
    se.add_argument('--set', action='append', default=[], metavar='KEY=VALUE')
    se.add_argument('--reset', action='append', default=[], metavar='KEY')
    at = sub.add_parser('attach', help="read attached folders and files into one block for a prompt")
    at.add_argument('action', choices=['read'])
    at.add_argument('--items', required=True, help='the attachments as JSON: ["/full/path", ...] or [{"path": ...}]')
    au = sub.add_parser('auto', help='automatic review policies (made in the app) and their log')
    au.add_argument('action', choices=['list', 'log', 'run'])
    au.add_argument('--policy')
    au.add_argument('--key', help='run: the review request, as the app lists it')
    au.add_argument('--limit', type=int, default=200)
    sub.add_parser('implementation-default', aliases=['build-default'],
                   help='the implementation routine an implementation with none named starts on')
    cr = sub.add_parser('create', help='what Create can make (see counsel_core/kinds.py): list, check or save a draft')
    cr.add_argument('action', choices=['kinds', 'existing', 'check', 'save', 'show-skill'])
    cr.add_argument('--kind', help='which kind of thing the draft is, from create kinds')
    cr.add_argument('--draft', help='the draft as JSON: {"skills": [...], "routine": {...} or null}')
    cr.add_argument('--name')
    so = sub.add_parser('store', help='the counsel-review store: browse, install, update, remove; and its index')
    so.add_argument('action', choices=['list', 'show', 'install', 'update', 'remove', 'copy', 'publish', 'build-index', 'check'])
    so.add_argument('target', nargs='?', help='an item, like skill/accessibility; build-index and check: the store folder')
    so.add_argument('new_name', nargs='?', help='copy: the name of your copy')
    so.add_argument('--installed', action='store_true', help='list: only what is installed')
    so.add_argument('--yes', action='store_true', help='install, update: only after reading every file it shows')
    so.add_argument('--force', action='store_true', help='update: replace your edits; remove: even while a routine uses it')
    so.add_argument('--into', help='publish: your clone of Claude-DLC, where the file is prepared')
    so.add_argument('--author', help='publish: the name to publish under, such as your GitHub handle')
    so.add_argument('--version', help='publish: the version (default 1.0.0, or the next minor version for an update)')
    so.add_argument('--with-skills', help='remove a routine: also these skills that came with it, comma-separated')
    so.add_argument('--check', action='store_true', help='build-index: fail when store.json is out of date')
    so.add_argument('--main', help='check: the store folder as it is on main, to compare versions against')
    ga = sub.add_parser('gate', help='run a self review and wait for it (for scripts such as Orchestra)')
    ga.add_argument('--repo', required=True, help='the repository whose change is reviewed')
    ga.add_argument('--base', required=True, help='the commit or branch the change is compared against')
    ga.add_argument('--routine')
    ga.add_argument('--context', action='append', default=[], help='a folder or file the reviewers read as extra context')
    ga.add_argument('--skills', help="the skills to run, comma-separated, in place of the routine's")
    ga.add_argument('--from', help='the review this one is run again from')
    ga.add_argument('--carry', action='store_true', help="give the reviewers the earlier review's findings")
    ga.add_argument('--model', help='the model the review runs on (its reviewers inherit it)')
    ga.add_argument('--session-id', help="the review's Claude Code session id, to price it later")
    ga.add_argument('--timeout', type=int, default=3600, help='seconds before the review is stopped')
    rd = sub.add_parser('render')
    rd.add_argument('--run', required=True)
    rd.add_argument('--output', choices=['session', 'md'], default='session', help='md: write the Markdown file')
    rd.add_argument('--picked', action='store_true', help='only the findings added in the app, with their notes')
    rd.add_argument('--report', action='store_true', help='the latest generated report')
    return p, sub


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        if os.environ.get('COUNSEL_AUTO') == '1' and argv and argv[0] not in UNATTENDED:
            raise ValueError(f'counsel {argv[0]} is not allowed in a review that runs on its own')
        if argv and argv[0] == 'git':  # not argparse's: its options belong to git, and it prints git's own output
            print(safegit.run(argv[1:]))
            return 0
        p, _ = parser()
        a = p.parse_args(argv)
        out = COMMANDS[a.cmd](a)
        if a.cmd == 'store' and a.action == 'check' and not out['ok']:
            print(json.dumps(out, indent=2, ensure_ascii=False))
            return 1
    except SystemExit:
        raise
    except Exception as e:  # every failure is reported as JSON for the skill to relay
        print(json.dumps({'error': str(e)}))
        return 1
    print(out if isinstance(out, str) else json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
