"""A ticket's replay file as one Swift XCTest file for a UI test target (`qa.py export`). No model, no build, no
simulator, and nothing is written in the project: adding the test to it is a build's job.

The test must never pass where QA would not, so where XCUITest cannot say what `verdict.py` says, it is stricter:
it fails, or the criterion is left out and named in a comment. Labels, ids, typed text and reasons are data from a
screen, a ticket or a file: they reach Swift only as escaped string literals and one-line comments."""
from __future__ import annotations

import os
import re
import secrets
from pathlib import Path

from . import QaError, config, plan, purchase, record, replay, source, verdict

# AXe's element types as XCUITest's. A selector of any other type cannot be said, so its criterion is left out.
# `Heading` is apart: XCUITest has no such type, so it is read as the title in a navigation bar.
TYPES = {'Button': '.button', 'StaticText': '.staticText', 'Image': '.image', 'TextField': '.textField',
         'SecureTextField': '.secureTextField', 'Link': '.link', 'Cell': '.cell', 'Switch': '.switch',
         'CheckBox': '.switch'}
NOTHING = 'no criterion of the replay file can be exported'


class _Cannot(Exception):
    """XCUITest cannot say it; the message is the reason."""


def literal(text: str) -> str:
    """A Swift string literal that means exactly `text` and can hold no code: no quote, line break, control or
    format character goes in as it is, and every backslash is doubled, so there is no `\\(` interpolation."""
    out = []
    for char in text:
        if char in '\\"':
            out.append('\\' + char)
        elif char.isprintable():
            out.append(char)
        elif 0xD800 <= ord(char) <= 0xDFFF:
            raise _Cannot('a text is not valid Unicode')
        else:
            out.append(f'\\u{{{ord(char):X}}}')
    return f'"{"".join(out)}"'


def comment(text) -> str:
    """Text that cannot leave a `//` comment: every line break and unprintable character becomes a space."""
    return ''.join(c if c.isprintable() else ' ' for c in str(text))


def _named(sel: dict) -> str:
    parts = [f'{key}: {literal(sel[key])}' for key in ('label', 'id') if key in sel]
    kind = sel.get('type')
    if kind == 'Heading':
        parts.append('heading: true')
    elif kind is not None:
        if kind not in TYPES:
            raise _Cannot(f'XCUITest cannot say the element type {kind[:40]!r}')
        parts.append(f'type: {TYPES[kind]}')
    return f'Named({", ".join(parts)})'


def _wanted(obs: dict) -> str:
    if 'running' in obs:
        return '.running'
    if 'visible' in obs:
        return f'.visible({_named(obs["visible"])})'
    if 'gone' in obs:
        return f'.gone({_named(obs["gone"])})'
    for how in ('equals', 'contains'):
        if how in obs:
            return f'.{how}({_named(obs["value"])}, {literal(obs[how])})'
    raise _Cannot('XCUITest cannot say this observation')


def _list(items) -> str:
    return f'[{", ".join(items)}]'


def _step(step: dict, typed: list) -> str:
    if 'tap' in step:
        return f'tap({_named(step["tap"])})'
    if 'swipe' in step and step['swipe'] in verdict.SWIPES:
        return f'swipe({literal(step["swipe"])})'
    if 'type' in step:
        typed.append(f'field{len(typed) + 1}')
        return f'let {typed[-1]} = type({literal(step["type"]["text"])}, into: {_named(step["type"]["into"])})'
    raise _Cannot(replay.BY_POSITION)


def _method(entry: dict) -> list:
    """The test method of one criterion, from what a replay would run."""
    run = replay.run_plan(entry)
    wrong = verdict.problems(run)
    if wrong:  # QA's judge would say `could not check`
        raise _Cannot('the plan can never pass: ' + '; '.join(wrong))
    if run.get('picture') or run.get('action') == 'launch':
        raise _Cannot('only a fresh launch or a picture settles it')
    for step in [*run['go'], *run['action']]:  # no allowance of qa.toml goes into a test file
        sel = verdict.target(step)
        if sel and purchase.named(sel.get('label'), sel.get('id')):
            raise _Cannot(f'{purchase.MARK}: {str(sel.get("label") or sel.get("id"))[:60]!r}')
    typed = []
    start = _list(_wanted(o) for o in run['start'])
    expect = _list(_wanted(o) for o in run['expect'])
    body = ['launch()']
    body += [_step(s, typed) for s in run['go']]
    body.append(f'confirm({start}, gone: {_list(_wanted(o) for o in run["expect"] if "gone" in o)})')
    body.append(f'let wanted: [Wanted] = {expect}')
    body.append('notYet(wanted)')
    peek = verdict.peek_swipes(run)
    if peek:  # what the scroll alone shows was there all along
        body += [_step(s, typed) for s in peek]
        body.append('notYet(wanted)')
        body += [f'swipe({literal({"up": "down", "down": "up", "left": "right", "right": "left"}[s["swipe"]])})'
                 for s in reversed(peek)]
    for step in run['action']:
        body.append('notYet(wanted)')
        body.append(_step(step, typed))
    body.append(f'verify({_wanted(run["screen"])}, wanted, typed: {_list(typed)})')
    return body


def _launch(args, env) -> tuple:
    """`(argument expressions, environment entries, needed)`: the launch settings in Swift with no value in it.
    `needed` is `(variable of the test run, what it is for)` for each value the test run has to give."""
    arguments, environment, needed = [], [], []

    def given(variable, what):
        needed.append((variable, what))
        return f'given({literal(variable)})'

    for place, (shown, value) in enumerate(config.split_args(args), 1):
        if value is None:
            arguments.append(literal(shown))
            continue
        said = given(f'QA_ARG_{place}', f'argument {place} of `[launch] args` in qa.toml')
        arguments.append(f'{literal(shown)} + {said}' if shown else said)
    for key in env or {}:
        environment.append(f'{literal(key)}: {given(f"QA_ENV_{key}", f"`{key}` of `[launch] env` in qa.toml")}')
    return arguments, environment, needed


def render(data: dict, words: list, name: str, *, max_steps: int, wait: float, launch_args=(), launch_env=None) -> tuple:
    """`(swift, tests, left_out)` for a replay file as `replay.load` gives it. `words` are the ticket's criteria and
    `name` the test class. A criterion that was left out or is refused is a comment, never a test."""
    texts = {f'c{n:02d}': text for n, text in enumerate(words, 1)}
    methods, tests, left_out = [], [], []
    for ident in sorted(texts):
        entry = data['saved'].get(ident)
        if entry is None:
            why = f'not in the replay file: {data["left_out"].get(ident)}'
        else:
            why = replay.refused(entry, max_steps)
            if not why:
                try:
                    body = _method(entry)
                except _Cannot as e:
                    why = str(e)
        if why:
            left_out.append({'id': ident, 'reason': why})
            methods.append(f'    // Left out {ident}: {comment(texts[ident])}\n    // Reason: {comment(why)}\n')
            continue
        tests.append(ident)
        lines = ''.join(f'        {line}\n' for line in body)
        methods.append(f'    // {ident}: {comment(texts[ident])}\n    func test_{ident}() {{\n{lines}    }}\n')
    if not tests:  # a file with no test would pass
        raise QaError(f'{NOTHING}: ' + '; '.join(f'{e["id"]}: {e["reason"]}' for e in left_out))

    arguments, environment, needed = _launch(launch_args, launch_env)
    note = ''
    if needed:
        note = ('//\n// No value of qa.toml is written here. The test run has to give these (`xcodebuild` passes them '
                'on when\n// they are set as TEST_RUNNER_<name>):\n'
                + ''.join(f'// {comment(variable)}: {comment(what)}\n' for variable, what in needed))
    values = {
        'COMMIT': comment(data['commit']),
        'NAME': name,
        'BUNDLE': literal(data['bundle_id']),
        'NEEDS': note,
        'ARGUMENTS': _list(arguments),
        'ENVIRONMENT': '[' + (', '.join(environment) or ':') + ']',
        'WAIT': repr(float(wait)),
        'HOLD': repr(float(verdict.HOLD)),
        'TESTS': '\n'.join(methods),
        'WORDS': literal(purchase.WORDS),
        'MONEY': literal(purchase.MONEY),
        'PERIOD': literal(purchase.PERIOD),
        'AGREEING': literal(purchase.AGREEING),
        'SHEET': literal(purchase.SHEET),
        'MARK': literal(purchase.MARK),
    }
    # one pass: what is put in is never looked at again
    return re.sub(r'__([A-Z]+)__', lambda m: values[m[1]], TEMPLATE), tests, left_out


def class_name(root, ticket_file) -> str:
    key = replay.file_for(root, ticket_file).stem
    return 'QATicket' + re.sub(r'[^A-Za-z0-9]', '_', key) + 'Tests'


def _worktrees(root: Path) -> list:
    listed = source._git('-C', str(root), 'worktree', 'list', '--porcelain')
    return [Path(line[len('worktree '):]) for line in listed.splitlines() if line.startswith('worktree ')]


def outside(root: Path, out) -> Path:
    """`out` with links followed, or a QaError when it is in the project, a worktree of its repository or its git
    folder. Folders are compared as files, so another spelling of a name does not get in."""
    target = Path(out).expanduser().resolve()
    closed = [p for p in (root, source.common_dir(root), *_worktrees(root)) if p.exists()]
    for above in (target, *target.parents):
        if above.exists() and any(os.path.samefile(above, p) for p in closed):
            raise QaError(f'{target} is in the project: QA writes no file there. Choose a place outside it; adding '
                          'the test to the project is a build\'s job')
    if target.is_dir():
        raise QaError(f'{target} is a folder: name a file')
    return target


def _write(file: Path, text: str) -> None:
    """Whole or not at all, and never into a file that is already linked elsewhere."""
    temporary = file.with_name(f'{file.name}.{secrets.token_hex(4)}.tmp')
    try:
        with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as f:
            f.write(text)
        os.replace(temporary, file)
    finally:
        temporary.unlink(missing_ok=True)


def export(project, ticket, out=None, config_file=None) -> dict:
    """Writes the XCUITest of a ticket's replay file, by default in Foundry's data folder. A missing or changed
    replay file is the error `replay` gives."""
    root = source.toplevel(Path(project).resolve())
    cfg = config.load(root, config_file)
    ticket_file = plan.ticket_path(root, ticket)
    words = plan.ticket_criteria(ticket_file)
    data = replay.load(root, ticket_file, words)
    name = class_name(root, ticket_file)
    text, tests, left_out = render(data, words, name, max_steps=cfg.max_steps, wait=cfg.wait_seconds,
                                   launch_args=cfg.launch_args, launch_env=cfg.launch_env)
    if out:
        file = outside(root, out)
        file.parent.mkdir(parents=True, exist_ok=True)
    else:
        folder = record.qa_dir() / 'exports' / replay.file_for(root, ticket_file).parent.name
        file = outside(root, folder / f'{name}.swift')
        record.private_dir(file.parent.parent)
        record.private_dir(file.parent)
    _write(file, text)
    needs = [variable for variable, _ in _launch(cfg.launch_args, cfg.launch_env)[2]]
    return {'status': 'ok', 'file': str(file), 'class': name, 'tests': tests, 'left_out': left_out, 'needs': needs}


TEMPLATE = '''// An XCUITest of a ticket, exported by Foundry QA from its replay file (saved at commit __COMMIT__).
// Add it to the project's UI test target. Every text in it is data read from the app or the ticket.
__NEEDS__import UIKit
import XCTest

@MainActor
final class __NAME__: XCTestCase {
__TESTS__
    // MARK: - How a criterion is checked. It passes only where Foundry QA would.

    private let bundle = __BUNDLE__
    private var launchArguments: [String] { __ARGUMENTS__ }
    private var launchEnvironment: [String: String] { __ENVIRONMENT__ }
    private let waitSeconds: TimeInterval = __WAIT__
    private let holdSeconds: TimeInterval = __HOLD__
    private var app: XCUIApplication!
    private var acted = Date()

    private struct Named {
        var label: String? = nil
        var id: String? = nil
        var type: XCUIElement.ElementType? = nil
        var heading = false
    }

    private struct Node: Equatable {
        let type: XCUIElement.ElementType
        let label: String
        let id: String
        let value: String
        let frame: CGRect
        let inBar: Bool
    }

    private enum Wanted {
        case visible(Named), gone(Named), equals(Named, String), contains(Named, String), running
    }

    private enum Found {
        case yes(Node), covered, ambiguous, offscreen, absent
    }

    private func launch() {
        continueAfterFailure = false
        app = XCUIApplication(bundleIdentifier: bundle)
        app.launchArguments = launchArguments
        app.launchEnvironment = launchEnvironment
        app.launch()
        let deadline = Date().addingTimeInterval(waitSeconds)
        var previous: [Node] = []
        while Date() < deadline {
            let now = nodes() ?? []
            if !now.isEmpty && now == previous { break }
            previous = now
            pause(0.7)
        }
        running()
    }

    // A launch value of the test run's environment. Without it the test fails: it must not run on other data.
    private func given(_ name: String) -> String {
        guard let value = ProcessInfo.processInfo.environment[name] else {
            XCTFail("set \\(name) in the test run's environment")
            return ""
        }
        return value
    }

    private func pause(_ seconds: TimeInterval) {
        Thread.sleep(forTimeInterval: seconds)
    }

    private func running() {
        XCTAssertTrue(app.state == .runningForeground, "the app is not running in front")
    }

    // The tree as it is now; nil when it cannot be read. The first node is the app, with the screen's frame.
    private func nodes() -> [Node]? {
        guard app.state == .runningForeground, let root = try? app.snapshot() else { return nil }
        var found: [Node] = []
        var todo: [(any XCUIElementSnapshot, Bool)] = [(root, false)]
        var next = 0
        while next < todo.count {
            let (one, inBar) = todo[next]
            next += 1
            let bar = inBar || one.elementType == .navigationBar
            var value = ""
            if let text = one.value as? String {
                value = text
            } else if let other = one.value {
                value = String(describing: other)
            }
            found.append(Node(type: one.elementType, label: one.label, id: one.identifier, value: value,
                              frame: one.frame, inBar: bar))
            for child in one.children { todo.append((child, bar)) }
        }
        return found
    }

    // Texts are compared character for character.
    private func same(_ one: String, _ other: String) -> Bool {
        one.unicodeScalars.elementsEqual(other.unicodeScalars)
    }

    private func named(_ node: Node, _ sel: Named) -> Bool {
        if let label = sel.label, !same(node.label, label) { return false }
        if let id = sel.id, !same(node.id, id) { return false }
        return true
    }

    private func candidates(_ all: [Node], _ sel: Named) -> [Node] {
        if sel.heading {
            let titles = all.filter { $0.inBar && $0.type == .staticText && named($0, sel) }
            if !titles.isEmpty { return titles }
            return all.filter { node in
                node.type == .navigationBar && (sel.label.map { same(node.id, $0) } ?? false)
            }
        }
        return all.filter { named($0, sel) && (sel.type == nil || $0.type == sel.type) }
    }

    private func match(_ all: [Node], _ sel: Named) -> Found {
        let found = candidates(all, sel)
        if found.isEmpty { return .absent }
        let screen = all[0].frame
        var shown: [Node] = []
        for node in found where node.frame.width > 0 && node.frame.height > 0
            && node.frame.minX < screen.maxX && node.frame.maxX > screen.minX
            && node.frame.minY < screen.maxY && node.frame.maxY > screen.minY {
            if !shown.contains(node) { shown.append(node) }
        }
        if shown.isEmpty { return .offscreen }
        if shown.count > 1 {
            // a button and the text and picture it is made of are one thing
            let buttons = shown.filter { $0.type == .button }
            if buttons.count != 1 { return .ambiguous }
            let outer = buttons[0].frame.insetBy(dx: -1, dy: -1)
            if !shown.allSatisfy({ $0 == buttons[0]
                || (($0.type == .staticText || $0.type == .image) && outer.contains($0.frame)) }) {
                return .ambiguous
            }
            shown = buttons
        }
        guard let live = element(of: shown[0]), live.isHittable, drawn(live) else { return .covered }
        return .yes(shown[0])
    }

    private func element(of node: Node) -> XCUIElement? {
        let query = node.type == .navigationBar
            ? app.navigationBars.matching(identifier: node.id)
            : app.descendants(matching: node.type)
                .matching(NSPredicate(format: "label == %@ AND identifier == %@", node.label, node.id))
        for index in 0..<query.count {
            let one = query.element(boundBy: index)
            if one.exists && abs(one.frame.minX - node.frame.minX) <= 1 && abs(one.frame.minY - node.frame.minY) <= 1
                && abs(one.frame.width - node.frame.width) <= 1 && abs(one.frame.height - node.frame.height) <= 1 {
                return one
            }
        }
        return nil
    }

    // Whether something is drawn where the element is: a blank panel over it is not the element.
    private func drawn(_ element: XCUIElement) -> Bool {
        let shot = element.screenshot().image
        guard let picture = shot.cgImage else { return false }
        let dx = min(6 * shot.scale, CGFloat(picture.width) * 3 / 8)
        let dy = min(6 * shot.scale, CGFloat(picture.height) * 3 / 8)
        let inner = CGRect(x: dx, y: dy, width: CGFloat(picture.width) - 2 * dx,
                           height: CGFloat(picture.height) - 2 * dy).integral
        guard let cut = picture.cropping(to: inner), cut.width > 0, cut.height > 0 else { return false }
        var bytes = [UInt8](repeating: 0, count: cut.width * cut.height * 4)
        let read = bytes.withUnsafeMutableBytes { buffer -> Bool in
            guard let context = CGContext(data: buffer.baseAddress, width: cut.width, height: cut.height,
                                          bitsPerComponent: 8, bytesPerRow: cut.width * 4,
                                          space: CGColorSpaceCreateDeviceRGB(),
                                          bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
            else { return false }
            context.draw(cut, in: CGRect(x: 0, y: 0, width: cut.width, height: cut.height))
            return true
        }
        if !read { return false }
        var colours: [Int: Int] = [:]
        for at in stride(from: 0, to: bytes.count, by: 4) {
            colours[Int(bytes[at]) << 16 | Int(bytes[at + 1]) << 8 | Int(bytes[at + 2]), default: 0] += 1
        }
        func light(_ colour: Int) -> Int {
            (299 * (colour >> 16) + 587 * ((colour >> 8) & 255) + 114 * (colour & 255)) / 1000
        }
        guard let usual = colours.max(by: { $0.value < $1.value }) else { return false }
        var different = 0
        for (colour, count) in colours where abs(light(colour) - light(usual.key)) >= 24 { different += count }
        return different >= 12
    }

    private func valueHolds(_ node: Node, _ wanted: String, part: Bool) -> Bool {
        let shown = node.value.isEmpty ? node.label : node.value
        if part { return (shown as NSString).range(of: wanted, options: .literal).location != NSNotFound }
        return same(shown, wanted)
    }

    // Whether it is true and seen.
    private func isTrue(_ wanted: Wanted, _ all: [Node]) -> Bool {
        switch wanted {
        case .running:
            return app.state == .runningForeground
        case .visible(let sel):
            if case .yes = match(all, sel) { return true }
            return false
        case .gone(let sel):
            // nothing of that name of any type, on the screen or off it
            return !all.contains { named($0, sel) }
        case .equals(let sel, let text):
            if case .yes(let node) = match(all, sel) { return valueHolds(node, text, part: false) }
            return false
        case .contains(let sel, let text):
            if case .yes(let node) = match(all, sel) { return valueHolds(node, text, part: true) }
            return false
        }
    }

    // Nothing that is expected to come may be anywhere in the tree before the action, seen or not.
    private func notYet(_ wanted: [Wanted]) {
        guard let all = nodes() else {
            XCTFail("the screen could not be read")
            return
        }
        for one in wanted {
            switch one {
            case .running, .gone:
                continue
            case .visible(let sel):
                XCTAssertFalse(all.contains { named($0, sel) }, "true before the action")
            case .equals(let sel, let text):
                XCTAssertFalse(all.contains { named($0, sel) && valueHolds($0, text, part: false) },
                               "true before the action")
            case .contains(let sel, let text):
                XCTAssertFalse(all.contains { named($0, sel) && valueHolds($0, text, part: true) },
                               "true before the action")
            }
        }
    }

    // The starting state, read twice; what is expected to go must clearly be there.
    private func confirm(_ start: [Wanted], gone: [Wanted]) {
        for _ in 0..<2 {
            running()
            let all = nodes() ?? []
            XCTAssertFalse(all.isEmpty, "the screen could not be read")
            for (index, one) in start.enumerated() {
                XCTAssertTrue(isTrue(one, all), "start observation \\(index + 1) does not hold")
            }
            for case .gone(let sel) in gone {
                guard case .yes = match(all, sel) else {
                    XCTFail("what should go was not clearly there")
                    return
                }
            }
            pause(0.7)
        }
    }

    // Foundry QA's rule for what it never taps: what looks like a purchase. No file can allow anything here.
    private func says(_ pattern: String, _ text: String) -> Bool {
        text.range(of: pattern, options: [.regularExpression, .caseInsensitive]) != nil
    }

    private func spaced(_ id: String) -> String {
        id.replacingOccurrences(of: "([a-z0-9])([A-Z])", with: "$1 $2", options: .regularExpression)
            .replacingOccurrences(of: "_", with: " ")
            .replacingOccurrences(of: ".", with: " ")
    }

    private func systemSheet(_ all: [Node]) -> Bool {
        all.contains { says(__SHEET__, $0.label) || says(__SHEET__, $0.value) }
    }

    private func buys(_ node: Node, _ all: [Node]) -> Bool {
        let holders: [XCUIElement.ElementType] = [.button, .link, .cell]
        let middle = CGPoint(x: node.frame.midX, y: node.frame.midY)
        let outer = node.frame.insetBy(dx: -1, dy: -1)
        let near: [Node] = [node] + all.dropFirst().filter { one in
            ((one.type == .staticText || one.type == .image) && outer.contains(one.frame))
                || (holders.contains(one.type) && one.frame.contains(middle))
        }
        for one in near {
            let value = holders.contains(one.type) ? one.value : ""
            if [one.label, value].contains(where: { says(__WORDS__, $0) || says(__MONEY__, $0) })
                || says(__WORDS__, spaced(one.id)) {
                return true
            }
        }
        if !near.contains(where: { says(__AGREEING__, $0.label) }) { return false }
        let screen = all[0].frame
        return all.dropFirst().contains { one in
            one.frame.intersects(screen) && [one.label, one.value].contains { text in
                says(__WORDS__, text) || says(__MONEY__, text) || says(__PERIOD__, text)
            }
        }
    }

    @discardableResult
    private func tap(_ sel: Named) -> Node? {
        running()
        guard let all = nodes(), case .yes(let node) = match(all, sel) else {
            XCTFail("the target \\(sel.label ?? sel.id ?? "") is not clearly on screen")
            return nil
        }
        if systemSheet(all) || buys(node, all) {
            XCTFail(__MARK__)
            return nil
        }
        app.coordinate(withNormalizedOffset: .zero)
            .withOffset(CGVector(dx: node.frame.midX - all[0].frame.minX, dy: node.frame.midY - all[0].frame.minY))
            .tap()
        acted = Date()
        pause(1)
        running()
        return node
    }

    private func type(_ text: String, into sel: Named) -> Node? {
        if let all = nodes(), case .yes(let node) = match(all, sel), node.type == .secureTextField {
            XCTFail("QA does not type into a password field")
            return nil
        }
        let field = tap(sel)
        app.typeText(text)
        acted = Date()
        pause(1)
        running()
        return field
    }

    private func swipe(_ way: String) {
        running()
        let lines: [String: (CGFloat, CGFloat, CGFloat, CGFloat)] = [
            "up": (0.5, 0.75, 0.5, 0.25), "down": (0.5, 0.25, 0.5, 0.75),
            "left": (0.8, 0.5, 0.2, 0.5), "right": (0.2, 0.5, 0.8, 0.5),
        ]
        guard let line = lines[way] else {
            XCTFail("unknown swipe")
            return
        }
        app.coordinate(withNormalizedOffset: CGVector(dx: line.0, dy: line.1))
            .press(forDuration: 0.05,
                   thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: line.2, dy: line.3)))
        acted = Date()
        pause(1)
        running()
    }

    // On the named screen, everything expected is true and stays true, to the last read.
    private func verify(_ screen: Wanted, _ wanted: [Wanted], typed: [Node?]) {
        var since: Date? = nil
        while true {
            running()
            let now = Date()
            let all = nodes() ?? []
            for field in typed.compactMap({ $0 }) {
                for one in wanted {
                    let sel: Named
                    switch one {
                    case .running: continue
                    case .visible(let s), .gone(let s), .equals(let s, _), .contains(let s, _): sel = s
                    }
                    let read = all.contains { node in
                        named(node, sel) && node.type == field.type
                            && ((!field.id.isEmpty && node.id == field.id)
                                || (!field.label.isEmpty && node.label == field.label) || node.frame == field.frame)
                    }
                    XCTAssertFalse(read, "an expectation reads the field that was typed into")
                }
            }
            let holding = !all.isEmpty && isTrue(screen, all) && wanted.allSatisfy { isTrue($0, all) }
            if holding {
                let from = since ?? now
                since = from
                if now.timeIntervalSince(from) >= holdSeconds { return }
            } else {
                since = nil
                if now.timeIntervalSince(acted) >= waitSeconds {
                    XCTFail("what is expected did not hold on the named screen")
                    return
                }
            }
            pause(0.7)
        }
    }
}
'''
