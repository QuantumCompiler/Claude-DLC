"""A mockup's HTML, made safe to put in an `iframe` with `srcdoc` and `sandbox=""` (standard library only).

A mockup is a project's own file. It is not filtered in place: it is read, and a new document is written from what was
read, so only what is written here can be in it. A content policy that loads nothing comes first, before anything of
the file. Elements not listed are left out; comments and declarations are left out; text and attribute values are
escaped. The only link kept is one to a part of the same document.
"""
import html, re
from html.parser import HTMLParser

POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"
HEAD = f'<!doctype html><meta http-equiv="Content-Security-Policy" content="{POLICY}">'

# `form` is written as `div`. `meta` is kept for the viewport only.
ELEMENTS = frozenset((
    'html head body title style meta header footer nav main section article aside div span p h1 h2 h3 h4 h5 h6 ul ol '
    'li dl dt dd table thead tbody tfoot tr th td caption colgroup col a button input label select option optgroup '
    'textarea fieldset legend details summary dialog figure figcaption img br hr wbr strong em b i u s small code pre '
    'kbd samp mark abbr time sup sub blockquote q cite dfn var progress meter output address '
    'svg g path circle ellipse rect line polyline polygon text tspan defs use symbol desc lineargradient '
    'radialgradient stop clippath mask pattern marker').split())
# left out with everything inside them
DROPPED = frozenset(('script', 'iframe', 'object', 'applet', 'noscript', 'noembed', 'noframes', 'xmp', 'template',
                     'math', 'foreignobject', 'frameset'))
VOID = frozenset('area base br col embed frame hr img input link meta source track wbr param'.split())
# attributes that load, send or navigate; `href` and `src` are decided on their own
NOT_KEPT = frozenset(('xlink:href', 'srcset', 'action', 'formaction', 'poster', 'data', 'background', 'ping', 'srcdoc',
                      'http-equiv', 'target', 'download', 'form', 'autofocus', 'is', 'nonce', 'manifest', 'codebase'))
ATTRIBUTE = re.compile(r'[a-z_][a-z0-9_.:-]*')
# a `<` that could open or close a tag, in any way of reading a <style>, written as a CSS escape
TAG_OPEN = re.compile(r'<(?=[A-Za-z!/?])')


class _Writer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.css = None      # the text of the <style> being read
        self.left_out = []   # the open elements of DROPPED

    def _attributes(self, tag, attrs):
        first = {}
        for name, value in attrs:
            first.setdefault(name, value)   # a browser keeps the first of a repeated attribute
        if tag == 'meta':
            if (first.get('name') or '').lower() != 'viewport': return None
            return [('name', 'viewport'), ('content', first.get('content') or '')]
        kept = []
        for name, value in first.items():
            if not ATTRIBUTE.fullmatch(name) or name.startswith('on') or name in NOT_KEPT: continue
            if name == 'href':
                kept += self._link(tag, value or first.get('xlink:href') or '')
                continue
            if name == 'src' and not (tag == 'img' and (value or '').startswith('data:image/')): continue
            kept.append((name, value))
        if 'href' not in first and first.get('xlink:href'):
            kept += self._link(tag, first['xlink:href'])
        return kept

    def _link(self, tag, value):
        """A link to a part of this document. In a srcdoc frame a bare `#x` would load the page around the frame."""
        if not value.startswith('#'): return []
        if tag == 'a': return [('href', f'about:srcdoc{value}')]
        return [('href', value)] if tag == 'use' else []

    def _open(self, tag, attrs, end):
        if self.left_out or tag not in ELEMENTS: return False
        kept = self._attributes(tag, attrs)
        if kept is None: return False
        name = 'div' if tag == 'form' else tag
        written = ''.join(f' {k}' if v is None else f' {k}="{html.escape(v)}"' for k, v in kept)
        self.out.append(f'<{name}{written}{end}>')
        return True

    def handle_starttag(self, tag, attrs):
        if tag in DROPPED:
            self.left_out.append(tag)
            return
        if tag == 'form':
            if not self.left_out: self._as_div(attrs, '')
            return
        if self._open(tag, attrs, '') and tag == 'style':
            self.css = []

    def handle_startendtag(self, tag, attrs):
        if tag in DROPPED or tag == 'style': return
        if tag == 'form':
            if not self.left_out: self._as_div(attrs, ' /')
            return
        self._open(tag, attrs, ' /')

    def _as_div(self, attrs, end):
        written = ''.join(f' {k}="{html.escape(v or "")}"' for k, v in self._attributes('div', attrs))
        self.out.append(f'<div{written}{end}>')

    def handle_endtag(self, tag):
        if self.left_out:
            if tag == self.left_out[-1]: self.left_out.pop()
            return
        if tag == 'style':
            self.flush()
            return
        if tag == 'form':
            self.out.append('</div>')
        elif tag in ELEMENTS and tag not in VOID:
            self.out.append(f'</{tag}>')

    def handle_data(self, data):
        if self.left_out: return
        if self.css is not None:
            self.css.append(data)
        else:
            self.out.append(html.escape(data, quote=False))

    def flush(self):
        """Writes the open <style>, if there is one."""
        if self.css is None: return
        text = TAG_OPEN.sub(r'\\3C ', ''.join(self.css))
        self.out.append(f'{text}</style>')
        self.css = None


def safe(source):
    """The document to show for `source`; raises ValueError when it cannot be read as HTML."""
    writer = _Writer()
    try:
        writer.feed(source.replace('\0', '').lstrip('\ufeff'))
        writer.close()
        writer.flush()
    except Exception as e:   # the parser fails in several ways on broken markup; none of them shows the file
        raise ValueError(f'cannot be read as HTML: {type(e).__name__}') from e
    return HEAD + ''.join(writer.out)
