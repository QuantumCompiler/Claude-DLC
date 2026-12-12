// Orchestra's status line: one word for the role running now (named in Orchestra's settings), or
// Skipped, Disabled or Error. Watches Orchestra's agent calls as they start and end, and asks
// orchestra.py for the rest every few seconds. Every use of `$` stays in this file: the engine
// follows `$` only into functions declared here.
import type { EngineInterface, Register, Timer } from 'claude-code'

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
      [py.path, `${py.root}/scripts/orchestra.py`, 'statusbar', '--session', session, '--since', String(since)],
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
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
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
}
