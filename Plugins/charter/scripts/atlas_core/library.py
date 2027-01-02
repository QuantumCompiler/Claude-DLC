"""The Library: the row an atlas keeps in the Library artifact, which artifact the Library is, and its page.

entry    the row for this atlas, from the config and the build record (no network, no artifact tools)
library  the recorded Library ({"slug", "url"} in <data>/library.json), or its page's path and version
phone-card  what to write in the Library for Orchestra's phone page, from the addresses Orchestra printed
"""
import datetime, ipaddress, json, os, pathlib, re, subprocess, sys

import project_key

PAGE = pathlib.Path(__file__).resolve().parent.parent.parent / 'assets' / 'library.html'
VERSION = re.compile(r'<meta\s+name="charter-library"\s+content="(\d+)"')


# The Library's one row for Orchestra's phone page, in its own collection. The page checks an address the same way.
PHONE_CARD = 'phone/orchestra'
ADDRESS = re.compile(r'http://([a-z0-9.-]+)(?::([1-9][0-9]{0,4}))?')
LABEL = re.compile(r'[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?')
LOCAL_NETS = tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10'))


def good_address(url):
    """Whether `url` is a plain http address of a machine on the user's own networks: a .local name, a private or
    Tailscale IPv4 address or a *.ts.net name, with an optional port and nothing else."""
    m = ADDRESS.fullmatch(url) if isinstance(url, str) else None
    if not m or int(m.group(2) or 80) > 65535:
        return False
    host = m.group(1)
    if re.fullmatch(r'[0-9.]+', host):
        try:
            ip = ipaddress.IPv4Address(host)
        except ValueError:
            return False
        return any(ip in net for net in LOCAL_NETS)
    parts = host.split('.')
    if not all(LABEL.fullmatch(p) for p in parts):
        return False
    return (len(parts) == 2 and parts[1] == 'local') or (len(parts) >= 3 and host.endswith('.ts.net'))


def phone_card(args):
    """What to do with the Orchestra card, from what Orchestra's phone-addresses printed. Never fails."""
    found = read_json(args.addresses)
    if not isinstance(found, dict) or not all(isinstance(found.get(k), str) for k in ('home', 'away')):
        print(json.dumps({'keep': True}))
        return 0
    good = {k: found[k] for k in ('home', 'away') if good_address(found[k])}
    refused = [k for k in ('home', 'away') if found[k] and k not in good]
    out = {'path': PHONE_CARD, **({'set': good} if good else {'delete': True}), **({'refused': refused} if refused else {})}
    print(json.dumps(out))
    return 0


def read_json(path):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def clean(text):
    """Only letters, digits, '-', '_' and '.' remain, and no dot at either end: a valid database document id."""
    return re.sub(r'[^A-Za-z0-9_.-]', '', text or '').strip('.')


def remote_url(root):
    """The URL of the repository's `origin` remote, else its first remote, else ''."""
    def git(*a):
        try:
            r = subprocess.run(['git', '-C', str(root), *a], capture_output=True, text=True)
        except OSError:
            return ''
        return r.stdout.strip() if r.returncode == 0 else ''
    names = git('remote').split()
    if not names: return ''
    return git('remote', 'get-url', 'origin' if 'origin' in names else names[0])


def owner_name(url):
    """owner-name from an https, ssh:// or scp-style (git@host:owner/name.git) remote; '' when it has none."""
    path = re.sub(r'^[a-z][a-z0-9+.-]*://[^/]*', '', url.strip()) if '://' in url else url.strip().split(':', 1)[-1]
    parts = [p for p in re.sub(r'\.git$', '', path.rstrip('/')).split('/') if p]
    return clean('-'.join(parts[-2:])) if len(parts) >= 2 else ''


def old_ids(root, project):
    """The one id this project's row had before the project key: owner-name from the remote, else from "project"
    (never both: with a remote, a row named after "project" belongs to some other project)."""
    return [owner_name(remote_url(root)) or clean(project) or 'project']


def replaces(root, project, ident):
    """The paths an earlier row of this project may sit at: the old ids and the aliases, not the new path, no duplicates."""
    new = 'atlases/' + ident['key']
    out = []
    for i in [*old_ids(root, project), *ident.get('aliases', [])]:
        p = 'atlases/' + i
        if p != new and p not in out: out.append(p)
    return out


def main_folder(ident):
    """The main folder of the repository a checkout belongs to (the parent of its common git folder, when that is
    named .git and exists), else None."""
    common = ident.get('common_dir')
    if not common: return None
    c = pathlib.Path(common)
    return str(c.parent) if c.name == '.git' and c.parent.is_dir() else None


def register_atlas(cfg, root, data):
    """Record this project in the shared registry with the build's counts. Never fails the caller.
    Returns None when it recorded the project or there is no hub; else why the hub was to be written and was not.
    A checkout in a temporary folder (a worktree) of a repository whose main folder is not temporary is recorded
    with that main folder as its path."""
    try:
        hub = project_key.hub_root(data)
        if hub is None: return None
        ident = project_key.identify(root)
        if project_key.throwaway(ident.get('path')):
            main = main_folder(ident)
            if main and not project_key.throwaway(main):
                ident = dict(ident, path=main)
            elif project_key.real_hub(hub):
                return f'{root} is in a temporary folder'
        rec = read_json(pathlib.Path(root) / cfg['out'] / 'tickets' / 'built-files.json') if cfg.get('out') else None
        s = rec.get('summary') if isinstance(rec, dict) else None
        summary = None
        if isinstance(s, dict) and all(k in s for k in ('closed', 'total', 'needs_you')):
            summary = [{'label': 'tickets closed', 'value': s['closed']}, {'label': 'tickets total', 'value': s['total']},
                       {'label': 'waiting for you', 'value': s['needs_you']}]
            if s.get('cancelled'): summary.append({'label': 'tickets cancelled', 'value': s['cancelled']})
        done = project_key.register(hub, 'charter', ident, summary=summary, route='atlas',
                                    url=str((cfg.get('artifact') or {}).get('url') or ''))
        return None if done else f'the hub at {hub} could not be written'
    except Exception as e:
        return f'{type(e).__name__}: {e}'


def entry(args):
    try:
        cfg = json.loads(pathlib.Path(args.config).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        sys.exit(f'{args.config}: cannot be read: {e}')
    if not isinstance(cfg, dict) or not cfg.get('out'):
        sys.exit('the config has no "out" folder')
    root = pathlib.Path(args.root).resolve()
    url = (cfg.get('artifact') or {}).get('url')
    if not url:
        sys.exit('the atlas has no artifact.url: publish it first')
    rec = read_json(root / cfg['out'] / 'tickets' / 'built-files.json')
    if rec is None:
        sys.exit(f'the atlas is not built: no readable {cfg["out"]}/tickets/built-files.json')
    s = rec.get('summary') if isinstance(rec, dict) else None
    if not isinstance(s, dict) or any(k not in s for k in ('closed', 'total', 'building', 'needs_you')):
        sys.exit('the build record has no summary: build the atlas again')
    project = cfg.get('project') or 'Project'
    data = {'name': project, 'url': url, 'published': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'closed': s['closed'], 'total': s['total'], 'building': s['building'], 'needs_you': s['needs_you']}
    if s.get('cancelled'): data['cancelled'] = s['cancelled']
    ident = project_key.identify(root)
    print(json.dumps({'path': 'atlases/' + ident['key'], 'data': data, 'replaces': replaces(root, project, ident)}))
    return 0


def library(args):
    if args.page:
        m = VERSION.search(PAGE.read_text(encoding='utf-8'))
        print(json.dumps({'path': str(PAGE), 'version': int(m.group(1)) if m else 0}))
        return 0
    folder = args.data or os.environ.get('CLAUDE_PLUGIN_DATA')
    if not folder:
        sys.exit('no data folder: pass --data or set CLAUDE_PLUGIN_DATA')
    f = pathlib.Path(folder) / 'library.json'
    if args.set:
        if not args.slug or not args.url:
            sys.exit('library --set needs --slug and --url')
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({'slug': args.slug, 'url': args.url}, indent=1), encoding='utf-8')
        print(json.dumps({'slug': args.slug, 'url': args.url}))
        return 0
    d = read_json(f)
    if isinstance(d, dict) and d.get('slug') and d.get('url'):
        print(json.dumps({'slug': d['slug'], 'url': d['url']}))
    else:
        print('none')
    return 0
