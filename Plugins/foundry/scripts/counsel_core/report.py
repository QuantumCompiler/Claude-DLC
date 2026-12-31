"""The review as markdown: shown in the session or written to .counsel-review/reports/."""
import json
import re
import time
from pathlib import Path

from . import LEVEL_ICON, LEVEL_LABEL, LEVELS, coverage, gitx

LANG = {'.py': 'py', '.ts': 'ts', '.tsx': 'tsx', '.js': 'js', '.jsx': 'jsx', '.mjs': 'js', '.go': 'go', '.rs': 'rust',
        '.swift': 'swift', '.kt': 'kotlin', '.java': 'java', '.rb': 'ruby', '.php': 'php', '.cs': 'csharp',
        '.c': 'c', '.h': 'c', '.cc': 'cpp', '.cpp': 'cpp', '.hpp': 'cpp', '.m': 'objc', '.sql': 'sql', '.sh': 'bash',
        '.yml': 'yaml', '.yaml': 'yaml', '.json': 'json', '.toml': 'toml', '.md': 'markdown', '.html': 'html',
        '.css': 'css', '.scss': 'scss', '.vue': 'vue', '.svelte': 'svelte', '.dart': 'dart', '.scala': 'scala'}


def _load(run_dir: Path, name, default=None):
    f = run_dir / name
    return json.loads(f.read_text()) if f.exists() else default


def lang_of(path: str) -> str:
    return LANG.get(Path(path).suffix.lower(), '')


def skill_names(f) -> str:
    """The skills that found it."""
    return ', '.join(f['skills'])


def location(f) -> str:
    lines = f"{f['start_line']}" if f['start_line'] == f['end_line'] else f"{f['start_line']}-{f['end_line']}"
    loc = f"**{f['file']}:{lines}** · found by {skill_names(f)} · confidence: {f['confidence']}"
    if not f.get('in_diff', True):
        loc += ' · outside the changed lines'
    return loc


def code_block(f) -> str:
    sn = f['snippet']
    last = sn['start'] + len(sn['lines']) - 1
    width = len(str(last))
    flagged = set(sn['flagged'])
    rows = [f"{n:>{width}} {'▶' if n in flagged else ' '} {text}".rstrip()
            for n, text in enumerate(sn['lines'], sn['start'])]
    return f"```{lang_of(f['file'])}\n" + '\n'.join(rows) + '\n```'


def finding_block(f, evidence=True) -> str:
    from .comments import comment_text
    parts = [f"### {LEVEL_ICON[f['level']]} {LEVEL_LABEL[f['level']]} · {f['title']}", location(f), code_block(f),
             comment_text(f)]
    # evidence: the full report, with the reviewer's evidence and context; without it, the short version you
    # hand on (only what you added, your note, and the fix if you included it).
    if evidence:
        points = f.get('evidence') or []
        if isinstance(points, str):
            points = [points]
        if points:
            parts.append('**Evidence:**\n' + '\n'.join(f'- {p}' for p in points))
        also = [x for x in (f.get('locations') or [])[1:]]
        if also:
            parts.append('**Also see:**\n' + '\n'.join(
                f"- `{x['file']}:{x['start_line']}{'' if x['start_line'] == x['end_line'] else '-' + str(x['end_line'])}`"
                + (f" · {x['why']}" if x.get('why') else '') for x in also))
        if f.get('beyond_diff'):
            parts.append(f"**Reviewer context:** {f['beyond_diff'].strip()}")
    if f.get('fix'):
        parts.append(f"**Suggested fix:**\n\n```{f.get('fix_lang', '')}\n{f['fix'].rstrip()}\n```")
    if f.get('signature'):
        parts.append(f['signature'])
    return '\n\n'.join(parts)


def counts_table(counts) -> str:
    head = '| ' + ' | '.join(f'{LEVEL_ICON[lv]} {LEVEL_LABEL[lv]}' for lv in LEVELS) + ' |'
    return '\n'.join([head, '|---|---|---|', '| ' + ' | '.join(str(counts.get(lv, 0)) for lv in LEVELS) + ' |'])


DECISION_WORDS = {'approve': 'Approved', 'request_changes': 'Changes requested', 'comment': 'Comments only'}


def render(run_dir, picked=False, from_report=None) -> str:
    """The review as Markdown. picked: only the findings you added in the app, each with your note, as
    something to hand to someone else (so without the reviewers' notes to you on why each is real).
    from_report: a generated report, with its summary, decision and findings as they were frozen."""
    run_dir = Path(run_dir)
    change = _load(run_dir, 'change.json')
    if from_report is not None:
        picked = True
        found = {'findings': from_report['findings'], 'counts': from_report['counts'], 'rejected': []}
    elif picked:
        from . import triage
        found = triage.picked(run_dir)
    else:
        found = _load(run_dir, 'findings.json', {'findings': [], 'rejected': [], 'counts': {}})
    plan = _load(run_dir, 'plan.json', {'run': [], 'skipped': []})
    state = _load(run_dir, 'state.json', {})
    when = time.strftime('%Y-%m-%d %H:%M', time.localtime(state.get('started_at', time.time())))
    skills_run = len(plan.get('run', [])) or len({s for f in found['findings'] for s in f['skills']})

    out = [f"# Foundry review · {change['head']} → {change['base']}"]
    pr = change.get('pr')
    if pr:
        out.append(f"Reviewing [#{pr['number']} {pr['title']}]({pr['url']}) by @{pr['author']}")
    n = change['stats']['files']
    meta = f"{n} file{'' if n == 1 else 's'} changed · {skills_run} skill{'' if skills_run == 1 else 's'} run · {when}"
    if change.get('uncommitted'):
        meta += ' · includes uncommitted changes'
    out.append(meta)
    if from_report is not None:
        out.append(f"**Decision:** {DECISION_WORDS.get(from_report['decision'], from_report['decision'])}")
        if from_report['summary']:
            out.append(from_report['summary'])
    elif picked:
        from . import triage
        comment = triage.load(run_dir)['review']['comment'].strip()
        if comment:
            out.append(comment)
    unread, total = coverage.of(run_dir), coverage.total(run_dir)
    if unread:  # said before the findings; the names are at the end
        out.append(f'**Not a complete review: {coverage.headline(len(unread), total)}** (listed below).')
    out.append(counts_table(found['counts']))
    if found['findings']:
        out.extend(finding_block(f, evidence=not picked) for f in found['findings'])
    else:
        out.append('No findings in the files read.' if unread else 'No findings.')
    if found.get('rejected'):
        n = len(found['rejected'])
        out.append(f"_{n} reported finding{' was' if n == 1 else 's were'} dropped because "
                   f"{'it' if n == 1 else 'they'} did not point at real lines or were malformed._")
    if unread:
        out.append('## Files not read\n\n' + coverage.section(unread, total))
    if plan.get('skipped'):
        out.append('## Skills not run\n\n' + '\n'.join(f"- `{s['skill']}`: {s.get('why', '')}".rstrip(': ')
                                                       for s in plan['skipped']))
    return '\n\n'.join(out) + '\n'


def _exclude(repo_root: Path) -> None:
    common = Path(gitx.run(['rev-parse', '--git-common-dir'], repo_root).strip())
    if not common.is_absolute():
        common = repo_root / common
    f = common / 'info' / 'exclude'
    f.parent.mkdir(parents=True, exist_ok=True)
    text = f.read_text() if f.exists() else ''
    if '.counsel-review/' not in text.splitlines():
        f.write_text(text + ('' if text.endswith('\n') or not text else '\n') + '.counsel-review/\n')


def write_md(run_dir, picked=False, from_report=False) -> Path:
    """Writes the review as a Markdown file. from_report: the latest generated report, recorded with it."""
    run_dir = Path(run_dir)
    rep = None
    if from_report:
        from . import generated
        rep = generated.latest(run_dir)
        if rep is None:
            raise ValueError('generate a report first: Markdown is made from a generated report')
    elif picked:
        from . import triage
        waiting = [f['id'] for f in triage.picked(run_dir)['findings'] if f.get('pending')]
        if waiting:
            raise ValueError(f"write the comments first: {', '.join(waiting)} (counsel written --run … --finding …)")
    change = _load(run_dir, 'change.json')
    if change.get('diff_only'):
        d = run_dir / 'reports'  # no repository on this machine: the report stays with the review
    else:
        repo = Path(change['repo_root'])
        _exclude(repo)
        d = repo / '.counsel-review' / 'reports'
    d.mkdir(parents=True, exist_ok=True)
    branch = re.sub(r'[^A-Za-z0-9._-]+', '-', change['head']).strip('-') or 'head'
    tag = f"-report-{rep['n']}" if rep else '-picked' if picked else ''
    path = d / f"{branch}-{time.strftime('%Y%m%d-%H%M')}{tag}.md"
    path.write_text(render(run_dir, picked=picked, from_report=rep))
    if rep:
        generated.record_export(run_dir, rep['n'], str(path))
    return path
