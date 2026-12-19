"""What Create can make. One entry in KINDS per kind of thing: the Create chat, the page and `counsel.py create`
all read it from here, so adding a kind is adding an entry and nothing else.

An entry: id, title, writes (what it writes and where, said to the person and the model), starter (what the page's
button says to the chat), guide (the draft's shape and rules, for the model), see (where the result shows in the app),
existing() (what there already is), check(draft) -> (problems, draft as it would be saved), lines(draft) (the draft in
readable lines) and save(draft) -> (what was saved, in words). A kind saved only from the app page has post(draft) ->
{path, body} in place of save: the page sends that itself when the person presses Save, and Claude can't. A kind
that isn't here yet has only id, title, writes and note.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from . import auto, builds, catalog, create, paths, routines, settings

LOOK_START, LOOK_END = '/* counsel-review look: start */', '/* counsel-review look: end */'
TOKENS = Path(__file__).resolve().parents[2] / 'app' / 'dist' / 'assets'
THEMES = ('both', 'light', 'dark')
VALUE = re.compile(r"^[#A-Za-z0-9 ,.%()'\"_+*/-]{1,120}$")
# Left to the Settings page: what opens the app to the network, and what caps how much runs by itself.
CHAT_SETTINGS = ('mode', 'routine', 'hunter_model', 'reviewer_model', 'gitlab_hosts', 'signature', 'inbox', 'inbox_every')


def _object(draft) -> dict:
    return draft if isinstance(draft, dict) else {}


# ---------- review skill ----------

def _skill_existing():
    return [{'name': k['name'], 'applies': k['applies'], 'local': k['local'], 'source': k['source']} for k in catalog.skills().values()]


def _skill_check(draft):
    return create.check({'skills': [draft], 'routine': None}), draft


def _skill_lines(s):
    levels = _object(s.get('levels'))
    return [f"New skill \"{s.get('name')}\": {s.get('applies')}",
            f"  Critical: {levels.get('critical')}", f"  Medium: {levels.get('medium')}", f"  Low: {levels.get('low')}"]


def _skill_save(s):
    written = create.save({'skills': [s], 'routine': None})['written']
    return f"Saved the skill \"{s['name']}\": {', '.join(written)}. Add it to a routine under Routines & Skills."


# ---------- routine ----------

def _routine_existing():
    return {'routines': routines.names(), 'skills': _skill_existing()}


def _routine_check(draft):
    return create.check({'skills': [], 'routine': draft}), draft


def _routine_lines(r):
    skills = 'all skills' if r.get('skills') == 'all' else ', '.join(map(str, r.get('skills') or []))
    out = [f"Routine \"{r.get('name')}\"", f'  skills: {skills}',
           f"  {'the hunter chooses for each change' if r.get('hunter') else 'every skill always runs'}"
           f" · minimum level: {r.get('min_level')}"]
    return out + ([f"  notes: {r['notes']}"] if r.get('notes') else [])


def _routine_save(r):
    written = create.save({'skills': [], 'routine': r})['written']
    name = r['name']
    return (f"Saved the routine \"{name}\": {', '.join(written)}. Use it with /foundry:run self --routine {name}, "
            'or pick it under New review.')


# ---------- automation policy ----------

def _policy_existing():
    return {'policies': [{k: p[k] for k in ('name', 'title', 'on', 'mode', 'repos', 'routine')} for p in auto.all_policies()],
            'routines': routines.names()}


def _policy_check(draft):
    raw = dict(_object(draft)) | {'on': False, 'mode': 'draft'}  # switching on and posting are chosen on the page
    problems = auto.problems(raw)
    if problems:
        return problems, raw
    p = auto.normalized(raw)
    if any(x['name'] == p['name'] for x in auto.all_policies()):
        return [f"there is already a policy named {p['name']}; choose another name"], p
    return [], p


def _policy_lines(p):
    again = ', '.join(p['review_again']) or 'never'
    copy = f"your copy at {p['folder']}" if p['copy'] == 'local' else {'clone': 'a fresh clone', 'diff': 'the diff only'}[p['copy']]
    return [f"Automatic review policy \"{p['name']}\"", f"  repositories: {', '.join(p['repos'])}",
            f"  authors: {', '.join(p['authors']) or 'anyone who asks you'}",
            f"  routine: {p['routine']} · from: {copy} · reviews again on: {again}",
            f"  if posting is switched on: comments from {p['post_min_level']} up, at most {p['max_comments']}; "
            f"approve when {p['approve_when']}; request changes on {p['request_changes_on']}",
            *([f"  comment guidance: {p['comment_guidance']}"] if p['comment_guidance'] else []),
            '  Saved switched off and in draft mode: nothing runs or is posted until you change that under Automation.']


def _policy_post(p):
    return {'path': '/api/auto', 'body': {'do': 'save', 'policy': p}}


def _policy_guide() -> str:
    return ('The draft is one policy object. Keys and defaults: ' + json.dumps(auto.DEFAULTS, ensure_ascii=False) +
            '. name: lowercase letters, digits, dashes. repos: host/owner/name. review_again: any of ' +
            ', '.join(auto.AGAIN) + '. copy: ' + ', '.join(auto.COPIES) + '. Keys you leave out keep their default. '
            '"on" and "mode" are always saved as off and draft: say that switching it on is done under Automation. '
            'Ask which repositories and whose requests; do not guess them.' + NONE_YET)


# ---------- settings ----------

def _settings_existing():
    return [r for r in settings.describe()['settings'] if r['key'] in CHAT_SETTINGS]


def _settings_check(draft):
    values = _object(_object(draft).get('set'))
    if not values:
        return ['the draft is {"set": {"<setting>": "<value>"}} with at least one setting'], draft
    out, clean = [], {}
    for key, value in values.items():
        text = ', '.join(map(str, value)) if isinstance(value, list) else str(value)
        if key not in CHAT_SETTINGS:
            out.append(f"{key} can't be changed here; this chat changes {', '.join(CHAT_SETTINGS)}")
            continue
        try:
            settings._parse(key, text)
        except (ValueError, OSError) as e:
            out.append(str(e))
        clean[key] = text
    return out, {'set': clean}


def _settings_lines(d):
    now = {r['key']: r['value'] for r in settings.describe()['settings']}

    def show(v):
        return (', '.join(v) if isinstance(v, list) else str(v)) or '(empty)'
    return [f'{k}: {show(now.get(k, ""))} → {v or "(empty)"}' for k, v in d['set'].items()]


def _settings_save(d):
    settings.save(d['set'], [])
    return f"Saved: {', '.join(d['set'])}."


# ---------- look ----------

def look_file() -> Path:
    return paths.data_dir() / 'ui' / 'custom.css'


def tokens() -> list:
    """The --ink-* names the built app defines: the only things a look change can set."""
    found = set()
    for f in TOKENS.glob('*.css'):
        found.update(re.findall(r'(--ink-[a-z0-9-]+)\s*:', f.read_text(errors='replace')))
    return sorted(found)


def _look_values() -> dict:
    """What this chat has set before, kept inside its own part of custom.css."""
    try:
        m = re.search(re.escape(LOOK_START) + r'\n/\* (\{.*\}) \*/', look_file().read_text())
        return json.loads(m.group(1)) if m else {}
    except (OSError, ValueError):
        return {}


def _look_existing():
    return {'set': _look_values(), 'names': tokens()}


def _value_ok(v) -> bool:
    return (isinstance(v, str) and bool(VALUE.match(v)) and '/*' not in v and '*/' not in v and v.count('(') == v.count(')')
            and v.count('"') % 2 == 0 and v.count("'") % 2 == 0 and 'url' not in v.lower() and 'image' not in v.lower())


def _look_check(draft):
    d = _object(draft)
    if d.get('reset') is True:
        return [], {'reset': True}
    known, out, clean = set(tokens()), [], {}
    for theme in THEMES:
        values = d.get(theme)
        if values is None:
            continue
        if not isinstance(values, dict):
            out.append(f'{theme} must be {{"--ink-name": "value"}}')
            continue
        for name, value in values.items():
            if name not in known:
                out.append(f'{name} is not a style name of this app; list_existing gives the names')
            elif not _value_ok(value):
                out.append(f'{name}: give a plain CSS value (a color, size, font or number), not {value!r}')
        clean[theme] = values
    if not clean and not out:
        out.append('the draft is {"both"|"light"|"dark": {"--ink-name": "value"}}, or {"reset": true}')
    return out, clean


def _look_lines(d):
    if d.get('reset'):
        return ['Reset the look: delete your custom.css, so the app looks as it ships']
    words = {'both': 'light and dark', 'light': 'light theme', 'dark': 'dark theme'}
    return [f'{name}: {value} ({words[theme]})' for theme, values in d.items() for name, value in values.items()]


def _look_css(values: dict) -> str:
    def rules(selector, theme):
        body = ''.join(f' {k}: {v};' for k, v in values.get(theme, {}).items())
        return f'{selector} {{{body} }}\n' if body else ''
    # The built-in theme rules are more specific than :root, so "both" is repeated under each of them.
    out = rules(':root, :root[data-theme=light], :root[data-theme=dark]', 'both')
    out += f"@media (prefers-color-scheme: dark) {{ {rules(':root:not([data-theme=light])', 'both').strip()} }}\n" \
        if values.get('both') else ''
    for theme, other in (('light', 'dark'), ('dark', 'light')):
        if values.get(theme):
            out += rules(f':root[data-theme={theme}]', theme)
            out += f"@media (prefers-color-scheme: {theme}) {{ {rules(f':root:not([data-theme={other}])', theme).strip()} }}\n"
    return f'{LOOK_START}\n/* {json.dumps(values)} */\n{out}{LOOK_END}\n'


def _look_save(d):
    f = look_file()
    if d.get('reset'):
        f.unlink(missing_ok=True)
        return 'The look is reset. Reload the page to see it.'
    values = _look_values()
    for theme, new in d.items():
        for name, value in new.items():
            if theme == 'both':  # the newest choice wins over an older one for one theme
                values.get('light', {}).pop(name, None)
                values.get('dark', {}).pop(name, None)
            values.setdefault(theme, {})[name] = value
    old = f.read_text() if f.exists() else ''
    kept = re.sub(re.escape(LOOK_START) + r'.*?' + re.escape(LOOK_END) + r'\n?', '', old, flags=re.S).rstrip('\n')
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + '.tmp')
    tmp.write_text((kept + '\n\n' if kept else '') + _look_css(values))
    tmp.replace(f)
    return f'Saved the look: {f}. Reload the page to see it.'


# ---------- the implementation side: the engine's formats, so the engine checks and writes them ----------

def _engine_existing(what):
    def existing():
        return [{k: x.get(k) for k in ('name', 'source', 'description', 'title') if x.get(k)}
                for x in builds.library(os.getcwd(), 'here')[what]]
    return existing


def _engine_check(kind):
    def check(draft):
        got = builds.check(kind, _object(draft))
        return got['problems'], got['draft']
    return check


def _engine_lines(kind):
    return lambda draft: builds.check(kind, draft)['lines']


def _engine_save(kind):
    def save(draft):
        got = builds.save(kind, draft)
        use = {'implementation-routine': f"/foundry:run implement --routine {draft['name']} <what to implement>",
               'implementation-skill': 'an implementation routine that lists it', 'rules': f"/foundry:run implement --rules \"{got['path']}\""}[kind]
        return f"Saved {got['path']}. Use it with {use}."
    return save


DRAFT = 'The draft is {"name": "<file name without its ending>", "text": "<the whole file>"}. Never reuse a name. '
BUILD_ROUTINE_GUIDE = ('An implementation routine is a TOML file saying how an implementation of one sort of job runs. ' + DRAFT +
    'Keys: name (the same as the draft\'s), kind = "implementation", description, check = ["<command>"] (required: what proves '
    'the change works), skills = ["<implementation skill>"] (existing ones only), max_rounds (1 to 6), review_gate = '
    '"foundry <review routine>" for Foundry to review the change, inventory and review ("run" or "skip"), '
    'notes. Ask what the job is and which command checks it; do not guess the command.')
BUILD_SKILL_GUIDE = ('An implementation skill is a Markdown file of rules an implementation follows. ' + DRAFT +
    'Front matter between --- lines: name (the draft\'s), applies (one line), when (a list of path globs, or leave it '
    'out for always). Then "# <Title>" and at least one of "## Rules", "## Files", "## Inventory", "## Review". '
    'It has no "## Check": the check is the routine\'s.')
RULES_GUIDE = ('A rules file says what one job is, for /foundry:run implement --rules. ' + DRAFT +
    'Markdown: "# <Title>", "## Job" (what to do), "## Files" (required: the files or folders, one per line), '
    '"## Rules" (what must stay true), "## Review" (what the reviewer checks), "## Check" (required: commands, one per '
    'line). Ask for the job, the files and the check.')


# ---------- the registry ----------

NONE_YET = ' With no routines or skills installed yet, say they are installed from the Store page (Install review skills).'
SKILL_GUIDE = ('A review skill is one concern a reviewer investigates (security, bugs, ...). Ask what it should look for '
               'and what makes a finding Critical, Medium or Low. read_skill("bugs") once shows the shape (or any listed '
               'skill). The draft is one object: name (letters, digits, dashes), title, applies (one line: which changes '
               'it is for), summary (one or two sentences), investigate (concrete steps, a list of lines), levels '
               '{critical, medium, low}, not_a_finding (lines), example (level, title, file, start_line, end_line, '
               'blurb, optional fix, confidence). Never reuse a name.')
ROUTINE_GUIDE = ('A routine is a choice of installed review skills. Use pick_many to choose them. The draft: {name, '
                 'title, skills: "all" or [names], hunter: true when the hunter chooses among them per change and false '
                 'when all always run, min_level: low|medium|critical, notes (for the reviewers, may be empty)}. A '
                 'skill that doesn\'t exist yet is made first, as its own draft. Never reuse a name.' + NONE_YET)

KINDS = [
    {'id': 'skill', 'side': 'review', 'title': 'Review skill', 'writes': 'a new skill file in your skills folder',
     'starter': 'a new review skill', 'guide': SKILL_GUIDE, 'see': {'label': 'See Routines & Skills', 'hash': '#/reviews/routines'},
     'existing': _skill_existing, 'check': _skill_check, 'lines': _skill_lines, 'save': _skill_save},
    {'id': 'routine', 'side': 'review', 'title': 'Review routine', 'writes': 'a new routine file in your routines folder',
     'starter': 'a new routine', 'guide': ROUTINE_GUIDE, 'see': {'label': 'See Routines & Skills', 'hash': '#/reviews/routines'},
     'existing': _routine_existing, 'check': _routine_check, 'lines': _routine_lines, 'save': _routine_save},
    {'id': 'policy', 'side': 'review', 'title': 'Automation policy',
     'writes': 'a new automatic review policy, switched off and in draft mode', 'starter': 'an automation policy',
     'guide': _policy_guide, 'see': {'label': 'See Automation', 'hash': '#/reviews/automation'},
     'existing': _policy_existing, 'check': _policy_check, 'lines': _policy_lines, 'post': _policy_post},
    {'id': 'settings', 'side': 'app', 'title': 'Settings change', 'writes': 'your settings.toml', 'starter': 'a settings change',
     'guide': 'The draft: {"set": {"<setting>": "<value>"}}; list_existing gives each setting, its value and choices. '
              'Phone access and the daily limit of automatic reviews are changed only on the Settings page.',
     'see': {'label': 'See Settings', 'hash': '#/settings'},
     'existing': _settings_existing, 'check': _settings_check, 'lines': _settings_lines, 'save': _settings_save},
    {'id': 'look', 'side': 'app', 'title': 'Look of the app', 'writes': 'ui/custom.css in your data folder',
     'starter': 'a change to how the app looks',
     'guide': 'The look is changed by setting the app\'s --ink-* style names (list_existing gives them). The draft: '
              '{"both"|"light"|"dark": {"--ink-accent": "#1f6feb"}}, or {"reset": true} for the shipped look. A change '
              'styles can\'t make (a new page, a moved control) is a change to the plugin itself: say so, and stop.',
     'see': {'label': 'Reload to see it', 'reload': True},
     'existing': _look_existing, 'check': _look_check, 'lines': _look_lines, 'save': _look_save},
    {'id': 'implementation-routine', 'side': 'build', 'title': 'Implementation routine', 'writes': 'a new routine file in your implementation routines folder',
     'starter': 'a new implementation routine', 'guide': BUILD_ROUTINE_GUIDE,
     'see': {'label': 'See Routines & Rules', 'hash': '#/implement/routines'}, 'existing': _engine_existing('routines'),
     'check': _engine_check('implementation-routine'), 'lines': _engine_lines('implementation-routine'), 'save': _engine_save('implementation-routine')},
    {'id': 'implementation-skill', 'side': 'build', 'title': 'Implementation skill', 'writes': 'a new skill file in your implementation skills folder',
     'starter': 'a new implementation skill', 'guide': BUILD_SKILL_GUIDE,
     'see': {'label': 'See Routines & Rules', 'hash': '#/implement/routines'}, 'existing': _engine_existing('skills'),
     'check': _engine_check('implementation-skill'), 'lines': _engine_lines('implementation-skill'), 'save': _engine_save('implementation-skill')},
    {'id': 'rules', 'side': 'build', 'title': 'Rules file', 'writes': 'a new rules file in your rules folder', 'starter': 'a new rules file',
     'guide': RULES_GUIDE, 'see': {'label': 'See Routines & Rules', 'hash': '#/implement/routines'},
     'existing': _engine_existing('rules'), 'check': _engine_check('rules'), 'lines': _engine_lines('rules'),
     'save': _engine_save('rules')},
]


def listing() -> list:
    """What the page and the chat are told about each kind."""
    out = []
    for k in KINDS:
        guide = k.get('guide')
        out.append({'id': k['id'], 'side': k['side'], 'title': k['title'], 'writes': k['writes'], 'available': 'check' in k,
                    'note': k.get('note', ''), 'starter': k.get('starter', ''),
                    'guide': guide() if callable(guide) else guide or ''})
    return out


OLD_IDS = {'build-routine': 'implementation-routine', 'build-skill': 'implementation-skill'}  # still answered


def get(kind: str) -> dict:
    kind = OLD_IDS.get(kind, kind)
    for k in KINDS:
        if k['id'] == kind and 'check' in k:
            return k
    raise ValueError(f"nothing of kind {kind!r} can be made here; one of {', '.join(k['id'] for k in KINDS if 'check' in k)}")


def existing(kind: str):
    return get(kind)['existing']()


def check(kind: str, draft) -> dict:
    """{problems} or, when there are none, what the page shows: kind, the draft as it would be saved, its lines,
    where it shows afterwards, and post for a kind only the page saves."""
    k = get(kind)
    problems, clean = k['check'](draft)
    if problems:
        return {'problems': problems}
    out = {'problems': [], 'kind': kind, 'draft': clean, 'lines': k['lines'](clean), 'see': k['see']}
    if 'post' in k:
        out['post'] = k['post'](clean)
        out['text'] = f"Saved the policy \"{clean['name']}\", switched off. Switch it on under Automation."
    return out


def save(kind: str, draft) -> dict:
    k = get(kind)
    if 'save' not in k:
        raise ValueError(f"{k['title'].lower()}: only the app page saves this, when you press Save there")
    got = check(kind, draft)
    if got['problems']:
        raise ValueError('; '.join(got['problems']))
    return {'text': k['save'](got['draft'])}
