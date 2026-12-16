"""The Library: the row an atlas keeps in the Library artifact, which artifact the Library is, and its page.

entry    the row for this atlas, from the config and the build record (no network, no artifact tools)
library  the recorded Library ({"slug", "url"} in <data>/library.json), or its page's path and version
"""
import datetime, json, os, pathlib, re, subprocess, sys

PAGE = pathlib.Path(__file__).resolve().parent.parent.parent / 'assets' / 'library.html'
VERSION = re.compile(r'<meta\s+name="charter-library"\s+content="(\d+)"')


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


def entry_id(root, project):
    return owner_name(remote_url(root)) or clean(project) or 'project'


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
    print(json.dumps({'path': 'atlases/' + entry_id(root, project), 'data': data}))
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
