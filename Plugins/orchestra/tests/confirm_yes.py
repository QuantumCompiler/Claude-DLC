"""For tests that set up looser settings: the confirmation is answered yes inside this test process, and put
back afterwards. Use `setUpModule, tearDownModule = confirm_yes.module()`, or `with confirm_yes.yes():`.
Tests about refusal do not use it. A program a test starts is not covered: write its settings file instead."""

import os
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from orchestra_core import confirm  # noqa: E402

os.environ[confirm.NO_DIALOG] = "1"  # programs a test starts ask nothing either: their answer is no


def yes():
    return mock.patch.object(confirm, "ask", return_value=True)


def module():
    patch = yes()
    return lambda: patch.start() and None, lambda: patch.stop() and None
