"""Which of the running page servers holds the phone's port: one of the newest version.

Each session starts its own server, so servers of several versions may run at once. They leave two notes in the data
folder: phone-newest.json, the newest version running and its loopback port, and phone-holder.json, the server with
the phone's listener. An older server stands back while a newer one answers on its loopback port. A newer one asks the
holder to close that one listener; the holder goes on serving everything else. Equal versions leave each other alone.
Every call is address.ask: loopback only, each side proving it holds the app's key. Standard library only.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from . import address, phone

NEWEST = "phone-newest.json"
HOLDER = "phone-holder.json"
ASK = "/srv/phone"                  # which version are you
RELEASE = "/srv/phone-release/"     # then the asker's version: close your phone listener
QUIET_S = 15                        # after giving the port up, how long this server does not open it again
DEADLINE_S = 8                      # how long one question to another server may take altogether


def version_of(text) -> tuple:
    """"0.136.1" as (0, 136, 1); () for anything else, which is older than every version."""
    parts = text.split(".") if isinstance(text, str) else []
    good = parts and all(p.isascii() and p.isdigit() for p in parts)
    return tuple(int(p) for p in parts) if good else ()


def own_version() -> str:
    """The version of the Orchestra this code belongs to, "" when it cannot be read."""
    try:
        file = Path(__file__).resolve().parents[2] / ".claude-plugin" / "plugin.json"
        return str(json.loads(file.read_text(encoding="utf-8"))["version"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""


class Keeper:
    """This server's say over the phone's listener. `update` is called again and again; `release` when a newer server
    asks. `make_server(port)` is what ink_server's Listener takes."""

    def __init__(self, data_dir: Path, token: str, version: str, own_port: int, listener, make_server,
                 ask=address.ask):
        self.data_dir, self.token, self.version, self.own_port = Path(data_dir), token, version, own_port
        self.listener, self.make_server, self.ask = listener, make_server, ask
        self.lock = threading.Lock()  # not held while another server is asked anything
        self.quiet_until = 0.0

    def update(self, on: bool, port: int) -> bool:
        """Opens or closes the listener as the setting and the other servers say. Returns `on`."""
        if not on or self._newer_runs():
            with self.lock:
                self.listener.close()
            return on
        self._note(NEWEST)
        if not self._open(port) and self._ask_holder():
            self._open(port)
        return on

    def release(self, theirs: str) -> bool:
        """Close the listener for a server of a newer version; False for any other."""
        if version_of(theirs) <= version_of(self.version):
            return False
        with self.lock:
            self.quiet_until = time.monotonic() + QUIET_S
            self.listener.close()
        return True

    def _open(self, port: int) -> bool:
        with self.lock:
            if time.monotonic() < self.quiet_until:
                return False
            self.listener.update(True, port, self.make_server)
            held = self.listener.server is not None
        if held:
            self._note(HOLDER)
        return held

    def _read(self, name: str) -> tuple:
        """(the version, the loopback port) a note names, or ((), 0)."""
        try:
            found = json.loads((self.data_dir / name).read_text(encoding="utf-8"))
            port = found["port"]
            if type(port) is int and 0 < port < 65536:
                return version_of(found["version"]), port
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            pass
        return (), 0

    def _call(self, port: int, path: str, method: str = "GET"):
        """`ask` with a limit on the whole call: None when there is no answer within DEADLINE_S."""
        said: list = []
        thread = threading.Thread(target=lambda: said.append(self.ask(port, self.token, path, method)), daemon=True)
        thread.start()
        thread.join(DEADLINE_S)
        return said[0] if said else None

    def _note(self, name: str) -> None:
        if self._read(name) == (version_of(self.version), self.own_port):
            return
        try:
            tmp = phone._write(self.data_dir / name, json.dumps({"version": self.version, "port": self.own_port}))
            os.replace(tmp, self.data_dir / name)
        except OSError:
            pass  # tried again the next time

    def _newer_runs(self) -> bool:
        """Whether the server in the newest note still answers and is newer than this one."""
        version, port = self._read(NEWEST)
        mine = version_of(self.version)
        if version <= mine:
            return False
        said = self._call(port, ASK)
        return isinstance(said, dict) and version_of(said.get("version")) > mine

    def _ask_holder(self) -> bool:
        """Ask an older holder to give the port up; True when it did."""
        version, port = self._read(HOLDER)
        if not port or version >= version_of(self.version):
            return False
        said = self._call(port, RELEASE + self.version, "POST")
        return isinstance(said, dict) and said.get("released") is True
