#!/usr/bin/env python3
"""Counsel Review from a terminal: start, stop and open the web app's server, and see whether it runs.

  counsel-review start     start the server (it runs until you stop it)
  counsel-review open      open the app in your browser, starting the server first if needed
  counsel-review stop      stop the server, whoever started it
  counsel-review status    whether it runs, where, and who started it

The server is the same one a Claude Code session starts, at the same lasting address (app.json in the data
folder), on the same data. One started here has no session to follow, so it doesn't stop by itself. When a
Claude Code session starts Counsel Review later, its server takes over the address, as one session's server
does from another. Standard library only.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
OWNER = 'cli'
START_WAIT = 10.0  # seconds to wait for a started server to say where it is

if sys.version_info < (3, 11):
    sys.exit(f'Counsel Review needs Python 3.11 or newer; this is {sys.version.split()[0]} ({sys.executable}).')

sys.path.insert(0, str(HERE))
from counsel_core import paths  # noqa: E402
import page_server  # noqa: E402


def _address() -> dict:
    """The lasting port and token, made once if this machine has none yet."""
    return page_server.app_address(None)


def running() -> dict | None:
    """The server at the lasting address, if one runs there and is ours: {owner, pid, port, ...}."""
    a = _address()
    who = page_server._ask(a['port'], a['token'], '/srv/whoami')
    return None if who is None else who | {'port': who.get('port') or a['port']}


def _log() -> Path:
    return paths.data_dir() / 'server.log'


def start(extra=()) -> dict:
    """Starts a server that runs until stopped, unless one already runs. Returns its address."""
    a = _address()
    who = running()
    if who is not None:
        return {'already': True, 'owner': who.get('owner'), 'port': who['port'],
                'home': f"http://127.0.0.1:{who['port']}{page_server.HOME}"}
    log = _log()
    with log.open('w') as out:
        subprocess.Popen([sys.executable, str(HERE / 'page_server.py'), '--idle', '0', '--owner', OWNER,
                          '--cwd', str(Path.home()), *extra],
                         stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True,
                         cwd=str(Path.home()))
    end = time.monotonic() + START_WAIT
    while time.monotonic() < end:
        time.sleep(0.2)
        for line in log.read_text().splitlines():
            try:
                info = json.loads(line)
            except ValueError:
                continue
            if isinstance(info, dict) and 'port' in info:
                if not info.get('fixed'):
                    note = (f"port {a['port']} is taken by something else, so it runs on {info['port']} for now")
                    return info | {'already': False, 'note': note}
                return info | {'already': False}
    raise RuntimeError(f'the server did not start; see {log}')


def stop() -> dict:
    a = _address()
    who = running()
    if who is None:
        return {'stopped': False, 'none': True, 'why': 'no Counsel Review server is running'}
    page_server._ask(who['port'], a['token'], '/srv/handover', 'POST')
    end = time.monotonic() + 5
    while time.monotonic() < end:
        if running() is None:
            return {'stopped': True, 'owner': who.get('owner')}
        time.sleep(0.2)
    return {'stopped': False, 'why': f"the server (pid {who.get('pid')}) didn't stop; end it with kill {who.get('pid')}"}


def open_app() -> dict:
    info = start()
    a = _address()
    url = f"http://127.0.0.1:{info['port']}/?t={a['token']}"
    opener = 'open' if sys.platform == 'darwin' else 'xdg-open'
    subprocess.run([opener, url], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return info | {'opened': f"http://127.0.0.1:{info['port']}{page_server.HOME}"}


def _who(owner) -> str:
    return 'this command' if owner == OWNER else 'a Claude Code session' if owner else 'an older Counsel Review'


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog='counsel-review', description='Start, stop and open Counsel Review’s web app.')
    p.add_argument('action', choices=['start', 'stop', 'open', 'status'])
    p.add_argument('--json', action='store_true', help='print the result as JSON')
    a = p.parse_args(argv)
    try:
        if a.action == 'start':
            out = start()
            text = (f"Already running at {out['home']} (started by {_who(out.get('owner'))})." if out['already']
                    else f"Started at {out['home']}. It runs until `counsel-review stop`."
                    + (f" Note: {out['note']}." if out.get('note') else ''))
        elif a.action == 'stop':
            out = stop()
            text = (f"Stopped (it was started by {_who(out.get('owner'))})." if out['stopped']
                    else 'Nothing to stop: no Counsel Review server is running.' if out.get('none')
                    else f"Not stopped: {out['why']}.")
        elif a.action == 'open':
            out = open_app()
            text = f"Opened {out['opened']} in your browser" + ('.' if out['already'] else ', after starting the server.')
        else:
            who = running()
            out = {'running': who is not None} | (who or {})
            text = (f"Running at http://127.0.0.1:{who['port']}{page_server.HOME}, pid {who.get('pid')}, "
                    f"started by {_who(who.get('owner'))}." if who else 'Not running. Start it with `counsel-review start`.')
    except Exception as e:  # a person reads this: say what went wrong in one line
        out, text = {'error': str(e)}, f'Counsel Review: {e}'
    print(json.dumps(out, indent=2) if a.json else text)
    return 1 if 'error' in out or (out.get('stopped') is False and not out.get('none')) else 0


if __name__ == '__main__':
    sys.exit(main())
