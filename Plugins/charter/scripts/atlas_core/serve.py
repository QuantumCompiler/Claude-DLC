"""Serve a built atlas folder on 127.0.0.1 only, and keep one server per folder.

The state file <data>/serve/<hash of the folder>.json holds {"url", "pid", "folder"}. A recorded server is reused
only when it still answers for that folder: its response carries the header X-Atlas-Folder, the folder's real path.
"""
import hashlib, http.server, json, os, pathlib, subprocess, sys, urllib.request

import gate, library, plan

HOST = '127.0.0.1'
HEADER = 'X-Atlas-Folder'


def folder_of(args):
    cfg = gate.load_config(args.config)
    if not cfg.get('out'):
        sys.exit('the config has no "out" folder')
    folder = (pathlib.Path(args.root).resolve() / cfg['out']).resolve()
    if not (folder / 'index.html').is_file():
        sys.exit(f'{folder / "index.html"} is not there; build first')
    return folder


def handler_for(folder):
    root = os.path.realpath(folder)

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=root, **kw)

        def inside(self):
            real = os.path.realpath(self.translate_path(self.path))
            return real == root or real.startswith(root + os.sep)

        def named(self):
            """Whether the request names this computer at this server's port: a page elsewhere that points its own
            name at 127.0.0.1 is refused."""
            port = self.server.server_address[1]
            names = ('127.0.0.1', 'localhost', '[::1]')
            return (self.headers.get('Host') or '').lower() in [f'{n}:{port}' for n in names]

        def send_head(self):
            if not self.named():
                self.send_error(403, 'Forbidden')
                return None
            if not self.inside():
                self.send_error(404, 'Not found')
                return None
            return super().send_head()

        def end_headers(self):
            self.send_header(HEADER, root)
            super().end_headers()

        def log_message(self, *a):
            pass

    return Handler


def serve(args):
    folder = folder_of(args)
    if args.background:
        return background(args, folder)
    httpd = http.server.ThreadingHTTPServer((HOST, args.port), handler_for(folder))
    httpd.daemon_threads = True
    print(f'http://{HOST}:{httpd.server_address[1]}/index.html', flush=True)
    data = args.data or os.environ.get('CLAUDE_PLUGIN_DATA')
    if data:
        try:
            library.register_atlas(gate.load_config(args.config), pathlib.Path(args.root).resolve(), data)
        except (Exception, SystemExit):
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


def state_path(args, folder):
    key = hashlib.sha256(str(folder).encode()).hexdigest()[:12]
    return pathlib.Path(plan.data_dir(args)) / 'serve' / f'{key}.json'


def answers(url, folder):
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            return r.status == 200 and r.headers.get(HEADER) == os.path.realpath(folder)
    except (OSError, ValueError):
        return False


def background(args, folder):
    sp = state_path(args, folder)
    try:
        rec = json.loads(sp.read_text(encoding='utf-8'))
        if answers(rec['url'], folder):
            print(rec['url'], flush=True)
            return 0
    except (OSError, ValueError, KeyError, TypeError):
        pass
    cmd = [sys.executable, str(pathlib.Path(__file__).resolve().parent.parent / 'atlas.py'), 'serve',
           '--config', args.config, '--root', args.root, '--port', str(args.port)]
    if args.data: cmd += ['--data', args.data]
    p =subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    line = p.stdout.readline().decode().strip()
    p.stdout.close()
    if not line.startswith('http://'):
        p.kill(); p.wait()
        sys.exit('the server did not start')
    sp.parent.mkdir(parents=True, exist_ok=True)
    sp.write_text(json.dumps({'url': line, 'pid': p.pid, 'folder': str(folder)}), encoding='utf-8')
    print(line, flush=True)
    return 0
