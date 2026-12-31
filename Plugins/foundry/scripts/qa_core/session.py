"""The QA run: plan, plan check, set up, drive, decide, findings, report, clean up; and the replay of a saved one,
with no model. Whatever is unclear is `could not check`."""
from __future__ import annotations

import functools
import json
import os
import secrets
import sys
import tempfile
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import (QaError, Stopped, axe, config, drive, findings, gate, library, model, network, observe, plan, purchase,
               record, replay, report, sim, smoke, source, sweep, verdict)
from .run import Run

_ASK_RUN = 'QA builds {} and runs its app on this Mac as you: the build and the app can read your files. '
RUN_LINE = _ASK_RUN + 'A yes covers every working copy of this repository on this Mac.'
# for a folder its repository does not vouch for (a submodule, a `.git` that points elsewhere)
FOLDER_LINE = _ASK_RUN + 'A yes covers this folder only.'
NETWORK_LINE = "{} uses the network and declares no test setup: QA's taps could change real data."


def _consent_file() -> Path:
    """The folders a yes was given for, each for itself alone."""
    return record.qa_dir() / 'consent.json'


def _repos_file() -> Path:
    """The repositories a yes was given for, by their shared git folder."""
    return record.qa_dir() / 'consent-repos.json'


def _allowed(file: Path) -> list:
    try:
        data = json.loads(file.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return [p for p in data if isinstance(p, str)] if isinstance(data, list) else []


def _named(file: Path, base: Path, prefix: str = '') -> Path:
    """The path a git link file names, relative to `base`. OSError or ValueError when it names none."""
    text = file.read_text(encoding='utf-8').rstrip('\r\n')
    if not text.startswith(prefix) or not text[len(prefix):]:
        raise ValueError(f'{file.name} names no path')
    return (base / text[len(prefix):]).resolve()


def _repository(root: Path) -> str | None:
    """The shared git folder of the repository `root` is a working copy of, when the repository itself vouches for it:
    it is `root/.git`, or it has a worktree entry that points back to `root/.git`. Else None: a `.git` can name any
    folder, so what only the project says is not enough."""
    dot = root / '.git'
    try:
        if dot.is_symlink():
            return None
        if dot.is_dir():
            if os.path.lexists(dot / 'commondir'):
                return None
            shared = dot.resolve()
        else:
            own = _named(dot, root, 'gitdir: ')
            shared = _named(own / 'commondir', own)
            if own.parent != shared / 'worktrees' or _named(own / 'gitdir', own) != dot.resolve():
                return None
        # and git, which does the cloning, has to mean the same repository
        return str(shared) if source.common_dir(root) == shared else None
    except (OSError, ValueError):
        return None


def _consented(root: Path) -> bool:
    if str(root) in _allowed(_consent_file()):
        return True
    shared = _repository(root)
    return shared is not None and shared in _allowed(_repos_file())


def allow(project) -> str:
    """Records the user's yes to building and running this project: for every working copy of its repository, or
    for the folder alone when the repository does not vouch for it."""
    root = source.toplevel(Path(project).resolve())
    shared = _repository(root)
    file = _repos_file() if shared else _consent_file()
    smoke.write_json(file, sorted({*_allowed(file), shared or str(root)}))
    return str(root)


def _cap(value) -> Decimal:
    try:
        cap = Decimal(str(value))
    except InvalidOperation:
        raise QaError('the cap must be a number above 0') from None
    if not cap.is_finite() or cap <= 0:
        raise QaError('the cap must be a number above 0')
    return cap


def qa(project, ticket, commit: str = 'HEAD', config_file=None, out=None, max_usd=None, allow_network: bool = False,
       asked: bool = False) -> dict:
    """One run. Every error becomes `could not check` with a reason; only Stopped is raised."""
    def body(result, state):
        _qa(result, state, project, ticket, commit, config_file, max_usd, allow_network, asked)

    return _outcome(body, project, ticket, out)


def rerun(project, ticket, commit: str = 'HEAD', config_file=None, out=None, allow_network: bool = False,
          asked: bool = False, screens: bool = False) -> dict:
    """Runs the ticket's replay file again. No model is called. Errors and results are as for `qa`. With `screens`, the
    ticket's screen tests are walked too, on the same build; they are listed apart and change no criterion."""
    def body(result, state):
        _rerun(result, state, project, ticket, commit, config_file, allow_network, asked, screens)

    return _outcome(body, project, ticket, out)


def _outcome(body, project, ticket, out) -> dict:
    started = time.monotonic()
    result = {'run': None, 'commit': None, 'project': Path(project).resolve().name, 'ticket': str(ticket),'status': verdict.UNSURE, 'ask': None, 'line': None,
              'reason': None, 'criteria': [], 'findings': [], 'unnamed': [], 'cost': None, 'problems': [],
              'seconds': 0, 'report': None, 'gate': None, 'replay': None, 'replayed': None, 'sweep': None,
              'checkable': None, 'launch': None, 'screens': None, 'screens_saved': None}
    state = {'out': Path(out).absolute() if out else None, 'budget': None, 'replay': None, 'screens': None,
             'record': None}
    try:
        body(result, state)
    except Stopped:
        raise
    except purchase.SheetUp as e:
        result['reason'] = str(e)
    except Exception as e:  # whatever went wrong, what has no verdict yet was not checked
        result['reason'] = str(e) or type(e).__name__
    if result['ask']:
        result['status'] = 'ask'
        return result
    for entry in result['criteria']:
        entry['reason'] = entry['reason'] or result['reason'] or 'it was not reached'
    for entry in result['screens'] or []:
        entry['reason'] = entry['reason'] or result['reason'] or 'it was not reached'
    verdicts = [entry['verdict'] for entry in result['criteria']]
    if verdict.FAIL in verdicts and result['reason'] != purchase.SHEET_UP:
        result['status'] = verdict.FAIL
    elif verdicts and all(v == verdict.PASS for v in verdicts) and not result['reason']:
        result['status'] = verdict.PASS
    if state['budget']:
        result['cost'] = state['budget'].summary()
    result['seconds'] = round(time.monotonic() - started, 1)
    if state['replay']:
        try:
            result['replay'] = replay.save(result, **state['replay'])
        except Exception as e:  # the verdicts stand without it
            result['problems'].append(f'the replay file could not be written: {e}')
    if state['screens']:
        try:
            result['screens_saved'] = library.save_screens(result, **state['screens'])
        except Exception as e:  # the verdicts stand without them
            result['problems'].append(f'the screen tests could not be written: {e}')
    if state['record'] and result['criteria']:
        try:
            library.note(result, *state['record'])
        except Exception as e:  # the verdicts stand without it
            result['problems'].append(f'the result could not be noted: {e}')
    try:
        report.write(result, _folder(state))
    except OSError as e:
        result['problems'].append(f'the report could not be written: {e}')
    return result


def _folder(state: dict) -> Path:
    if state['out'] is None:
        record.private_dir(record.qa_dir() / 'reports')
        state['out'] = record.qa_dir() / 'reports' / secrets.token_hex(8)
    if not state['out'].exists():
        record.private_dir(state['out'])
    return state['out']


def _ready(result, project, ticket, commit, config_file, asked) -> tuple | None:
    """What a run and a replay need before anything is built: `(root, cfg, ticket file, criteria's words)`, with the
    result's criteria filled in; None when the user has to be asked first."""
    why = smoke.why_not(axe.state())
    if why:
        raise QaError(why)
    root = source.toplevel(Path(project).resolve())
    result['project'] = root.name  # the repository's folder, when a folder inside it was given
    if not asked and not _consented(root):
        result.update(ask='run', line=(RUN_LINE if _repository(root) else FOLDER_LINE).format(root))
        return None
    cfg = config.load(root, config_file)
    # what the app is launched with, as the settings say; names only: a value may be a secret
    result['launch'] = {'args': config.shown_args(cfg.launch_args), 'env': sorted(cfg.launch_env)}
    result['commit'] = source.resolve(root, commit)
    ticket_file = plan.ticket_path(root, ticket)
    words = plan.ticket_criteria(ticket_file)
    result['criteria'] = [{'id': f'c{n:02d}', 'text': text, 'verdict': verdict.UNSURE, 'reason': None,
                           'evidence': [], 'screenshot': None, 'steps': [], 'observed': None, 'opinion': None}
                          for n, text in enumerate(words, 1)]
    return root, cfg, ticket_file, words


def _network_asked(result, root, cfg, allow_network) -> bool:
    """Whether the user has to be asked about an app that uses the network."""
    app = cfg.scheme or root.name
    with tempfile.TemporaryDirectory() as temporary:  # the commit is looked at before anything of it runs
        src = Path(temporary) / 'src'
        source.clone(root, result['commit'], src)
        found = network.uses(src)
    if found and not cfg.test_data and not allow_network:
        result.update(ask='network', app=app, found=found, line=NETWORK_LINE.format(app))
        return True
    return False


def _on_slot(one, root, result, work) -> None:
    """`work()` while the run holds a slot; its simulator is gone before the slot is."""
    with gate.slot(f'foundry-qa-{one.id}', os.getpid(), one.cfg.load_wait_seconds, project=root) as held:
        result['gate'] = held
        try:
            work()
        finally:
            one.release_simulator()


def _simulator(one, built) -> str:
    """The run's simulator, with a tap tried on it and the app installed. Returns the app's bundle id."""
    one.make_simulator()
    if not smoke.check_tap(one, built['check']):
        raise QaError(smoke.NO_EFFECT)
    one.on_device(sim.install, built['app'])
    return built['bundle']


def _qa(result, state, project, ticket, commit, config_file, max_usd, allow_network, asked) -> None:
    ready = _ready(result, project, ticket, commit, config_file, asked)
    if not ready:
        return
    root, cfg, ticket_file, words = ready
    state['record'] = (root, ticket_file)
    cap = _cap(cfg.max_usd if max_usd is None else max_usd)
    app = cfg.scheme or root.name
    if _network_asked(result, root, cfg, allow_network):
        return

    out = _folder(state)
    budget = state['budget'] = model.Budget(cap)
    ask = functools.partial(model.call, model=gate.model_id(root))
    entries, failed = plan.make_plan(budget, ask, words, app)
    reasons = {}
    for entry in entries:
        why = failed or (plan.guard(entry) if plan.planned(entry) else 'there is no plan for it')
        if why:
            reasons[entry['id']] = why
    reasons |= plan.check_plan(budget, ask, [e for e in entries if e['id'] not in reasons and not e.get('picture')])
    smoke.write_json(out / 'plan.json', {'criteria': [e | {'reason': reasons.get(e['id'])} for e in entries]})
    for entry in result['criteria']:
        entry['reason'] = reasons.get(entry['id'])
    result['checkable'] = plan.checkable(entries, reasons)  # said before anything is built or driven
    print(f'qa: {result["checkable"]["line"]}', file=sys.stderr, flush=True)
    saving = state['replay'] = {'root': root, 'ticket': ticket_file, 'words': words, 'bundle': None,
                                'planned': {e['id']: e for e in entries}, 'ran': {}}

    seen = findings.Visits(findings.Findings(), out)
    state['screens'] = {'root': root, 'ticket': ticket_file, 'saving': saving, 'seen': seen}
    driver = drive.Driver(budget, ask, cfg.max_steps)
    # one the plan ruled out gets no driving call and no time on a screen
    drivable = [(e, r) for e, r in zip(entries, result['criteria']) if e['id'] not in reasons]
    one = Run(root, result['commit'], cfg, out)
    stopped = False
    try:
        with one:
            result['run'] = one.id
            built = smoke.prepare(one, True)
            saving['bundle'] = built['bundle']
            if drivable:
                _on_slot(one, root, result, lambda: _on_simulator(
                    one, built, drivable, driver, seen, result, saving['ran']))
    except (Stopped, KeyboardInterrupt, purchase.SheetUp):
        stopped = True
        result['findings'] = seen.findings.listed()
        raise
    finally:
        result['problems'] += one.problems
        result['taps'] = one.taps.summary()
        if not stopped:  # a stop ends the run at once: no more calls to the model
            _conclude(result, entries, reasons, driver, seen, budget, ask)


def _on_simulator(one, built, drivable, driver, seen, result, ran) -> None:
    bundle, first, paths = _simulator(one, built), None, []
    for entry, out in drivable:
        try:
            run_plan = plan.run_plan(entry)
            action = entry.get('action')
            if plan.uses_first_screen(run_plan):
                if first is None:
                    first = observe.first_screen(one, bundle, one.cfg)
                run_plan = plan.first_screen(run_plan, first)
                if run_plan is None:
                    out['reason'] = 'the first screen has no heading or no button to know it by'
                    continue
                out['observed'] = {k: run_plan[k] for k in ('start', 'screen', 'expect') if k in run_plan}
            ran[entry['id']] = run_plan  # the driver writes the way it took into it, as `go`
            _criterion(one, bundle, entry, run_plan, action, driver, seen, out, paths, result['unnamed'])
        except Stopped:
            raise
        except Exception as e:  # one that fails leaves the others
            out['verdict'], out['reason'] = verdict.UNSURE, str(e) or type(e).__name__
    findings.explore(one, bundle, one.cfg, paths, one.out, seen)
    result['sweep'] = sweep.run(one, built, bundle, seen)


def _rerun(result, state, project, ticket, commit, config_file, allow_network, asked, screens=False) -> None:
    ready = _ready(result, project, ticket, commit, config_file, asked)
    if not ready:
        return
    root, cfg, ticket_file, words = ready
    state['record'] = (root, ticket_file)
    key = replay._ticket_key(root, ticket_file)
    if library.undecided(root, key):
        result.update(ask='copy', line=library.copy_line([key]))
        return
    tests = None
    if screens:
        try:
            tests = library.screen_tests(root, ticket_file)
        except QaError as e:  # the criteria are run all the same
            result['problems'].append(str(e))
    data, without = None, None
    try:
        data = replay.load(root, ticket_file, words, library._files(root, key)[library.CRITERIA])
    except QaError as e:
        if not tests:
            raise
        without = str(e)  # there are screen tests to walk
    result['replayed'] = {k: (data or tests)[k] for k in ('file', 'commit')}
    walks = []
    if tests:
        result['screens'] = []
        for test in tests['screens']:
            why = library.refused_screen(test)
            out = {'screen': str(test.get('screen')), 'verdict': verdict.UNSURE,
                   'reason': f'not run: {why}' if why else None}
            result['screens'].append(out)
            if not why:
                walks.append((test, out))
    runnable = []
    for out in result['criteria']:
        if data is None:
            out['reason'] = without
            continue
        saved = data['saved'].get(out['id'])
        if saved is None:
            out['reason'] = f'not in the replay file: {data["left_out"][out["id"]]}'
            continue
        why = replay.refused(saved, cfg.max_steps)
        if why:
            out['reason'] = f'not run: {why}'
        else:
            runnable.append((saved, out))
    if _network_asked(result, root, cfg, allow_network):
        return

    seen = findings.Visits(findings.Findings(), _folder(state))
    one = Run(root, result['commit'], cfg, state['out'])
    try:
        with one:
            result['run'] = one.id
            built = smoke.prepare(one, True)
            if data and built['bundle'] != data['bundle_id']:
                raise QaError(f'the replay file is of the app {data["bundle_id"]}, and this one is {built["bundle"]}')
            if walks and built['bundle'] != tests['bundle_id']:
                for _, out in walks:
                    out['reason'] = f'not run: it is of the app {tests["bundle_id"]}, and this one is {built["bundle"]}'
                walks = []
            if runnable or walks:
                _on_slot(one, root, result, lambda: _again(one, built, runnable, seen, result, walks))
    finally:
        result['problems'] += one.problems + seen.skipped
        result['findings'] = seen.findings.listed()
        result['taps'] = one.taps.summary()


def _again(one, built, runnable, seen, result, walks=()) -> None:
    """The saved criteria, each on its saved way, then the screen tests. Nothing else is explored."""
    bundle = _simulator(one, built)
    for saved, out in runnable:
        try:
            _saved_criterion(one, bundle, saved, seen, out, result['unnamed'])
        except Stopped:
            raise
        except Exception as e:  # one that fails leaves the others
            out['verdict'], out['reason'] = verdict.UNSURE, str(e) or type(e).__name__
    for test, out in walks:
        try:
            out['verdict'], out['reason'] = library.walk(one, bundle, one.cfg, test, one.out / 'screen-test.png')
        except Stopped:
            raise
        except Exception as e:  # one that fails leaves the others
            out['verdict'], out['reason'] = verdict.UNSURE, str(e) or type(e).__name__


def _saved_criterion(one, bundle, saved, seen, out, unnamed) -> None:
    """A criterion of a replay file, run again; where something it names is not there, the test may be old."""
    run_plan = replay.run_plan(saved)
    traces = _criterion(one, bundle, saved, run_plan, None, None, seen, out, [], unnamed)
    library.ask_if_old(out, any(library.not_found(run_plan, trace) for trace in traces))


def _criterion(one, bundle, entry, run_plan, action, driver, seen, out, paths, unnamed) -> list:
    """One criterion. With no `driver`, the way in `run_plan['go']` is taken again. Returns the attempts' traces."""
    if driver:
        driver.begin(entry.get('goal') or '', action)
    told, traces = len(driver.instructions) if driver else 0, []
    answer = observe.criterion(one, bundle, run_plan, driver=driver, traces=traces,
                               shoot=lambda read, way: seen.visit(one, read['elements'], way))
    out.update(answer)
    shot = out['screenshot']
    for trace in traces:
        seen.findings.trace(trace, run_plan, shot)
    for screen, text in driver.instructions[told:] if driver else []:
        seen.findings.instruction(screen, text, shot)
    if not traces:
        return []
    out['steps'] = [{'phase': s['phase'], 'step': s['step'], 'done': s['done']} for s in traces[0]['steps']]
    for s in traces[0]['steps']:
        sel = verdict.target(s['step'])
        if sel:
            state, index = verdict.match(s['read'], sel)
            element = s['read']['elements'][index] if index is not None else None
            if element and not element.get('id'):
                name = (f'{element.get("type")} {element.get("label")!r} on '
                        f'{findings.screen_name(s["read"]["elements"])!r}')
                if name not in unnamed:
                    unnamed.append(name)
    # every screen on the way is explored, whether or not the starting state was confirmed
    done = [s['step'] for s in traces[0]['steps'] if s['phase'] == 'go' and s['done']]
    for n in range(1, len(done) + 1):
        if done[:n] not in paths:
            paths.append(done[:n])
    return traces


def _conclude(result, entries, reasons, driver, seen, budget, ask) -> None:
    """Looking at the screenshots needs no simulator."""
    pictures = [e for e in entries if e.get('picture') is True and e['id'] not in reasons]
    missed = set()
    if seen.shots:
        looked = findings.look(budget, ask, seen.shots, pictures)
        _seen_by_model(seen, looked)
        missed = set(looked['missed'])
        for out in result['criteria']:
            out['opinion'] = looked['notes'].get(out['id'])
        result['problems'] += [f'not looked at: {s}' for s in looked['not_looked']]
    _look_at_sweep(result, seen, budget, ask, missed)
    result['findings'] = seen.findings.listed()
    result['problems'] += seen.skipped


def _seen_by_model(seen, looked: dict) -> None:
    for f in looked['findings']:
        seen.findings.pictured(**f)
    for screen, text in looked['instructions']:
        seen.findings.instruction(screen, text)


def _look_at_sweep(result, seen, budget, ask, missed: set) -> None:
    """The sweep's screenshots, after the run's own, so that a cap reached costs these. Each entry says whether its
    picture was looked at. `missed` are the run's own that were not."""
    checked = (result['sweep'] or {}).get('checked') or []
    # what only another size shows comes first; the iPhone's light and dark are mostly in the run's own already
    order = ('duo-closed', 'iphone-large', 'duo-open', 'iphone')
    wanted = sorted((c for c in checked if not c.get('run_picture')),
                    key=lambda c: next(n for n, p in enumerate(order) if c['variant'].startswith(p)))
    unseen = {}
    if wanted:
        looked = findings.look(budget, ask, [{'screen': c['screen'], 'mode': c['variant'], 'variant': c['variant'],
                                              'file': c['screenshot']} for c in wanted], [])
        _seen_by_model(seen, looked)
        unseen = set(looked['missed'])
        if unseen:
            result['problems'].append(f'screenshots of the sweep not looked at: {len(unseen)}, the first: '
                                      f'{looked["not_looked"][0]}')
    for c in checked:
        had = c.get('run_picture')
        c['looked'] = had not in missed if had else c['screenshot'] not in unseen
