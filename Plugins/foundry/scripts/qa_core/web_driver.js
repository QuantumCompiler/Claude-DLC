// Drives Playwright for web QA, one JSON request a line on stdin and one answer a line on stdout.
// Everything run in a page is a fixed function of this file; what comes from a plan or a model is only ever data.
'use strict';

const readline = require('readline');

const SIZE = { width: 390, height: 844 };

// Only the throwaway server's own origin is ever reached.
function allowed(url, origin) {
  try {
    return new URL(url).origin === origin;
  } catch (e) {
    return false;
  }
}

// Runs in the page. The elements in the form AXe gives them; with `point`, the listed element that is on top there.
function scan(point) {
  const SKIP = ['SCRIPT', 'STYLE', 'TEMPLATE', 'NOSCRIPT', 'HEAD', 'META', 'LINK', 'TITLE', 'BR', 'OPTION'];
  const UNREAD = ['CANVAS', 'VIDEO', 'IFRAME', 'OBJECT', 'EMBED'];
  const clean = (text) => String(text || '').replace(/\s+/g, ' ').trim();
  const found = [];
  let opaque = false;

  function kind(e) {
    const tag = e.tagName;
    const role = e.getAttribute('role');
    if (role === 'switch') return 'Switch';
    if (tag === 'INPUT') {
      if (e.type === 'hidden') return 'none';
      if (e.type === 'password') return 'SecureTextField';
      if (['button', 'submit', 'reset', 'image', 'file'].includes(e.type)) return 'Button';
      if (e.type === 'checkbox' || e.type === 'radio') return 'Switch';
      if (e.type === 'range') return 'Slider';
      return 'TextField';
    }
    if (tag === 'TEXTAREA') return 'TextField';
    if (tag === 'SELECT') return 'PopUpButton';
    if (tag === 'BUTTON' || tag === 'SUMMARY' || role === 'button') return 'Button';
    if ((tag === 'A' && e.hasAttribute('href')) || role === 'link') return 'Link';
    if (/^H[1-6]$/.test(tag) || role === 'heading') return 'Heading';
    if (tag === 'IMG' || role === 'img') return 'Image';
    return null;
  }

  function name(e, type) {
    const by = e.getAttribute('aria-labelledby');
    if (by) {
      const text = clean(by.split(/\s+/).map((i) => (document.getElementById(i) || {}).textContent || '').join(' '));
      if (text) return text;
    }
    const aria = clean(e.getAttribute('aria-label'));
    if (aria) return aria;
    if (type !== 'Button' && e.labels && e.labels.length) return clean([...e.labels].map((l) => l.innerText).join(' '));
    if (type === 'Image') return clean(e.getAttribute('alt') || e.getAttribute('title'));
    if (e.tagName === 'INPUT' && type === 'Button') return clean(e.value || e.alt);
    if (['TextField', 'SecureTextField', 'PopUpButton', 'Switch', 'Slider'].includes(type)) {
      return clean(e.getAttribute('placeholder') || e.getAttribute('title'));
    }
    return clean(e.innerText) || clean(e.getAttribute('title'));
  }

  function value(e, type) {
    if (type === 'Switch') {
      return (e.checked === undefined ? e.getAttribute('aria-checked') === 'true' : e.checked) ? '1' : '0';
    }
    if (type === 'PopUpButton') return clean([...e.selectedOptions].map((o) => o.text).join(' '));
    if (type === 'TextField' || type === 'Slider') return String(e.value);
    return null;
  }

  function add(el, type, label, rect, own, shown) {
    found.push({
      el, own, rect,
      node: {
        type, AXLabel: label, AXValue: shown, AXUniqueId: el.getAttribute('data-testid') || el.id || null,
        enabled: !el.disabled,
        frame: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
      },
    });
  }

  // one piece of text: every element inside is inline, plainly shown and no control
  function plain(e) {
    return [...e.querySelectorAll('*')].every((c) => {
      if (c.tagName === 'BR') return true;
      if (kind(c) !== null) return false;
      const s = getComputedStyle(c);
      return s.display === 'inline' && s.visibility === 'visible' && s.opacity === '1' && s.position === 'static'
        && s.clipPath === 'none' && parseFloat(s.fontSize) >= 8 && s.color !== 'rgba(0, 0, 0, 0)';
    });
  }

  function walk(e) {
    if (SKIP.includes(e.tagName)) return;
    const s = getComputedStyle(e);
    if (s.display === 'none') return;
    const type = kind(e);
    if (e.shadowRoot || UNREAD.includes(e.tagName) || s.backgroundImage.includes('url(')) opaque = true;
    for (const part of ['::before', '::after']) {
      const content = getComputedStyle(e, part).content;
      if (content && !['none', 'normal', '""'].includes(content)) opaque = true;
    }
    if (e.tagName === 'svg' && type === null) {
      opaque = true;
      return;
    }
    if (type === 'none') return;
    const visible = s.visibility === 'visible';
    if (type && visible) {
      const label = name(e, type);
      if (type === 'Image' && !label) opaque = true; // what it shows is not known
      add(e, type, label, e.getBoundingClientRect(), false, value(e, type));
      return;
    }
    if (visible && e !== document.body && clean(e.innerText) && plain(e)) {
      add(e, 'StaticText', clean(e.innerText), e.getBoundingClientRect(), false, null);
      return;
    }
    for (const child of e.childNodes) {
      if (child.nodeType === 1) {
        walk(child);
      } else if (child.nodeType === 3 && visible && clean(child.textContent)) {
        const range = document.createRange();
        range.selectNodeContents(child);
        add(e, 'StaticText', clean(child.textContent), range.getBoundingClientRect(), true, null);
      }
    }
  }

  if (document.body) walk(document.body);
  if (!point) {
    const pictured = !!document.querySelector('canvas,img,svg,video,iframe');
    return { nodes: found.map((f) => f.node), opaque, blank: !found.length && !pictured };
  }
  // an overlay that lets clicks through still covers: it must answer the hit test
  const sheet = new CSSStyleSheet();
  sheet.replaceSync('*{pointer-events:auto !important}');
  const before = document.adoptedStyleSheets;
  document.adoptedStyleSheets = [...before, sheet];
  const top = document.elementFromPoint(point.x, point.y);
  document.adoptedStyleSheets = before;
  const inside = (r) => point.x >= r.x && point.x <= r.x + r.width && point.y >= r.y && point.y <= r.y + r.height;
  // loose text of a container answers only for the container itself, never for something lying in it
  let hit = found.find((f) => f.own && f.el === top && inside(f.rect));
  for (let at = top; !hit && at; at = at.parentElement) hit = found.find((f) => !f.own && f.el === at);
  return { nodes: hit ? [hit.node] : [] };
}

function main(modulePath) {
  const { chromium } = require(modulePath);
  let browser = null;
  let page = null;
  let state = null;

  async function close() {
    const old = browser;
    browser = null;
    page = null;
    if (old) await old.close();
  }

  async function open({ url }) {
    await close();
    const origin = new URL(url).origin;
    state = { errors: [], crashed: false, odd: false };
    browser = await chromium.launch({
      headless: true,
      args: ['--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1',
        '--force-webrtc-ip-handling-policy=disable_non_proxied_udp'],
    });
    const context = await browser.newContext({
      viewport: SIZE, deviceScaleFactor: 1, serviceWorkers: 'block', acceptDownloads: false,
    });
    await context.route('**/*', (route) => (allowed(route.request().url(), origin) ? route.continue() : route.abort()));
    await context.routeWebSocket(/[\s\S]*/, (socket) => socket.close());
    page = await context.newPage();
    const main = page;
    context.on('page', (other) => {
      if (other !== main) {
        state.odd = true;
        other.close().catch(() => {});
      }
    });
    page.on('pageerror', (error) => state.errors.push(String(error.message).slice(0, 200)));
    page.on('crash', () => { state.crashed = true; });
    page.on('dialog', (dialog) => {
      state.odd = true;
      dialog.dismiss().catch(() => {});
    });
    await page.goto(url, { waitUntil: 'load', timeout: 20000 });
    await page.waitForLoadState('networkidle', { timeout: 5000 }).catch(() => {});
  }

  const need = () => {
    if (!page) throw new Error('no page is open');
    return page;
  };

  const commands = {
    open,
    close,
    async alive() {
      if (!page || state.crashed) return false;
      return !(state.errors.length && (await page.evaluate(scan, null)).blank);
    },
    async describe({ point }) {
      const root = { type: 'Application', AXLabel: 'Page', frame: { x: 0, y: 0, ...SIZE }, children: [] };
      if (state && state.crashed) return { tree: point ? [] : root, notes: [] };
      const seen = await need().evaluate(scan, point ? { x: Number(point[0]), y: Number(point[1]) } : null);
      if (point) return { tree: seen.nodes, notes: [] };
      root.children = seen.nodes;
      const notes = [];
      if (seen.opaque) notes.push('the page draws content that the element list does not have');
      if (state.odd) notes.push('the page opened a dialog or another window');
      return { tree: root, notes, errors: state.errors.slice(0, 5) };
    },
    async tap({ x, y }) {
      await need().mouse.click(Number(x), Number(y));
    },
    async type({ text }) {
      const secret = await need().evaluate(() => !!document.activeElement && document.activeElement.type === 'password');
      if (secret) throw new Error('QA does not type into a password field');
      await page.keyboard.type(String(text));
    },
    async swipe({ x1, y1, x2, y2 }) {
      await need().mouse.move(Number(x1), Number(y1));
      await page.mouse.wheel(x1 - x2, y1 - y2);
    },
    async screenshot({ path }) {
      await need().screenshot({ path: String(path), scale: 'css' });
    },
  };

  let queue = Promise.resolve();
  const lines = readline.createInterface({ input: process.stdin });
  lines.on('line', (line) => {
    queue = queue.then(async () => {
      let id = null;
      try {
        const request = JSON.parse(line);
        id = request.id;
        if (!Object.prototype.hasOwnProperty.call(commands, request.cmd)) throw new Error('unknown command');
        const result = await commands[request.cmd](request);
        process.stdout.write(`${JSON.stringify({ id, ok: true, result: result === undefined ? null : result })}\n`);
      } catch (e) {
        process.stdout.write(`${JSON.stringify({ id, ok: false, error: String(e && e.message).slice(0, 500) })}\n`);
      }
    });
  });
  lines.on('close', () => {
    queue.then(close).catch(() => {}).then(() => process.exit(0));
  });
}

module.exports = { allowed };
if (require.main === module) main(process.argv[2]);
