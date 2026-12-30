"""What this computer is called on the user's Tailscale network, from the installed client's `status --json`.

Only the client's own answer about this computer is used: its address and, with MagicDNS on, its DNS name and that
name's first label. The client is run from its usual places only, with a small environment. With no
client, or one that is stopped, signed out, slow, failing or unreadable, there are no names. The answer is kept for
TTL_S, so the client is not run for every request and a change is followed soon.

ORCHESTRA_TAILSCALE=off in the environment keeps the client from being run.

Standard library only. No model calls.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import subprocess
import tempfile
import threading
import time

PLACES = ("/Applications/Tailscale.app/Contents/MacOS/Tailscale", "/opt/homebrew/bin/tailscale",
          "/usr/local/bin/tailscale")
TIMEOUT_S = 3.0
TTL_S = 20.0
MOST_BYTES = 4 << 20
RANGE = ipaddress.ip_network("100.64.0.0/10")  # the addresses Tailscale gives out
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_DNS_NAME = re.compile(rf"(?=.{{1,253}}$){_LABEL}(?:\.{_LABEL})+")
_lock = threading.Lock()
_kept: list = []  # [when, names]


def _command() -> str | None:
    return next((place for place in PLACES if os.path.isfile(place) and os.access(place, os.X_OK)), None)


def _environment() -> dict:
    return {"HOME": os.environ.get("HOME", "/"), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "TAILSCALE_BE_CLI": "1"}


def parse(text: str) -> dict:
    """{hosts, address}: the names a request may give this computer by, and the one to show. Empty when the text is not
    the status of a running, signed-in client."""
    none = {"hosts": [], "address": ""}
    try:
        status = json.loads(text)
        if status["BackendState"] != "Running":
            return none
        mine = status["Self"]
        name = mine.get("DNSName")
        given = mine.get("TailscaleIPs") or []
        tailnet = status.get("CurrentTailnet") or {}
        by_name = tailnet.get("MagicDNSEnabled") is True
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return none
    name = name.rstrip(".").lower() if isinstance(name, str) else ""
    if not (by_name and _DNS_NAME.fullmatch(name)):
        name = ""
    addresses = []
    for one in given if isinstance(given, list) else []:
        try:
            found = ipaddress.ip_address(one) if isinstance(one, str) else None
        except ValueError:
            continue
        if found is not None and found.version == 4 and found in RANGE:  # the listener is IPv4 only
            addresses.append(str(found))
    hosts = ([name, name.split(".")[0]] if name else []) + addresses
    shown = name or (addresses[0] if addresses else "")
    return {"hosts": hosts, "address": shown}


def _ask() -> dict:
    command = _command()
    if not command:
        return parse("")
    try:
        # a file, not a pipe: nothing the client leaves running can hold this open past the time limit
        with tempfile.TemporaryFile() as out:
            done = subprocess.run([command, "status", "--json"], stdin=subprocess.DEVNULL, stdout=out,
                                  stderr=subprocess.DEVNULL, timeout=TIMEOUT_S,
                                  env=_environment())
            if done.returncode != 0:
                return parse("")
            out.seek(0)
            return parse(out.read(MOST_BYTES).decode("utf-8", "replace"))
    except (OSError, subprocess.SubprocessError):
        return parse("")


def current() -> dict:
    """`parse` of the client's status now, or of at most TTL_S ago."""
    if os.environ.get("ORCHESTRA_TAILSCALE") == "off":
        return parse("")
    with _lock:
        if not _kept or time.monotonic() - _kept[0] >= TTL_S:
            found = _ask()
            _kept[:] = [time.monotonic(), found]
        return _kept[1]


def forget() -> None:
    """Drop the kept answer."""
    with _lock:
        _kept.clear()
