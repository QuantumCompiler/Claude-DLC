"""After a run has driven: the screens it reached, again, on other sizes and appearances. No criterion is judged here.
Of each screen and variant the elements read and a screenshot are kept, and plain code looks for missing labels,
overlapping buttons, text to a tester and a crash on the way; a model looks at the screenshots later. Each tab and
segment of those screens is opened first, never one that looks risky, and what comes up is revisited too. Nothing else
is tapped but the way there, so buttons that do nothing and dead ends are not tried here. What could not be shown is listed as not
checked, with the reason, and gives no finding. No model is called here. The simulators are the run's own, one at a
time, and are deleted, so no setting is restored.

The forms of AXe's `settings` and `hinge` are in the two `AXE_` functions. A setting falls back to `simctl`, and
nothing is taken as set because a command said so (a setting is read back, and a Duo's posture is told from the pixel
size of the screenshot, which is the size of the display that is lit).

What the sweep sees is turned into findings as section 2 of docs/foundry-qa-design.md describes."""
from __future__ import annotations

import os
import struct
import subprocess
import time
from collections import Counter
from pathlib import Path

from . import QaError, Stopped, axe, findings, observe, purchase, sim, smoke

WAIT_AFTER_MODE, WAIT_AFTER_HINGE = 1.0, 2.0
MOST_SCREENS = 20
MOST_OPENED = 12  # states that tabs and segments add to the screens revisited
LARGE_TEXT = 'accessibility-extra-large'
NORMAL_VARIANTS = ('iphone-light', 'iphone-dark')
LARGE_VARIANTS = ('iphone-large-text',)
DUO_VARIANTS = ('duo-closed-light', 'duo-closed-dark', 'duo-open-light', 'duo-open-dark')
VARIANTS = NORMAL_VARIANTS + LARGE_VARIANTS + DUO_VARIANTS
ERRORS = (QaError, OSError, subprocess.SubprocessError)


class _Ended(QaError):
    """The app ended after a step of the way."""

    def __init__(self, screen: str, step: dict):
        super().__init__('the screen could not be reached again: the app ended on the way')
        self.screen, self.step = screen, step


def AXE_SETTING(name: str, value: str) -> tuple:  # `axe settings set --appearance|--text-size <value>`
    return 'settings', 'set', {'appearance': '--appearance', 'content-size': '--text-size'}[name], value


def AXE_HINGE(state: str) -> tuple:  # `axe hinge set closed|open`
    return 'hinge', 'set', state


def _set(run, name: str, value: str) -> None:
    """Sets `appearance` or `content-size`, with AXe or else simctl, and reads it back."""
    write, read = {'appearance': (sim.appearance, sim.appearance_now),
                   'content-size': (sim.content_size, sim.content_size_now)}[name]
    try:
        run.axe().run(*AXE_SETTING(name, value))
    except QaError:
        pass  # simctl does it below
    if run.on_device(read) != value:
        run.on_device(write, value)
    time.sleep(WAIT_AFTER_MODE)
    now = run.on_device(read)
    if now != value:
        raise QaError(f'the {name} {value} did not take: the simulator says {now!r}')


def _hinge(run, state: str) -> None:
    run.axe().run(*AXE_HINGE(state))
    time.sleep(WAIT_AFTER_HINGE)  # what the move answers may still name the screen before it


def _plain_title(before: list, now: list, name: str) -> bool:
    """Whether `now` has the title `name` as plain text, as a Duo may give it after a hinge move or an appearance
    change: the highest text on screen says it, and there is no heading that `before` did not have."""
    headings = {e.get('label') for e in before if e.get('type') == 'Heading'}
    if any(e.get('type') == 'Heading' and e.get('label') not in headings for e in now):
        return False
    texts = [e for e in now[1:] if e.get('type') in ('Heading', 'StaticText') and e.get('on_screen') and e.get('label')]
    return bool(texts) and str(min(texts, key=lambda e: e['frame']['y'])['label']) == name


def _same(before: list, now: list) -> bool:
    """Whether `now` shows the screen `before` was: by itself, or as one of two side by side, under its own title."""
    if _alike(before, now):
        return True
    return any(findings.pane_title(pane) == _title(before) and _alike(before, pane) for pane in findings.panes(now))


def _title(elements: list) -> str:
    """A screen's own title: its heading, or, with none (a narrow Duo may say it as plain text), its highest text."""
    name = findings.screen_name(elements)
    if any(e.get('type') == 'Heading' and e.get('label') == name for e in elements):
        return name
    return findings.pane_title(elements) or name


def _parts(screen: dict, elements: list) -> list:
    """`(elements, name)` to look at: the whole of what is up, or, where `screen` is one of two side by side, each under
    its own title."""
    beside = findings.panes(elements)
    if beside and screen.get('elements'):
        title = _title(screen['elements'])
        own = [findings.pane_title(pane) == title for pane in beside]
        if own.count(True) == 1:
            return [(pane, screen['name'] if mine else findings.pane_title(pane)) for pane, mine in zip(beside, own)]
    return [(elements, screen['name'])]


def _alike(before: list, now: list) -> bool:
    """Whether `now` is the screen `before` was, allowing that another size shows more or less of it."""
    was_on, is_on = ({str(e.get('label')): findings.chosen(e) for e in read if e.get('type') == findings.TAB}
                     for read in (before, now))
    if any(was_on[label] != is_on[label] for label in was_on.keys() & is_on.keys()):
        return False  # another tab or segment is selected: another state
    name = findings.screen_name(before)
    titled = any(e.get('type') == 'Heading' and e.get('label') == name for e in before)
    if titled:
        if any(e.get('type') == 'Heading' and e.get('label') == name for e in now):
            return True
        if not _plain_title(before, now, name):
            return False
    was, is_ = ({str(e.get('label')) for e in read[1:] if e.get('label')} for read in (before, now))
    if titled:  # the title is settled: what else is there has to agree, too
        was, is_ = was - {name}, is_ - {name}
    if not was or not is_:
        return was == is_ and (titled or findings.screen_name(now) == name)
    return len(was & is_) * 2 >= min(len(was), len(is_))


def _reach(run, bundle: str, cfg, screen: dict, shot: Path) -> list:
    """A fresh launch and the screen's way again: the elements there."""
    observe.first_screen(run, bundle, cfg)
    device = run.axe()
    for step in screen['way']:
        read = observe.read(device, {'go': [step]}, True, 0, shot, [])
        problem = observe.perform(device, step, read)
        if problem:
            raise QaError(f'the screen could not be reached again: {problem}')
        time.sleep(observe.SETTLE)
        if not run.on_device(sim.alive, bundle):
            raise _Ended(findings.screen_name(read['elements']), step)
    return _there(run, bundle, cfg, screen)


def _there(run, bundle: str, cfg, screen: dict) -> list:
    elements = observe.settled(run.axe(), cfg)
    if not run.on_device(sim.alive, bundle):
        raise QaError('the screen could not be reached again: the app ended')
    # `elements` is None for a tab or segment that is being opened: there is nothing to compare with yet
    if not elements or (screen['elements'] is not None and not _same(screen['elements'], elements)):
        raise QaError(f'the screen could not be reached again: {findings.screen_name(elements)!r} came up instead')
    return elements


def _size(elements: list) -> tuple:
    return round(elements[0]['frame']['width']), round(elements[0]['frame']['height'])


def _pixels(file: Path) -> tuple:
    """`(wide, high)` of a PNG."""
    with open(file, 'rb') as f:
        head = f.read(24)
    if head[:8] != b'\x89PNG\r\n\x1a\n' or len(head) < 24:
        raise QaError('the screenshot could not be read')
    return struct.unpack('>II', head[16:24])


def _displays(run, folder: Path) -> dict:
    """The pixel size of each of the Duo's displays, `{'closed': size, 'open': size}`, the shorter side first (a
    screen may be turned). It is the device's, whatever the app shows, so it tells the posture of a screenshot."""
    file, sizes = folder / 'sweep-posture.png', {}
    try:
        for state in ('closed', 'open'):
            _hinge(run, state)
            file.unlink(missing_ok=True)
            run.axe().screenshot(file)
            sizes[state] = tuple(sorted(_pixels(file)))
    finally:
        file.unlink(missing_ok=True)
    if sizes['closed'] == sizes['open']:
        short, long = sizes['open']
        raise QaError('it is not known that the hinge moved: the hinge did not move, or the screenshot does not show it '
                      f'({short}x{long} pixels both closed and open)')
    return sizes


def _wrong_screen(file: Path, elements: list) -> None:
    """A screenshot of another shape than the screen that was read is of the Duo's other screen."""
    wide, high = _pixels(file)
    width, height = _size(elements)
    if width and height and high and abs(wide / high - width / height) > 0.05:
        raise QaError('the screenshot is not of the screen that was read')


def _tabs(elements: list) -> list:
    return [e for e in elements if e.get('type') == findings.TAB and e.get('on_screen') and e.get('label')
            and e.get('enabled', True)]


def _tab_key(screen: dict, tab: dict) -> tuple:
    """What opening it leads to, so that it is opened once: a tab of the tab bar is the same from every screen; a
    segment belongs to the screen of its title, at its place."""
    frame = tab['frame']
    x, y = frame['x'] + frame['width'] / 2, frame['y'] + frame['height'] / 2
    for e in screen['elements']:
        if e.get('type') == 'Group' and e.get('label') == 'Tab Bar':
            bar = e['frame']
            if bar['x'] <= x <= bar['x'] + bar['width'] and bar['y'] <= y <= bar['y'] + bar['height']:
                return 'tab bar', tab['label']
    title = findings.plain(findings.screen_name(screen['elements']))
    return title, tab['label'], round(frame['x']), round(frame['y'])


class _Sweep:
    def __init__(self, run, bundle: str, screens: list, folder: Path, seen=None):
        self.run, self.bundle, self.screens, self.folder = run, bundle, screens, folder
        self.checked, self.not_checked = [], []
        self.shot = folder / 'sweep-way.png'
        self.displays = None  # `_displays` of the Duo, once it is asked
        self.found = seen.findings if seen else findings.Findings()
        self.names = seen or findings.Visits(self.found, folder)  # names the states, and takes what was left
        # the run's own screenshots serve for the iPhone's, unless its simulator is a Duo by the project's settings
        self.seen = seen if seen and 'Duo' not in str(run.device) else None

    def missed(self, variants, reason, screen=None) -> None:
        """`screen` None: every screen."""
        for one in [screen] if screen else self.screens or [{'name': None}]:
            self.not_checked += [{'screen': one['name'], 'variant': v, 'reason': str(reason)} for v in variants]

    def capture(self, screen: dict, variant: str, elements: list) -> dict:
        number = next(n for n, one in enumerate(self.screens, 1) if one is screen)
        file = self.folder / f'sweep-{number:02d}-{variant}.png'
        file.unlink(missing_ok=True)
        self.run.axe().screenshot(file)
        os.chmod(file, 0o600)
        read = file.with_suffix('.json')
        smoke.write_json(read, elements)
        return {'screen': screen['name'], 'variant': variant, 'elements': str(read), 'screenshot': str(file)}

    def check(self, screen: dict, variant: str, elements: list) -> tuple:
        """The screen that is up: its entry, and what plain code finds on it, to be kept only if the variant is. A
        picture of another screen is an error, so it gives no finding."""
        entry = self.capture(screen, variant, elements)
        _wrong_screen(Path(entry['screenshot']), elements)
        if variant in DUO_VARIANTS:
            posture = variant.split('-')[1]
            wide, high = _pixels(Path(entry['screenshot']))
            if not self.displays or tuple(sorted((wide, high))) != self.displays[posture]:
                raise QaError(f'it is not known that the Duo was {posture}: the screenshot, {wide}x{high} pixels, is not '
                              'of that display')
            entry['display'] = [wide, high]
        found = findings.Findings()
        for part, name in _parts(screen, elements):
            found.labels(part, entry['screenshot'], name)
            found.overlap(self.run.axe(), part, entry['screenshot'], name)
        if self.seen and variant in NORMAL_VARIANTS:
            had = self.seen.pictured(elements, variant.rsplit('-', 1)[1])
            if had:
                entry['run_picture'] = had
        return entry, found

    def keep(self, entry: dict, found) -> None:
        self.checked.append(entry)
        self.found.merge(found, entry['variant'])

    def reach(self, screen: dict, variant: str) -> list:
        """`_reach`; where the app ends on the way it is tried once more, and twice is a proven crash."""
        crashes, rebooted = findings.Findings(), getattr(self.run, '_rebooted', False)
        try:
            for attempt in (1, 2):
                try:
                    return _reach(self.run, self.bundle, self.run.cfg, screen, self.shot)
                except _Ended as e:
                    # a simulator that went down takes the app with it, which says nothing about the app
                    if getattr(self.run, '_rebooted', False) and not rebooted:
                        raise
                    crashes.crash(e.screen, e.step)
                    if attempt == 2:
                        raise
        finally:
            self.found.merge(crashes, variant)

    def appearances(self, screen: dict, prefix: str) -> None:
        """The screen that is up, light and dark."""
        for mode in ('light', 'dark'):
            variant = f'{prefix}-{mode}'
            try:
                _set(self.run, 'appearance', mode)
                elements = _there(self.run, self.bundle, self.run.cfg, screen)
                self.keep(*self.check(screen, variant, elements))
            except ERRORS as e:
                self.missed([variant], e, screen)

    def open_tabs(self) -> None:
        """Opens each tab and segment of the screens, and of the screens that opens, and adds every new state to the
        screens to revisit. What is not opened is said in the run's problems."""
        known = {findings.screen_id(s['elements']) for s in self.screens}
        tried = {_tab_key(s, e) for s in self.screens for e in _tabs(s['elements']) if findings.chosen(e)}
        queue, opened = list(self.screens), 0
        for screen in queue:  # it grows
            for tab in _tabs(screen['elements']):
                key = _tab_key(screen, tab)
                if key in tried:
                    continue
                tried.add(key)
                said = f'the tab or segment {tab["label"]!r} on {screen["name"]!r}'
                elements = screen['elements']
                index = next(i for i, e in enumerate(elements) if e is tab)
                if purchase.taps_of(self.run).refusal(elements, [index]):
                    continue  # it is in the report
                if findings.RISKY.search(tab['label']) or findings.RISKY.search(str(tab.get('id') or '')):
                    self.names.skipped.append(f'left untapped: {said}')
                    continue
                if opened >= MOST_OPENED:
                    self.names.skipped.append(f'not opened: {said}: only {MOST_OPENED} are')
                    continue
                step = {'tap': {'label': tab['label'], 'type': findings.TAB}}
                new = {'name': screen['name'], 'elements': None, 'way': [*screen['way'], step]}
                try:
                    elements = self.reach(new, NORMAL_VARIANTS[0])
                except Stopped:
                    raise
                except Exception as e:  # one that fails leaves the others
                    self.names.skipped.append(f'not opened: {said}: {e}')
                    continue
                tried.update(_tab_key({'elements': elements}, e) for e in _tabs(elements) if findings.chosen(e))
                if findings.screen_id(elements) in known:
                    continue
                known.add(findings.screen_id(elements))
                new.update(elements=elements, name=self.names.name_of(elements),
                           title=findings.screen_name(elements))
                self.screens.append(new)
                queue.append(new)
                opened += 1

    def normal(self) -> None:
        for screen in self.screens:
            try:
                self.reach(screen, NORMAL_VARIANTS[0])
                self.names.swept.append(screen)
                self.appearances(screen, 'iphone')
            except ERRORS as e:
                self.missed(NORMAL_VARIANTS, e, screen)

    def large(self) -> None:
        try:
            _set(self.run, 'appearance', 'light')
            _set(self.run, 'content-size', LARGE_TEXT)
        except ERRORS as e:
            self.missed(LARGE_VARIANTS, e)
            return
        for screen in self.screens:
            try:
                if any('tap_at' in s for s in screen['way']):
                    raise QaError('the screen was reached by a tap at a position, which larger text moves')
                elements = self.reach(screen, LARGE_VARIANTS[0])
                self.keep(*self.check(screen, LARGE_VARIANTS[0], elements))
            except ERRORS as e:
                self.missed(LARGE_VARIANTS, e, screen)

    def duo(self) -> None:
        unknown = None  # why the displays could not be told apart
        for screen in self.screens:
            closed_variants, open_variants = DUO_VARIANTS[:2], DUO_VARIANTS[2:]
            if any('tap_at' in s for s in screen['way']):
                self.missed(DUO_VARIANTS, 'the screen was reached by a tap at a position, which another size moves',
                            screen)
                continue
            if self.displays is None and unknown is None:
                try:
                    self.displays = _displays(self.run, self.folder)
                except ERRORS as e:
                    unknown = e
            if unknown:
                self.missed(DUO_VARIANTS, unknown, screen)
                continue
            try:
                _hinge(self.run, 'closed')
                self.reach(screen, closed_variants[0])
                self.appearances(screen, 'duo-closed')
            except ERRORS as e:
                self.missed(closed_variants, e, screen)
            try:
                _hinge(self.run, 'open')
                try:
                    _there(self.run, self.bundle, self.run.cfg, screen)  # read again after the move
                except QaError:
                    self.reach(screen, open_variants[0])
                self.appearances(screen, 'duo-open')
            except ERRORS as e:
                self.missed(open_variants, e, screen)


def _on_new(run, check, device: str | None, runtime: str, bundle_app) -> None:
    """Another simulator of the run's own in place of the one it has, proven to take a tap, with the app."""
    run.release_simulator()
    if run.record['sim']:
        raise QaError('the simulator before it could not be removed')
    run.make_simulator(device, runtime)
    if not smoke.check_tap(run, check):
        raise QaError(smoke.NO_EFFECT)
    run.on_device(sim.install, bundle_app)


def _screens(seen) -> tuple:
    """`(screens to revisit, not checked)` from what the run visited."""
    first, more, names, left = [], [], set(), []

    def not_revisited(found, why):
        left.extend({'screen': found['name'], 'variant': v, 'reason': why} for v in VARIANTS)

    for found in seen.reached.values():
        if found['way'] is None:
            not_revisited(found, 'the way to the screen is not known')
        else:  # one screen of each name comes first: the states of a few screens must not use up the number
            title = findings.plain(found.get('title', found['name']))
            (more if title in names else first).append(found)
            names.add(title)
    screens = first + more
    for found in screens[MOST_SCREENS:]:
        not_revisited(found, f'only {MOST_SCREENS} screens are revisited')
    return screens[:MOST_SCREENS], left


def run(one, built: dict, bundle: str, seen) -> dict:
    """The sweep on the run's simulator and then on a Duo: `{off, checked, not_checked}`. Only Stopped is raised: the
    sweep changes no verdict."""
    out = {'off': not one.cfg.sweep, 'checked': [], 'not_checked': []}
    if out['off']:
        return out
    screens, left = _screens(seen)
    sweep, capped = _Sweep(one, bundle, screens, one.out, seen), len(left)
    sweep.not_checked = left
    if not screens:
        if not left:
            sweep.missed(VARIANTS, 'no screen was reached')
        out['not_checked'] = sweep.not_checked
        return out

    def part(variants, work) -> None:
        """What `work` has not accounted for when it fails is not checked."""
        try:
            work()
        except Stopped:
            raise
        except Exception as e:  # one part that fails leaves the others
            done = Counter((x['screen'], x['variant']) for x in sweep.checked + sweep.not_checked[capped:])
            for screen in screens:
                for variant in variants:
                    if done[screen['name'], variant]:  # two screens may have one name
                        done[screen['name'], variant] -= 1
                    else:
                        sweep.missed([variant], str(e) or type(e).__name__, screen)

    def iphone() -> None:
        if 'Duo' in str(one.device):  # the project's settings name a Duo: the iPhone variants need another
            device, runtime = sim.pick(None, one.cfg.runtime)
            _on_new(one, built['check'], device, runtime, built['app'])
        sweep.open_tabs()
        sweep.normal()
        sweep.large()

    def duo() -> None:
        device, runtime = sim.pick_duo(one.cfg.runtime)
        _on_new(one, built['check'], device, runtime, built['app'])
        sweep.duo()

    part(NORMAL_VARIANTS + LARGE_VARIANTS, iphone)
    part(DUO_VARIANTS, duo)
    sweep.shot.unlink(missing_ok=True)
    # what was checked is never also listed as not checked, as a state reached by a second way could be
    done = {(c['screen'], c['variant']) for c in sweep.checked}
    out['checked'] = sweep.checked
    out['not_checked'] = [n for n in sweep.not_checked if (n['screen'], n['variant']) not in done]
    return out
