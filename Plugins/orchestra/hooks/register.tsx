// Orchestra's mod.
// - The status line: one word for the role running now (named in Orchestra's settings), or Skipped,
//   Disabled or Error. Watches Orchestra's agent calls as they start and end, and asks orchestra.py
//   for the rest every few seconds.
// - The app: on /orchestra:info open, /orchestra:create settings or a press of the Orchestra button above the
//   prompt it starts a small local web server (scripts/page_server.py) and opens its address in the desktop
//   app's browser pane itself, with no model call. Where there is no browser pane, the visible command
//   (/orchestra:info open --open <url>) opens it. Without the app, /orchestra:create settings shows the
//   settings as text.
// - Models: an agent of this repository's plugins starts on the approved model of its family, or the one its
//   call or a setting pins (`orchestra.py model-for`, src/models.ts).
// - The old command names (src/oldnames.ts, removed in 0.13.0): answered here for two releases.
// Every use of `$` stays in this file: the engine follows `$` only into functions declared here.
import type { EngineInterface, Register, Timer } from 'claude-code'

import { buttonRow } from '../vendor/ink-mod/buttonRow'
import { overWindow, windowChange } from '../src/compact'
import { notice, oldName, renamed, typedByPerson, typedLine, typedOld } from '../src/oldnames'
import type { OldName } from '../src/oldnames'
import { mobileLines, mobileStale } from '../src/mobile'
import type { MobileLine, MobileState } from '../src/mobile'
import { modelForArgs, namedModel, notSet, ranAsAsked, setsModel } from '../src/models'
import { BROWSER, answerText, tabFor } from '../src/pane'
import { SKIPPED_FOR, orchestraAgent, statusWord } from '../src/statusline'
import type { BarState } from '../src/statusline'
import { pick, probeKey, probeLine, probeToast, scrub, surfaceName } from '../src/probe'
import type { ProbeAsker } from '../src/probe'

// TEMPORARY (0.21.6): `false` removes every hook of the phone probe (the block marked PHONE PROBE below).
const PHONE_PROBE = true

const POLL_MS = 5000
const PYTHONS = ['python3', '/opt/homebrew/bin/python3', '/usr/local/bin/python3', '/usr/bin/python3']

let session: string | undefined
let since = 0
let bar: BarState | undefined
let failure: string | undefined
let running: string[] = []
let poll: Timer | undefined
let reading = false
let python: { path: string; root: string; env: Record<string, string> } | undefined
let cwd: string | undefined
/** The iPhone's band: open or not, what `orchestra.py mobile` last said, and when it was read (ms). */
let mobileOpen = false
let mobileState: MobileState | undefined
let mobileFailure: string | undefined
let mobileReadAt: number | undefined
let mobileReading = false
/** The settings page's server, while it runs. */
type PageServer = { base: string; url: string; home: string; fixed: boolean; pid: number | undefined; token: string; proc: AsyncGenerator<unknown, unknown> }
let settingsPage: PageServer | undefined
/** Whether "the auto-compact number is over the window" was said. */
let saidOverWindow = false

/**
 * Opens an address in the desktop app's browser pane with no model in the way: the pane's own tools, called
 * from here. A tab already on the app's origin is reused (`reload`: sent to the address; else only brought
 * forward, for an app that moves itself), and the pane is put on screen. False where there is no browser
 * pane to call (the terminal, a host without it): the caller then falls back on the visible command.
 */
async function openInPane($: EngineInterface, url: string, reload: boolean): Promise<boolean> {
  const call = (tool: string, input: Record<string, unknown>): Promise<unknown> =>
    ($.tool.call as unknown as (a: Record<string, unknown>) => Promise<unknown>)({ tool, ...input })
  const ok = (r: unknown): boolean =>
    r !== null && typeof r === 'object' && (r as { deny?: unknown }).deny === undefined && (r as { isError?: unknown }).isError !== true
  try {
    const tabs = await call(BROWSER.tabs, {})
    if (!ok(tabs)) return false
    const tab = tabFor(answerText(tabs), url)
    const opened = tab === undefined
      ? await call(BROWSER.start, { url })
      : reload ? await call(BROWSER.navigate, { url, tabId: tab }) : await call(BROWSER.select, { tabId: tab })
    if (!ok(opened)) return false
    if (tab !== undefined && reload) await call(BROWSER.select, { tabId: tab })
    await call(BROWSER.show, { pane: 'preview' }).catch(() => undefined)
    return true
  } catch {
    return false
  }
}

/** Opens the app at one of its views in the browser pane; undefined where there is none (the caller falls back). */
async function openApp($: EngineInterface, hash: string): Promise<{ text: string; isTextDisplayOnly: true } | undefined> {
  const p = await startSettingsPage($)
  if (!(await openInPane($, `${await freshLink($, p)}${hash}`, true))) return undefined
  const where = p.fixed ? '' : ' (at another port: its short address is in use)'
  return { text: `Orchestra: opened the app${where}`, isTextDisplayOnly: true }
}

/** A link that opens the page once, made for this open (a used one no longer works); the server's first link where
 *  it cannot make another. */
async function freshLink($: EngineInterface, p: PageServer): Promise<string> {
  try {
    const answer = await $.http.fetch(`${p.base}/api/link`, { headers: { 'X-Token': p.token }, timeoutMs: 5000 })
    if (answer.ok) {
      const url = (JSON.parse(answer.text) as { url?: unknown }).url
      if (typeof url === 'string') return url
    }
  } catch {
    // the first link is all there is
  }
  return p.url
}

async function locatePython($: EngineInterface): Promise<{ path: string; root: string; env: Record<string, string> }> {
  if (python !== undefined) return python
  const env = await $.process.hookEnv()
  const root = env['CLAUDE_PLUGIN_ROOT']
  if (root === undefined) throw new Error('CLAUDE_PLUGIN_ROOT is not set')
  for (const path of PYTHONS) {
    try {
      const ran = await $.process.run([path, '-c', 'import sys; print(sys.version_info >= (3, 11))'], { env, timeoutMs: 5000 })
      if (ran.exitCode === 0 && ran.stdout.trim() === 'True') {
        python = { path, root, env }
        return python
      }
    } catch {
      // not there: try the next one
    }
  }
  throw new Error('Orchestra needs Python 3.11 or later')
}

async function show($: EngineInterface): Promise<void> {
  const now = (await $.clock.now()) / 1000
  $.ui.status(statusWord(bar, failure, running, now))
}

/** Asks orchestra.py for the settings-side state: role names, off, broken, last skip. */
async function refresh($: EngineInterface): Promise<void> {
  if (reading || session === undefined) return
  reading = true
  try {
    const py = await locatePython($)
    const ran = await $.process.run(
      [py.path, `${py.root}/scripts/orchestra.py`, ...(cwd === undefined ? [] : ['--project', cwd]),
        'statusbar', '--session', session, '--since', String(since)],
      { env: py.env, timeoutMs: 15_000 },
    )
    bar = JSON.parse(ran.stdout) as BarState
    failure = ran.exitCode === 0 ? undefined : `orchestra.py statusbar exited ${ran.exitCode}`
  } catch (error) {
    failure = error instanceof Error ? error.message : String(error)
  } finally {
    reading = false
  }
  if (failure !== undefined) $.ui.log(`orchestra status line: ${failure}`, { to: 'debug' })
  else if (bar?.error) $.ui.log(`orchestra status line: ${bar.error}`, { to: 'debug' })
  await show($)
  try {
    await keepWindow($)
  } catch (error) {
    $.ui.log(failed('orchestra auto-compact', error), { to: 'debug' })
  }
  // The phone can only reach the app while its server runs: start it, once it is asked for.
  if (bar?.phone === true && settingsPage === undefined) {
    try {
      await startSettingsPage($)
    } catch (error) {
      $.ui.log(failed('orchestra phone access', error), { to: 'debug' })
    }
  }
}

/**
 * A Conductor, Lead or Drafter compacts at its role's number: put in this session's own environment, which
 * stands over every settings file, so none is written and two sessions never share one.
 */
async function keepWindow($: EngineInterface): Promise<void> {
  // a read that failed, or stopped before it could tell the role, changes nothing
  if (bar === undefined || failure !== undefined || (bar.compact === undefined && bar.error !== null)) return
  const found = bar.compact
  const change = windowChange(
    found?.tokens ?? 0,
    await $.env.get('CLAUDE_CODE_AUTO_COMPACT_WINDOW'),
    await $.env.get('ORCHESTRA_AUTO_COMPACT_SET'),
  )
  if (change === undefined) return
  await $.env.set('CLAUDE_CODE_AUTO_COMPACT_WINDOW', change.value)
  await $.env.set('ORCHESTRA_AUTO_COMPACT_SET', change.value)
  if (saidOverWindow || found === undefined || change.value === undefined) return
  const { window } = (await $.session.usage()).context
  if (found.tokens > window) {
    saidOverWindow = true
    $.ui.toast(overWindow(found.role, found.tokens, window))
  }
}

function failed(what: string, error: unknown): string {
  return `${what}: ${error instanceof Error ? error.message : String(error)}`
}

/** The model `orchestra.py model-for` names for an agent, or undefined when nothing is to be changed. */
async function modelFor($: EngineInterface, agent: string, model: string | undefined): Promise<string | undefined> {
  const py = await locatePython($)
  const ran = await $.process.run(
    [py.path, `${py.root}/scripts/orchestra.py`, ...(cwd === undefined ? [] : ['--project', cwd]), ...modelForArgs(agent, model)],
    { env: py.env, timeoutMs: 15_000 },
  )
  if (ran.exitCode !== 0) throw new Error(`orchestra.py model-for exited ${ran.exitCode}`)
  return namedModel(ran.stdout)
}

/** The settings page's server: the one already running, or a new one; resolves once it listens. */
async function startSettingsPage($: EngineInterface): Promise<PageServer> {
  const p = settingsPage
  if (p !== undefined) {
    try {
      const answer = await $.http.fetch(`${p.base}/api/ping`, { headers: { 'X-Token': p.token }, timeoutMs: 5000 })
      // a newer server at this address holds the same key: it shows its own session's project, so it is not ours
      if (answer.ok && (JSON.parse(answer.text) as { pid?: number }).pid === p.pid) return p
    } catch {
      // gone: start another
    }
    void p.proc.return(undefined)
    settingsPage = undefined
  }
  const py = await locatePython($)
  const project = cwd === undefined ? [] : ['--project', cwd]
  const owner = session === undefined || session === '' ? [] : ['--owner', session]
  const proc = $.process.spawn({ argv: [py.path, `${py.root}/scripts/page_server.py`, ...project, ...owner], env: py.env })
  let out = ''
  while (!out.includes('\n')) {
    const piece = await proc.next()
    if (piece.done === true) throw new Error("the settings page's server stopped before it started")
    if (piece.value.stream === 'stdout') out += piece.value.text
  }
  const info = JSON.parse(out.slice(0, out.indexOf('\n'))) as { port?: number; token?: string; url?: string; home?: string; fixed?: boolean; pid?: number; error?: string }
  if (info.error !== undefined || info.port === undefined || info.token === undefined || info.url === undefined) {
    void (proc as AsyncGenerator<unknown, unknown>).return(undefined)
    throw new Error(info.error ?? 'the settings page server printed no address')
  }
  const base = `http://127.0.0.1:${info.port}`
  const started: PageServer = { base, url: info.url, home: info.home ?? `${base}/orchestra`, fixed: info.fixed !== false, pid: info.pid, token: info.token, proc }
  settingsPage = started
  // The child lives as long as this loop: it ends when the server exits on its own (idle) or the module unloads.
  void (async () => {
    try {
      for await (const piece of proc) $.ui.log(`orchestra settings page: ${piece.text}`, { to: 'debug' })
    } catch {
      // ended
    }
    if (settingsPage === started) settingsPage = undefined
  })()
  return started
}

/** A servers list Orchestra wrote follows what is installed now. A project without one gets none. */
async function refreshServers($: EngineInterface): Promise<void> {
  try {
    if (cwd === undefined) return
    const py = await locatePython($)
    await $.process.run(
      [py.path, `${py.root}/scripts/orchestra.py`, '--project', cwd, 'servers', '--refresh'],
      { env: py.env, timeoutMs: 15_000 },
    )
  } catch (error) {
    $.ui.log(failed('orchestra servers list', error), { to: 'debug' })
  }
}

// ---- PHONE PROBE (temporary, 0.21.6): delete from here to END PHONE PROBE, `probePhone(on)` below, src/probe.ts,
// `orchestra.py probe`, tests/test_probe.py and tests/mod/probe.test.ts. It only observes: it never changes a draw.
/** What was recorded already in this module's life (asker, surface, roster), and the surfaces that have asked. */
const probeSeen = new Set<string>()
const probeAsked = new Set<string>()

/** Records one ask once: the debug log, `phone-probe.log` (through `orchestra.py probe`) and, for a new surface, a toast. */
async function probeObserve($: EngineInterface, asker: ProbeAsker, e: unknown): Promise<void> {
  try {
    const fields = (e ?? {}) as Record<string, unknown>
    const surface = surfaceName(fields['surface'])
    const raw = await ($.session as unknown as { surfaces: () => Promise<unknown> }).surfaces()
    const roster = (Array.isArray(raw) ? raw : []).map(item => (typeof item === 'string' ? item : JSON.stringify(item)))
    const key = probeKey(asker, surface, roster)
    if (probeSeen.has(key)) return
    probeSeen.add(key)
    const viewport = fields['viewport']
    const props = fields['props']
    const width = pick(viewport, 'width', 'number') ?? pick(viewport, 'columns', 'number')
    const line = probeLine({
      asker,
      surface,
      roster,
      width: typeof width === 'number' ? width : undefined,
      isFullscreen: pick(viewport, 'isFullscreen', 'boolean') as boolean | undefined,
      isCollapsed: asker === 'AbovePrompt' ? (pick(props, 'isCollapsed', 'boolean') as boolean | undefined) : undefined,
      hasSurvey: asker === 'AbovePrompt' ? (pick(props, 'hasSurvey', 'boolean') as boolean | undefined) : undefined,
    })
    const at = new Date(await $.clock.now()).toISOString()
    $.ui.log(`orchestra probe: ${at} ${line}`, { to: 'debug' })
    if (asker !== 'attach' && asker !== 'detach' && !probeAsked.has(surface)) {
      probeAsked.add(surface)
      $.ui.toast(probeToast([...probeAsked]))
    }
    const py = await locatePython($)
    await $.process.run(
      [py.path, `${py.root}/scripts/orchestra.py`, ...(cwd === undefined ? [] : ['--project', cwd]), 'probe', '--line', scrub(line)],
      { env: py.env, timeoutMs: 15_000 },
    )
  } catch {
    // a probe never complains
  }
}

/** Starts one observation without waiting for it; it never throws. */
function seen($: EngineInterface, asker: ProbeAsker, e: unknown): void {
  try {
    void probeObserve($, asker, e).catch(() => undefined)
  } catch {
    // never in the way
  }
}

/** The probe's hooks: each returns `next(e)` unchanged. */
function probePhone(on: Parameters<Register>[0]): void {
  if (!PHONE_PROBE) return
  on('ui.render', { component: 'AbovePrompt' }, ($, e, next) => {
    seen($, 'AbovePrompt', e)
    return next(e)
  })
  on('ui.render', { component: 'AbovePromptList' }, ($, e, next) => {
    seen($, 'AbovePromptList', e)
    return next(e)
  })
  // a plugin's own component name has no literal in the engine's types: a pattern that matches only it
  on('ui.render', { component: /^openButton$/ }, ($, e, next) => {
    seen($, 'openButton', e)
    return next(e)
  })
  on('session.attach', ($, e, next) => {
    seen($, 'attach', e)
    return next(e)
  })
  on('session.detach', ($, e, next) => {
    seen($, 'detach', e)
    return next(e)
  })
}
// ---- END PHONE PROBE

export const register: Register = on => {
  probePhone(on)
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    cwd = e.cwd
    try {
      const info = await $.session.info()
      session = (info.transcriptPath.split('/').pop() ?? '').replace(/\.jsonl$/, '')
      since = (await $.clock.now()) / 1000
    } catch (error) {
      failure = `no session transcript: ${error instanceof Error ? error.message : String(error)}`
    }
    running = []
    poll?.cancel()
    void refresh($)
    void refreshServers($)
    // Polls a little faster than Skipped lasts, so a skip is seen while it still shows.
    poll = $.clock.every(Math.min(POLL_MS, (SKIPPED_FOR * 1000) / 2), () => void refresh($))
    return started
  })

  // An Orchestra agent's role shows from the moment it starts until it returns.
  on('tool.call', { tool: 'Agent' }, async ($, e, next) => {
    const agent = orchestraAgent(e.subagent_type)
    if (agent === undefined) return next(e)
    running = [...running, agent]
    void show($)
    try {
      return await next(e)
    } finally {
      const at = running.indexOf(agent)
      if (at !== -1) running = [...running.slice(0, at), ...running.slice(at + 1)]
      void refresh($)
    }
  })

  // The agent's model is set as it starts. A spawn is never refused or failed: on a problem it goes on as it was.
  on('agent.spawn', async ($, e, next) => {
    if (!setsModel(e)) return next(e)
    let model: string | undefined
    try {
      model = await modelFor($, e.subagentType, e.model)
    } catch (error) {
      $.ui.log(failed('orchestra model', error), { to: 'debug' })
      $.ui.toast(notSet(e.subagentType))
      return next(e)
    }
    if (model === undefined) return next(e)
    const started = await next({ ...e, model })
    if (started.deny === undefined && !ranAsAsked(model, started.model)) $.ui.toast(notSet(e.subagentType, model, started.model))
    return started
  }).catch(($, e, next) => next(e))

  // `/orchestra:info open` and `/orchestra:create settings` (bare) open the app in the browser pane with no
  // model call. With `--open <url>` (the fallback below) or any other arguments, the skill takes them.
  on('command.run', { command: 'orchestra:create' }, async ($, e, next) => {
    if (e.args.trim() !== 'settings') return next(e)
    try {
      const shown = await openApp($, '#/settings')
      if (shown !== undefined) return shown
      const p = await startSettingsPage($)
      return next({ ...e, args: `settings --open ${await freshLink($, p)}#/settings` })
    } catch (error) {
      $.ui.log(failed('orchestra app', error), { to: 'debug' })
      return next(e)
    }
  })

  // /orchestra:info bare answers in the conversation, with no model call; `info open` opens the app. Without
  // this the skill still prints the same. With any other arguments the skill answers (`next`).
  on('command.run', { command: 'orchestra:info' }, async ($, e, next) => {
    const args = e.args.trim()
    if (args === 'open') {
      try {
        const shown = await openApp($, '')
        if (shown !== undefined) return shown
        const p = await startSettingsPage($)
        return next({ ...e, args: `open --open ${await freshLink($, p)}` })
      } catch (error) {
        $.ui.log(failed('orchestra app', error), { to: 'debug' })
        return next(e)
      }
    }
    if (args !== '') return next(e)
    try {
      const p = await startSettingsPage($)
      const py = await locatePython($)
      const ran = await $.process.run(
        [py.path, `${py.root}/scripts/orchestra.py`, 'info', '--desktop', p.home],
        { env: py.env, timeoutMs: 15_000 },
      )
      if (ran.exitCode !== 0) return next(e)
      return { text: ran.stdout.trim() }
    } catch (error) {
      $.ui.log(failed('orchestra info', error), { to: 'debug' })
      return next(e)
    }
  })

  // The old names (src/oldnames.ts; removed in 0.13.0). A name that is still a hidden skill is heard here, in
  // `command.run`, when a person types it (a plugin's own call, and the model's Skill tool, never come here).
  on('command.run', { command: 'orchestra:routines' }, async ($, e, next) =>
    typedByPerson(e.origin) ? answerHidden($, 'routines', e.args) : next(e))

  // A name that no longer exists is heard here, as the line typed: `/orchestra:<name> args`. The line is
  // dropped (the drop's words are what the person reads), and what it now is runs just after.
  on('prompt.submit', async ($, e, next) => {
    const typed = typedOld(typedLine(e) ?? '')
    if (typed === undefined) {
      // a role learned since the last read, or a changed number, holds from this turn
      await refresh($)
      return next(e)
    }
    const { old, args } = typed
    later($, () => runOld($, old, args))
    return { drop: notice(old) }
  })

  // The Orchestra button above the prompt: a press opens the app, with no model call. The row is the shared
  // one (Ink/mod/buttonRow.tsx): other plugins that use it add their buttons to the same row.
  // On the iPhone there is no browser pane: the press opens a short summary under the button instead.
  on('ui.render', { plugin: 'orchestra', component: 'openButton' }, ($, e) => {
    const key = `claude-dlc-button-hub-orchestra-${e.requestId}`
    if (e.surface === 'mobile') {
      const { Box, Text, Button, Link } = $.ui.resolve(e)
      // The lines nest one inside the next, so no list of children needs a key (a Text takes none).
      const draw = (lines: MobileLine[]): ReturnType<typeof Box> | null => {
        const [line, ...rest] = lines
        if (line === undefined) return null
        return (
          <Box flexDirection="column">
            {line.kind === 'link' ? <Link href={line.url}>{line.text}</Link> : <Text>{line.text}</Text>}
            {draw(rest)}
          </Box>
        )
      }
      return (
        <Box flexDirection="column">
          <Button key={key} label="◆ Orchestra" onPress={() => void pressedMobile($)} />
          {mobileOpen ? draw(mobileLines(mobileState, mobileFailure)) : null}
        </Box>
      )
    }
    const { Button } = $.ui.resolve(e)
    return <Button key={key} label="◆ Orchestra" onPress={() => void pressed($)} />
  })
  buttonRow(on)
}

/**
 * Runs `work` just after the hook that asked has returned. A hook holds the turn, so the engine refuses
 * `$.command.run` from inside one (and `$.prompt.submit` never runs a slash command).
 */
function later($: EngineInterface, work: () => Promise<unknown>): void {
  $.clock.after(50, () => {
    work().catch(error => {
      $.ui.toast(failed('Could not run the new command', error))
    })
  })
}

/** What an old name now does: the app or the settings page itself where the mod can, else the new command. */
async function runOld($: EngineInterface, old: OldName, args: string): Promise<void> {
  let line = args
  if (old.own !== undefined && args.trim() === '') {
    if ((await openApp($, old.own.hash)) !== undefined) return
    const p = await startSettingsPage($)
    line = `--open ${await freshLink($, p)}${old.own.hash}`
  }
  const now = renamed(old, line)
  await $.command.run({ command: now.command, args: now.args })
}

/** A press of the Orchestra button: the app in the browser pane, else the page in the person's browser. */
async function pressed($: EngineInterface): Promise<void> {
  try {
    if ((await openApp($, '')) !== undefined) return
    const p = await startSettingsPage($)
    void $.command
      .run({ command: 'orchestra:info', args: `open --open ${await freshLink($, p)}` })
      .catch(error => $.ui.toast(failed('Could not open Orchestra', error)))
  } catch (error) {
    $.ui.toast(failed('Could not open Orchestra', error))
  }
}

/** A press of the button on the iPhone: opens or closes the summary (never the browser pane). */
async function pressedMobile($: EngineInterface): Promise<void> {
  mobileOpen = !mobileOpen
  if (!mobileOpen) {
    $.ui.invalidate('ui.render')
    return
  }
  await readMobile($)
}

/** Reads `orchestra.py mobile`, at most once every 20 seconds, and draws the band again. */
async function readMobile($: EngineInterface): Promise<void> {
  const now = await $.clock.now()
  if (mobileReading || !mobileStale(mobileReadAt, now)) {
    $.ui.invalidate('ui.render')
    return
  }
  mobileReading = true
  try {
    const py = await locatePython($)
    const ran = await $.process.run(
      [py.path, `${py.root}/scripts/orchestra.py`, ...(cwd === undefined ? [] : ['--project', cwd]), 'mobile'],
      { env: py.env, timeoutMs: 15_000 },
    )
    mobileState = JSON.parse(ran.stdout) as MobileState
    mobileFailure = ran.exitCode === 0 ? undefined : `orchestra.py mobile exited ${ran.exitCode}`
    // Only a read that worked holds the next one off for 20 seconds; a failed read may be tried again at once.
    if (mobileFailure === undefined) mobileReadAt = now
  } catch (error) {
    mobileFailure = error instanceof Error ? error.message : String(error)
  } finally {
    mobileReading = false
  }
  $.ui.invalidate('ui.render')
}

/** A typed hidden old name: says the new one in one line, and runs it just after. */
function answerHidden($: EngineInterface, name: string, args: string): { text: string; isTextDisplayOnly: true } {
  const old = oldName(name, 'command.run')
  if (old === undefined) throw new Error(`${name} is not in the table of old names`)
  later($, () => runOld($, old, args))
  return { text: notice(old), isTextDisplayOnly: true }
}

