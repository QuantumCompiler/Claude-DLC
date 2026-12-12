"""Findings as PR/MR comments: built as a draft first, posted only after the user says yes."""
import json
from pathlib import Path

from . import LEVEL_ICON, LEVEL_LABEL, forge, report


def _load(d: Path, name):
    return json.loads((d / name).read_text())


def comment_body(f) -> str:
    parts = [f"**{LEVEL_ICON[f['level']]} {LEVEL_LABEL[f['level']]} · {f['title']}**", f['blurb'].strip()]
    if f.get('beyond_diff'):
        parts.append(f"**Beyond the diff:** {f['beyond_diff'].strip()}")
    if f.get('fix'):
        parts.append(f"**Suggested fix:**\n```{f.get('fix_lang', '')}\n{f['fix'].rstrip()}\n```")
    parts.append(f"<sub>counsel-review · found by {', '.join(f['skills'])} · confidence: {f['confidence']}</sub>")
    return '\n\n'.join(parts)


def _summary(found, outside) -> str:
    out = ['## counsel-review', report.counts_table(found['counts'])]
    if outside:
        out.append('**Findings outside the changed lines**')
        out.extend(report.finding_block(f) for f in outside)
    elif not found['findings']:
        out.append('No findings.')
    return '\n\n'.join(out)


def _open_pr(kind, change, runner) -> int:
    try:
        if kind == 'github':
            raw = runner(['gh', 'pr', 'view', '--json', 'number,url'], cwd=change['repo_root'])
            return int(json.loads(raw)['number'])
        raw = runner(['glab', 'mr', 'view', '-F', 'json'], cwd=change['repo_root'])
        return int(json.loads(raw)['iid'])
    except (forge.ForgeError, ValueError, KeyError):
        raise forge.ForgeError(f"no open PR/MR for {change['head']}; open one first, or use --output session or md")


def build(run_dir, runner=forge.run_cli) -> dict:
    d = Path(run_dir)
    change = _load(d, 'change.json')
    found = _load(d, 'findings.json')
    kind = change.get('forge') or _load(d, 'state.json')['inputs'].get('forge')
    if kind not in ('github', 'gitlab'):
        raise forge.ForgeError("can't post: this repository's remote isn't recognised as GitHub or GitLab")
    number = change['pr']['number'] if change.get('pr') else _open_pr(kind, change, runner)
    inline = [{'id': f['id'], 'path': f['file'], 'start_line': f['start_line'], 'line': f['end_line'],
               'body': comment_body(f)} for f in found['findings'] if f.get('in_diff')]
    outside = [f for f in found['findings'] if not f.get('in_diff')]
    payload = {'forge': kind, 'number': number, 'head_sha': change['head_sha'], 'base_sha': change['base_sha'],
               'inline': inline, 'summary': _summary(found, outside)}
    (d / 'comments.json').write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    return payload


def post(run_dir, yes: bool, runner=forge.run_cli) -> dict:
    if not yes:
        raise ValueError('not confirmed: show the draft to the user and pass --yes only after they agree')
    d = Path(run_dir)
    p = _load(d, 'comments.json')
    cwd = _load(d, 'change.json')['repo_root']
    n = p['number']
    if p['forge'] == 'github':
        cs = []
        for c in p['inline']:
            item = {'path': c['path'], 'line': c['line'], 'side': 'RIGHT', 'body': c['body']}
            if c['start_line'] != c['line']:
                item.update(start_line=c['start_line'], start_side='RIGHT')
            cs.append(item)
        body = {'commit_id': p['head_sha'], 'event': 'COMMENT', 'body': p['summary'], 'comments': cs}
        raw = runner(['gh', 'api', '--method', 'POST', f'repos/{{owner}}/{{repo}}/pulls/{n}/reviews', '--input', '-'],
                     cwd=cwd, stdin=json.dumps(body))
        url = (json.loads(raw or '{}') or {}).get('html_url')
        return {'posted': len(cs), 'url': url}
    for c in p['inline']:
        body = {'body': c['body'], 'position': {'position_type': 'text', 'base_sha': p['base_sha'],
                                                'start_sha': p['base_sha'], 'head_sha': p['head_sha'],
                                                'new_path': c['path'], 'new_line': c['line']}}
        runner(['glab', 'api', '--method', 'POST', f'projects/:id/merge_requests/{n}/discussions', '--input', '-'],
               cwd=cwd, stdin=json.dumps(body))
    runner(['glab', 'api', '--method', 'POST', f'projects/:id/merge_requests/{n}/notes', '--input', '-'],
           cwd=cwd, stdin=json.dumps({'body': p['summary']}))
    return {'posted': len(p['inline']), 'url': None}
