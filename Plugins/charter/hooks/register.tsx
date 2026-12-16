// Charter's mod.
// - The Atlas button in the shared row above the prompt, only in a project with .claude/charter/atlas.json. It reads
//   "◆ Atlas", or "◆ Atlas · stale" when `atlas.py status` says so. The status is read at session start, every few
//   minutes and after a press, in the background: a render only reads what was last found.
// - A press runs `atlas.py serve --background` and opens the printed address in the desktop app's browser pane with
//   no model call; without a browser pane the address is shown in a toast, and a failure is a toast with the reason.
// Every use of `$` stays in this file: the engine follows `$` only into functions declared here.
import type { EngineInterface, Register, Timer } from 'claude-code'

import { buttonRow } from '../vendor/ink-mod/buttonRow'
import {
  BROWSER, LABEL, addressOf, addressToast, answerText, configPath, failureReason, failureToast, labelFor,
  serveArgs, statusArgs, tabFor,
} from '../src/atlas'

const REFRESH_MS = 120_000
const PYTHONS = ['python3', '/opt/homebrew/bin/python3', '/usr/local/bin/python3', '/usr/bin/python3']

let cwd: string | undefined
/** Whether this project has an atlas.json; the button is drawn only when it does. */
let present = false
let label = LABEL
let poll: Timer | undefined
let reading = false

type Env = Record<string, string>

async function locate($: EngineInterface): Promise<{ python: string; root: string; data: string; env: Env }> {
  const env = await $.process.hookEnv()
  const root = env['CLAUDE_PLUGIN_ROOT']
  const data = env['CLAUDE_PLUGIN_DATA']
  if (root === undefined) throw new Error('CLAUDE_PLUGIN_ROOT is not set')
  if (data === undefined) throw new Error('CLAUDE_PLUGIN_DATA is not set')
  for (const python of PYTHONS) {
    try {
      const ran = await $.process.run([python, '-c', 'import sys; print(sys.version_info >= (3, 8))'], { env, timeoutMs: 5000 })
      if (ran.exitCode === 0 && ran.stdout.trim() === 'True') return { python, root, data, env }
    } catch {
      // not there: try the next one
    }
  }
  throw new Error('Charter needs Python 3')
}

/** Reads whether there is an atlas.json and, if so, the status. Never throws; never run from a render. */
async function refresh($: EngineInterface): Promise<void> {
  if (reading || cwd === undefined) return
  reading = true
  try {
    const here = await $.process.run(['test', '-f', configPath(cwd)], { timeoutMs: 5000 })
    present = here.exitCode === 0
    if (!present) return
    const py = await locate($)
    const ran = await $.process.run([py.python, `${py.root}/scripts/atlas.py`, ...statusArgs(cwd, py.data)], {
      env: py.env,
      timeoutMs: 30_000,
    })
    label = ran.exitCode === 0 ? labelFor(ran.stdout) : LABEL
  } catch (error) {
    $.ui.log(`charter status: ${error instanceof Error ? error.message : String(error)}`, { to: 'debug' })
  } finally {
    reading = false
  }
}

/**
 * Opens an address in the desktop app's browser pane with no model in the way. A tab already on the address's
 * origin is sent to it; the pane is put on screen. False where there is no browser pane to call.
 */
async function openInPane($: EngineInterface, url: string): Promise<boolean> {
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
      : await call(BROWSER.navigate, { url, tabId: tab })
    if (!ok(opened)) return false
    if (tab !== undefined) await call(BROWSER.select, { tabId: tab })
    await call(BROWSER.show, { pane: 'preview' }).catch(() => undefined)
    return true
  } catch {
    return false
  }
}

/** A press of the Atlas button: the preview in the browser pane, else its address in a toast; a failure says why. */
async function pressed($: EngineInterface): Promise<void> {
  try {
    if (cwd === undefined) throw new Error('no project folder')
    const py = await locate($)
    const ran = await $.process.run([py.python, `${py.root}/scripts/atlas.py`, ...serveArgs(cwd, py.data)], {
      env: py.env,
      timeoutMs: 30_000,
    })
    const url = ran.exitCode === 0 ? addressOf(ran.stdout) : undefined
    if (url === undefined) {
      $.ui.toast(failureToast(failureReason(ran.exitCode, ran.stdout, ran.stderr)))
    } else if (!(await openInPane($, url))) {
      $.ui.toast(addressToast(url))
    }
  } catch (error) {
    $.ui.toast(failureToast(error instanceof Error ? error.message : String(error)))
  }
  void refresh($)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    cwd = e.cwd
    present = false
    label = LABEL
    poll?.cancel()
    void refresh($)
    poll = $.clock.every(REFRESH_MS, () => void refresh($))
    return started
  })

  // The Atlas button: drawn only where the project has an atlas.json. It reads what was last found, so a render
  // never waits on a command.
  on('ui.render', { plugin: 'charter', component: 'openButton' }, ($, e, next) => {
    if (!present) return next(e)
    const { Button } = $.ui.resolve(e)
    return <Button key={`claude-dlc-button-charter-${e.requestId}`} label={label} onPress={() => void pressed($)} />
  })
  buttonRow(on)
}
