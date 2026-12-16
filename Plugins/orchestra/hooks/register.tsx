// Orchestra's mod.
// - The status line: one word for the role running now (named in Orchestra's settings), or Skipped,
//   Disabled or Error. Watches Orchestra's agent calls as they start and end, and asks orchestra.py
//   for the rest every few seconds.
// - The app: on /orchestra:open, /orchestra:settings or a press of the Orchestra button above the prompt it
//   starts a small local web server (scripts/page_server.py) and opens its address in the desktop app's
//   browser pane itself, with no model call. Where there is no browser pane, the plugin's skill opens it.
//   Without the app, /orchestra:settings shows the settings as text.
// Every use of `$` stays in this file: the engine follows `$` only into functions declared here.
import type { EngineInterface, Register, Timer } from 'claude-code'

import { BROWSER, answerText, tabFor } from '../src/pane'
import { SKIPPED_FOR, orchestraAgent, statusWord } from '../src/statusline'
import type { BarState } from '../src/statusline'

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
/** The settings page's server, while it runs. */
type PageServer = { base: string; url: string; token: string; proc: AsyncGenerator<unknown, unknown> }
let settingsPage: PageServer | undefined

/**
 * Opens an address in the desktop app's browser pane with no model in the way: the pane's own tools, called
 * from here. A tab already on the app's origin is reused (`reload`: sent to the address; else only brought
 * forward, for an app that moves itself), and the pane is put on screen. False where there is no browser
 * pane to call (the terminal, a host without it): the caller then falls back on the plugin's skill.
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

/** Opens the app at one of its views: in the browser pane, or through the skill where there is none. */
async function openApp($: EngineInterface, hash: string): Promise<{ text: string; isTextDisplayOnly: true } | undefined> {
  const p = await startSettingsPage($)
  if (await openInPane($, `${p.url}${hash}`, true)) return { text: 'Orchestra: opened the app', isTextDisplayOnly: true }
  return undefined
}

async function locatePython($: EngineInterface): Promise<{ path: string; root: string; env: Record<string, string> }> {
  if (python !== undefined) return python
  const env = await $.process.hookEnv()
  const root = env['CLAUDE_PLUGIN_ROOT']
  if (root === undefined) throw new Error('CLAUDE_PLUGIN_ROOT is not set')
  for (const path of PYTHONS) {
    try {
      const ran = await $.process.run([path, '-c', 'import sys; print(sys.version_info >= (3, 10))'], { env, timeoutMs: 5000 })
      if (ran.exitCode === 0 && ran.stdout.trim() === 'True') {
        python = { path, root, env }
        return python
      }
    } catch {
      // not there: try the next one
    }
  }
  throw new Error('Orchestra needs Python 3.10 or later')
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
  // The phone can only reach the app while its server runs: start it, once it is asked for.
  if (bar?.phone === true && settingsPage === undefined) {
    try {
      await startSettingsPage($)
    } catch (error) {
      $.ui.log(failed('orchestra phone access', error), { to: 'debug' })
    }
  }
}

function failed(what: string, error: unknown): string {
  return `${what}: ${error instanceof Error ? error.message : String(error)}`
}

/** The settings page's server: the one already running, or a new one; resolves once it listens. */
async function startSettingsPage($: EngineInterface): Promise<PageServer> {
  const p = settingsPage
  if (p !== undefined) {
    try {
      if ((await $.http.fetch(`${p.base}/api/ping`, { headers: { 'X-Token': p.token }, timeoutMs: 5000 })).ok) return p
    } catch {
      // gone: start another
    }
    void p.proc.return(undefined)
    settingsPage = undefined
  }
  const py = await locatePython($)
  const project = cwd === undefined ? [] : ['--project', cwd]
  const proc = $.process.spawn({ argv: [py.path, `${py.root}/scripts/page_server.py`, ...project], env: py.env })
  let out = ''
  while (!out.includes('\n')) {
    const piece = await proc.next()
    if (piece.done === true) throw new Error("the settings page's server stopped before it started")
    if (piece.value.stream === 'stdout') out += piece.value.text
  }
  const info = JSON.parse(out.slice(0, out.indexOf('\n'))) as { port?: number; token?: string; url?: string; error?: string }
  if (info.error !== undefined || info.port === undefined || info.token === undefined || info.url === undefined) {
    void (proc as AsyncGenerator<unknown, unknown>).return(undefined)
    throw new Error(info.error ?? 'the settings page server printed no address')
  }
  const started: PageServer = { base: `http://127.0.0.1:${info.port}`, url: info.url, token: info.token, proc }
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

export const register: Register = on => {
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

  // /orchestra:open and /orchestra:settings are the plugin's skills. Here the app's server starts, and the
  // skill runs only to open its address in the browser pane (`--open <url>`).
  on('command.run', { command: 'orchestra:open' }, async ($, e, next) => {
    if (e.args.startsWith('--open ')) return next(e)
    try {
      const shown = await openApp($, '')
      if (shown !== undefined) return shown
      const p = await startSettingsPage($)
      return next({ ...e, args: `--open ${p.url}` })
    } catch (error) {
      $.ui.log(failed('orchestra app', error), { to: 'debug' })
      return next(e)
    }
  })

  on('command.run', { command: 'orchestra:settings' }, async ($, e, next) => {
    if (e.args.startsWith('--open ')) return next(e)
    try {
      const shown = await openApp($, '#/settings')
      if (shown !== undefined) return shown
      const p = await startSettingsPage($)
      return next({ ...e, args: `--open ${p.url}#/settings` })
    } catch (error) {
      $.ui.log(failed('orchestra app', error), { to: 'debug' })
      return next(e)
    }
  })

  // /orchestra:info answers in the conversation, with no model call. Without this the skill still prints
  // the phone's address.
  on('command.run', { command: 'orchestra:info' }, async ($, e, next) => {
    try {
      const p = await startSettingsPage($)
      const py = await locatePython($)
      const ran = await $.process.run(
        [py.path, `${py.root}/scripts/orchestra.py`, 'info', '--desktop', p.url],
        { env: py.env, timeoutMs: 15_000 },
      )
      if (ran.exitCode !== 0) return next(e)
      return { text: ran.stdout.trim() }
    } catch (error) {
      $.ui.log(failed('orchestra info', error), { to: 'debug' })
      return next(e)
    }
  })

  // The Orchestra button above the prompt: a press opens the app, with no model call. counsel-review's
  // button, when it is installed, sits beside it in the same row, and its own row is then left out.
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    const { Box, Button } = $.ui.resolve(e)
    const counsel = await $.ui.render({ plugin: 'counsel-review', component: 'openButton', props: {} })
    return (
      <Box flexDirection="row" gap={1}>
        <Button key="orchestra-open" label="◆ Orchestra" onPress={() => void pressed($)} />
        {counsel}
      </Box>
    )
  })

  on('ui.render', { plugin: '*', component: 'AbovePromptList' }, ($, e, next) => {
    const rows = e.props.rows
    if (!rows.some(r => isPlugin(r.plugin, 'orchestra'))) return next(e)
    return next({ ...e, props: { ...e.props, rows: rows.filter(r => !isPlugin(r.plugin, 'counsel-review')) } })
  })
}

/** A band row's plugin, as the engine names it (`counsel-review`, or with its marketplace after an `@`). */
function isPlugin(name: string, plugin: string): boolean {
  return name === plugin || name.startsWith(`${plugin}@`)
}

async function pressed($: EngineInterface): Promise<void> {
  try {
    if ((await openApp($, '')) !== undefined) return
    const p = await startSettingsPage($)
    // No browser pane here: the skill opens the address. Not awaited: a command run from a hook waits on the turn.
    $.command.run({ command: 'orchestra:open', args: `--open ${p.url}` }).catch(error => {
      $.ui.toast(failed('Could not open Orchestra', error))
    })
  } catch (error) {
    $.ui.toast(failed('Could not open Orchestra', error))
  }
}
