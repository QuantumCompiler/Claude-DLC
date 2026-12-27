"""The one place programs are run: each in a process group of its own, so nothing it starts outlives it by accident."""
from __future__ import annotations

import os
import signal
import subprocess

# all a build of the untrusted project is given of this environment
BUILD_KEEPS = ('PATH', 'LANG', 'LC_ALL', 'DEVELOPER_DIR')
# what points git at a repository other than the one it is told (`git rev-parse --local-env-vars`, and the namespace);
# a hook sets some of these, and they would turn work on the clone into work on the user's repository
GIT_REPOSITORY = frozenset('''GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY
    GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_NAMESPACE GIT_IMPLICIT_WORK_TREE GIT_PREFIX GIT_CONFIG GIT_CONFIG_PARAMETERS
    GIT_CONFIG_COUNT GIT_GRAFT_FILE GIT_SHALLOW_FILE GIT_NO_REPLACE_OBJECTS GIT_REPLACE_REF_BASE'''.split())


def tool_env() -> dict:
    """For the trusted tools (git, simctl, axe): this environment, less what would reach into the app, steer AXe or
    move git to another repository."""
    return {k: v for k, v in os.environ.items()
            if not k.startswith(('SIMCTL_CHILD_', 'AXE_')) and k not in GIT_REPOSITORY}


def build_env(home, tmp, extra: dict | None = None) -> dict:
    """For building the project under test: no tokens, no keys, no agent socket, and a home of its own."""
    env = {k: os.environ[k] for k in BUILD_KEEPS if k in os.environ}
    env.update(HOME=str(home), CFFIXED_USER_HOME=str(home), TMPDIR=str(tmp))
    env.update(extra or {})
    return env


def run(argv, *, timeout: float = 120, env: dict | None = None, input: str | None = None, cwd=None,
        on_start=None) -> subprocess.CompletedProcess:
    """Runs a program to its end. On a timeout, or any exception at all, its whole process group is killed first.
    `on_start(pid)` is told the group's id, to record it."""
    child = subprocess.Popen([str(a) for a in argv], cwd=cwd, env=tool_env() if env is None else env,
                             stdin=subprocess.DEVNULL if input is None else subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                             encoding='utf-8', errors='replace')
    try:
        if on_start:
            on_start(child.pid)
        out, err = child.communicate(input, timeout=timeout)
    except BaseException:
        _kill_group(child)
        raise
    return subprocess.CompletedProcess(child.args, child.returncode, out, err)


def _kill_group(child) -> None:
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except OSError:
        pass
    try:
        child.communicate(timeout=10)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass  # something that left the group still holds a pipe


def watcher(argv) -> subprocess.Popen:
    """Starts a program that outlives this one and reads a pipe from it: the pipe closing says this one is gone."""
    return subprocess.Popen([str(a) for a in argv], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True, env=tool_env())
