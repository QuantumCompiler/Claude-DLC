"""The throwaway server of web QA: 127.0.0.1 only, a free port, GET and HEAD only, a copy of one folder, no listing
and no path outside it."""
from __future__ import annotations

import contextlib
import mimetypes
import shutil
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import QaError


def resolve(root: Path, url: str) -> Path | None:
    """The file a request path names inside `root` (a resolved folder), or None."""
    path = unquote(urlsplit(url).path)
    parts = path.split('/')
    if not path.startswith('/') or '..' in parts or '\0' in path or '\\' in path:
        return None
    try:
        found = root.joinpath(*[p for p in parts if p]).resolve(strict=True)
        if found.is_dir():
            if not path.endswith('/'):
                return None
            found = (found / 'index.html').resolve(strict=True)
    except (OSError, ValueError, RuntimeError):
        return None
    return found if root in found.parents and found.is_file() else None


class _Handler(BaseHTTPRequestHandler):
    root: Path

    def log_message(self, *args):
        pass

    def _refuse(self, status: int) -> None:
        self.send_response(status)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def _serve(self, body: bool) -> None:
        # another name for this address (DNS rebinding) is not this server
        if self.headers.get('Host') != f'127.0.0.1:{self.server.server_address[1]}':
            return self._refuse(403)
        file = resolve(self.root, self.path)
        if file is None:
            return self._refuse(404)
        try:
            data = file.read_bytes()
        except OSError:
            return self._refuse(404)
        self.send_response(200)
        self.send_header('Content-Type', mimetypes.guess_type(file.name)[0] or 'application/octet-stream')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if body:
            self.wfile.write(data)

    def do_GET(self):
        self._serve(True)

    def do_HEAD(self):
        self._serve(False)

    def do_POST(self):
        self._refuse(405)

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_POST


@contextlib.contextmanager
def served(folder):
    """Serves a copy of `folder`; yields the origin. The server and the copy are gone afterwards."""
    source = Path(folder).resolve()
    if not (source / 'index.html').is_file():
        raise QaError(f'{folder} is not a folder with an index.html')
    with tempfile.TemporaryDirectory(prefix='foundry-qa-web-') as temporary:
        root = Path(temporary).resolve() / 'site'
        try:
            shutil.copytree(source, root, symlinks=True)  # a link that leaves the copy is then refused
        except (OSError, shutil.Error) as e:
            raise QaError(f'{folder} could not be copied: {e}') from None
        server = ThreadingHTTPServer(('127.0.0.1', 0), type('Handler', (_Handler,), {'root': root}))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_address[1]}'
        finally:
            server.shutdown()
            server.server_close()
