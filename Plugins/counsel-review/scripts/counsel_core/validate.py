"""File-level checks for review skills and routines, shared by /counsel-review:create, the routine loader,
the store's install step and the store's CI. Each returns a list of problems in words a person can act on;
[] means the file is fine."""
import json
import re
import tomllib

from . import LEVELS

NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9-]{0,47}$')


def clash(name: str, names) -> str | None:
    """The name already in `names` that is `name` up to capitals (UI-Checks and ui-checks would be the same
    file on macOS and Windows), or None."""
    low = name.lower()
    return next((n for n in names if n.lower() == low), None)
SEMVER = re.compile(r'^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$')
SKILL_MAX = 32 * 1024
ROUTINE_MAX = 32 * 1024
SECTIONS = ('Investigate', 'Levels', 'Not a finding', 'Example')
LEVEL_WORDS = ('Critical', 'Medium', 'Low')


def _section(text: str, title: str) -> str | None:
    """The body of a `## title` section, up to the next `## `; None when there is none."""
    m = re.search(rf'^## {re.escape(title)}[ \t]*\n(.*?)(?=^## |\Z)', text, re.M | re.S)
    return m.group(1) if m else None


def skill_file(text: str) -> list:
    """A review skill file: frontmatter with a name and a one-line `applies`, an `#` title, and the
    Investigate, Levels (Critical, Medium, Low), Not a finding and Example sections, the example a JSON
    finding with level, title and blurb. At most 32 KB."""
    from .catalog import frontmatter
    out = []
    if len(text.encode('utf-8')) > SKILL_MAX:
        out.append(f'the file is over {SKILL_MAX // 1024} KB; a review skill should be a page or two')
    meta = frontmatter(text)
    if not meta:
        return out + ['the file must start with frontmatter between --- lines (name, applies)']
    name = meta.get('name', '')
    if not name:
        out.append('the frontmatter has no name')
    elif not NAME.match(name):
        out.append(f'name {name!r}: a name is letters, digits and dashes, starting with a letter or digit, such as api-contracts')
    if not meta.get('applies'):
        out.append('the frontmatter has no applies line: one line saying which changes the skill is for')
    body = text.split('\n---', 2)[-1] if text.startswith('---') else text
    if not re.search(r'^# \S', body, re.M):
        out.append('the skill has no title: a line starting with "# "')
    for s in SECTIONS:
        if _section(body, s) is None:
            out.append(f'the "## {s}" section is missing')
    levels = _section(body, 'Levels')
    if levels is not None:
        missing = [w for w in LEVEL_WORDS if f'**{w}**' not in levels]
        if missing:
            out.append(f"the Levels section must say what makes a finding {', '.join(missing)} (as **{missing[0]}**)")
    ex = _section(body, 'Example')
    if ex is not None:
        m = re.search(r'```json\n(.*?)\n```', ex, re.S)
        if not m:
            out.append('the Example section needs one finding in a ```json block')
        else:
            try:
                finding = json.loads(m.group(1))
            except ValueError as e:
                out.append(f'the example is not valid JSON: {e}')
            else:
                if not (isinstance(finding, dict) and finding.get('level') in LEVELS
                        and isinstance(finding.get('title'), str) and finding['title'].strip()
                        and isinstance(finding.get('blurb'), str) and finding['blurb'].strip()):
                    out.append('the example needs a finding with level (critical, medium or low), title and blurb')
    return out


def routine_raw(raw: dict) -> list:
    """The checks routines.parse has always made, over a parsed routine."""
    skills = raw.get('skills', 'all')
    min_level = raw.get('min-level', raw.get('min_level', 'low'))
    out = []
    if skills != 'all' and not (isinstance(skills, list) and all(isinstance(s, str) for s in skills)):
        out.append('skills must be "all" or a list of skill names')
    if min_level not in LEVELS:
        out.append(f"min-level must be one of {', '.join(LEVELS)}")
    if not isinstance(raw.get('hunter', True), bool):
        out.append('hunter must be true or false')
    att = raw.get('attach', [])
    if not (isinstance(att, list) and all(isinstance(p, str) and p.startswith(('/', '~/')) for p in att)):
        out.append('attach must be a list of full paths, like ["/Users/me/specs/api.md"]')
    elif len(att) > 20:
        out.append('attach can hold at most 20 folders and files')
    return out


def routine_file(text: str) -> list:
    """A routine file: valid TOML, with what routine_raw checks. At most 32 KB."""
    if len(text.encode('utf-8')) > ROUTINE_MAX:
        return [f'the file is over {ROUTINE_MAX // 1024} KB']
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        return [f'not valid TOML: {e}']
    return routine_raw(raw)


def store_meta(meta: dict) -> list:
    """The keys a store item adds: a semver `version`, an `author`, and the oldest plugin (`min-plugin`)."""
    out = []
    for k in ('version', 'min-plugin'):
        v = meta.get(k)
        if not v:
            out.append(f'{k} is missing (like 1.0.0)')
        elif not (isinstance(v, str) and SEMVER.match(v)):
            out.append(f'{k} {v!r} must be a version like 1.0.0')
    a = meta.get('author')
    if not (isinstance(a, str) and a.strip()):
        out.append('author is missing: who wrote it, such as your GitHub handle')
    return out


def semver(v: str) -> tuple:
    """A version as a comparable tuple; (0, 0, 0) for anything that isn't one."""
    m = SEMVER.match(v or '')
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)
