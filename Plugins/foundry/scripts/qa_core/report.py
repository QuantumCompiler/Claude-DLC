"""The run's `result.json` and `report.md`. Text from the app and the ticket is shown as code, so it cannot render as
markup or links."""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import purchase, smoke


def code(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = ' '.join(text.split()).replace('`', 'ˋ').replace('|', '¦')
    return f'`{text or " "}`'


def _money(value) -> str:
    return 'unknown' if value is None else f'${value:.4f}'


def _sizes(result: dict) -> list:
    """What the sweep checked and what it did not. What it found is under the findings; nothing is called clean."""
    lines, sweep = ['', '## Sizes and appearances', ''], result['sweep']
    if sweep is None:
        checkable = result.get('checkable')
        if result.get('replayed'):
            why = 'a replay does not revisit them'
        elif checkable and checkable['ruled_out'] == checkable['of'] and not result.get('reason'):
            why = 'the plan ruled out every criterion, so no screen was visited'
        else:
            why = 'the run did not get that far'
        return lines + [f'Not checked: {why}.']
    if sweep['off']:
        return lines + ['Not checked: the sweep is turned off (`sweep` in qa.toml).']
    def by_screen(entries):
        screens = {}
        for c in entries:
            screens.setdefault(c['screen'], []).append(c['variant'])
        return [f'- {code(screen)}: {", ".join(dict.fromkeys(variants))}' for screen, variants in screens.items()]

    if sweep['checked']:
        lines += ['Checked for missing labels, overlapping buttons and text to a tester, from what was read. Buttons '
                  'that do nothing and dead ends are not tried on these:', '', *by_screen(sweep['checked'])]
        unseen = [c for c in sweep['checked'] if c.get('looked') is not True]
        if unseen:
            lines += ['', 'No model looked at these screenshots, so text cut off or unreadable was not checked:', '',
                      *by_screen(unseen)]
    if sweep['not_checked']:
        lines += ([''] if sweep['checked'] else []) + ['Not checked:', '']
        missed = {}
        for n in sweep['not_checked']:
            missed.setdefault((n['screen'], n['reason']), []).append(n['variant'])
        lines += [f'- {code(screen or "any screen")}, {", ".join(variants)}: {code(reason)}'
                  for (screen, reason), variants in missed.items()]
    return lines


def _taps(taps) -> list:
    """What was not tapped because it looks like a purchase, and what the project's settings let through."""
    if not taps:
        return []
    lines = []
    if taps['refused']:
        lines += ['', '## Not tapped', '']
        lines += [f'- {code(t["button"])} on {code(t["screen"])}, {purchase.MARK} ({t["why"]})'
                  for t in taps['refused']]
    if taps['allow']:
        lines += ['', '## Allowed by qa.toml', '']
        for name in taps['allow']:
            met = [t['screen'] for t in taps['allowed'] if t['button'].casefold() == name.casefold()]
            lines.append(f'- {code(name)}: ' + (f'let through on {", ".join(map(code, met))}' if met else 'not needed'))
    return lines


def _screen_tests(result: dict) -> list:
    """The screen tests that were walked and those this run saved; never among the criteria."""
    lines = []
    if result.get('screens'):
        lines += ['', '## Screen tests', '', 'Passing means only that the screen could be reached and showed its known '
                  'elements. None of these is a criterion.', '']
        lines += [f'- {code(s["screen"])}: {s["verdict"]}, {code(s.get("reason") or "")}' for s in result['screens']]
    saved = result.get('screens_saved')
    if saved:
        lines += ['', '## Screen tests saved', '']
        if saved['file']:
            lines.append(f'- Saved {", ".join(map(code, saved["saved"]))} to {code(saved["file"])}')
        else:
            lines.append('- None could be saved. An earlier file, if any, is unchanged.')
        lines += [f'- Left out {code(e["screen"])}: {code(e["reason"])}' for e in saved['left_out']]
    return lines


def markdown(result: dict) -> str:
    checkable = result.get('checkable')
    lines = ['# QA report', '', *([f'{checkable["line"]}.', ''] if checkable else []),
             f'Status: **{result["status"]}**', '',
             f'- Commit: {code(result.get("commit") or "none")}',
             f'- Ticket: {code(result.get("ticket") or "")}',
             f'- Took: {result.get("seconds", 0)} s']
    launch = result.get('launch')
    if launch:
        args, env = (', '.join(map(code, launch[k])) or 'none' for k in ('args', 'env'))
        lines.append(f'- Launch arguments: {args}; environment variables set (names only): {env}')
    if result.get('replayed'):
        lines.append(f'- Replay of {code(result["replayed"]["file"])}, saved at commit '
                     f'{code(result["replayed"]["commit"])}: no model was called and nothing else was explored')
    if result.get('gate'):
        lines.append(f'- Resource gate: {code(result["gate"])}')
    if result.get('reason'):
        lines.append(f'- Reason: {code(result["reason"])}')
    lines += ['', '## Criteria']
    for c in result.get('criteria') or []:
        lines += ['', f'### {c["id"]}: {c["verdict"]}', '', f'- Criterion: {code(c["text"])}',
                  f'- Reason: {code(c.get("reason") or "")}']
        if c.get('steps'):
            lines.append('- Steps:')
            lines += [f'  - {s["phase"]}: {code(s["step"])}{"" if s["done"] else " (not done)"}' for s in c['steps']]
        if c.get('verdict') == 'pass':
            lines.append('- Passed by:')
            lines += [f'  - {code(e)}' for e in c.get('evidence') or []]
        if c.get('observed'):
            lines.append(f'- Looked for (first screen filled in): {code(c["observed"])}')
        if c.get('screenshot'):
            lines.append(f'- Screenshot: {code(c["screenshot"])}')
        if c.get('opinion'):
            lines.append(f"- The model's opinion, not a verdict: {code(c['opinion'])}")
    lines += _screen_tests(result)
    lines += _taps(result.get('taps'))
    for status in ('proven', 'suspected'):
        found = [f for f in result.get('findings') or [] if f['status'] == status]
        lines += ['', f'## Findings, {status}', '']
        if not found:
            lines.append('None.')
        for f in found:
            lines.append(f'- **{f["level"]}** {f["kind"]} on {code(f["screen"])}: {code(f["what"])}. '
                         f'{code(f["evidence"])}'
                         + (f' Screens: {", ".join(map(code, f["screens"]))}.' if f.get('screens') else '')
                         + (f' Seen in: {", ".join(f["variants"])}.' if f.get('variants') else '')
                         + (f' Also worded: {", ".join(map(code, f["also"]))}.' if f.get('also') else '')
                         + (f' Screenshot: {code(f["screenshot"])}' if f.get('screenshot') else ''))
    if 'sweep' in result:
        lines += _sizes(result)
    if result.get('unnamed'):
        lines += ['', '## Elements that steps needed, without an identifier', '']
        lines += [f'- {code(e)}' for e in result['unnamed']]
    replay = result.get('replay')
    if replay:
        lines += ['', '## Replay', '']
        if replay['file']:
            lines.append(f'- Saved {", ".join(replay["saved"])} to {code(replay["file"])}')
        else:
            lines.append(f'- Not written: {code(replay["why"])}. An earlier replay file, if any, is unchanged.')
        lines += [f'- Left out {e["id"]}: {code(e["reason"])}' for e in replay['left_out']]
    cost = result.get('cost')
    if cost:
        lines += ['', '## Cost', '', '| Stage | Limit | Cost | Over | Error |', '| --- | --- | --- | --- | --- |']
        lines += [f'| {c["stage"]} | {_money(c["limit"])} | {_money(c["cost"])} | {_money(c["over"])} | '
                  f'{code(c["error"] or "")} |' for c in cost['calls']]
        lines += ['', f'Total {_money(cost["spent"])} of a cap of {_money(cost["cap"])}'
                      + (', a call of unknown cost counted at its limit' if cost['unknown_cost'] else '')
                      + ('. A call was refused: the cap was reached.' if cost['stopped_at_cap'] else '.')]
    if result.get('problems'):
        lines += ['', '## Problems', '']
        lines += [f'- {code(p)}' for p in result['problems']]
    return '\n'.join(lines) + '\n'


def _passed(entry) -> str:
    return f'last passed {entry["when"]} at {code(entry["commit"])}' if entry else 'no pass on record'


def set_markdown(result: dict) -> str:
    """The one report of `tests run all`."""
    lines = ['# QA report: every saved test', '', f'Status: **{result["status"]}**', '',
             f'- Commit: {code(result["commit"])}', f'- Took: {result["seconds"]} s']
    if result['reason']:
        lines.append(f'- Reason: {code(result["reason"])}')
    lines += ['', '## What broke since it last passed']
    for key, title in (('newly_failing', 'Newly failing'), ('not_checked', 'Passed before, could not be checked now')):
        lines += ['', f'### {title}', '']
        lines += [f'- Ticket {code(b["ticket"])}, {b["kind"]} {code(b["name"])}: {code(b["reason"] or "")}; '
                  f'{_passed(b["last_pass"])}' for b in result['broke'][key]] or ['None.']
    for t in result['tickets']:
        lines += ['', f'## Ticket {code(t["ticket"])}: {t["status"]}', '', f'- As a whole: {_passed(t["last_pass"])}']
        if t['reason']:
            lines.append(f'- Reason: {code(t["reason"])}')
        lines += [f'- {e["id"]} {e["verdict"]}: {code(e["text"])}. {code(e["reason"] or "")}; '
                  f'{_passed(e["last_pass"])}' for e in t['tests']]
        if t['screen_tests']:
            lines += ['', 'Screen tests, none of them a criterion:', '']
            lines += [f'- {e["verdict"]}: {code(e["screen"])}. {code(e["reason"] or "")}; {_passed(e["last_pass"])}'
                      for e in t['screen_tests']]
    lines += _taps(result.get('taps'))
    if result['problems']:
        lines += ['', '## Problems', '']
        lines += [f'- {code(p)}' for p in result['problems']]
    return '\n'.join(lines) + '\n'


def write_set(result: dict, out) -> None:
    write(result, out, set_markdown)


def write(result: dict, out, render=None) -> None:
    out = Path(out)
    try:
        result['report'] = str(out / 'report.md')
        result['result_file'] = str(out / 'result.json')
        with open(os.open(out / 'report.md', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w',
                  encoding='utf-8') as f:
            os.chmod(out / 'report.md', 0o600)
            f.write((render or markdown)(result))
        smoke.write_json(out / 'result.json', result)
    except OSError as e:
        result['report'] = result['result_file'] = None
        result['problems'] = result['problems'] + [f'the report could not be written: {e}']
