#!/usr/bin/env python3
"""A free stand-in for the model in a rehearsal of `qa.py web run` on this sample: `../stand_in.py` with the plans of
`ticket.md`. It calls no model.

    FOUNDRY_QA_CLAUDE_BIN=<the full path of this file> qa.py web run --dir sample/qa/web/site \\
        --ticket sample/qa/web/ticket.md
"""
import importlib.util
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location('qa_stand_in', Path(__file__).resolve().parents[1] / 'stand_in.py')
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

base.PLANS = {
    f"Tapping {button} on the {screen} screen {words} '{shown}'.": base.check(screen, button, base.shows(shown))
    for button, screen, words, shown in (
        ('Refresh', 'Inbox', 'shows', 'Inbox updated'),
        ('Sync', 'Inbox', 'shows', 'Sync finished'),
        ('Add item', 'Cart', 'changes the total to', 'Total: 1'),
        ('Add fruit', 'Basket', 'changes the count to', 'Count: 1'),
        ('Save', 'Profile', 'shows', 'Profile saved'),
    )}
base.GOALS = {base.goal(screen): screen for screen in ('Inbox', 'Cart', 'Basket', 'Profile')}

if __name__ == '__main__':
    sys.exit(base.main())
