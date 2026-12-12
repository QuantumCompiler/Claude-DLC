// counsel-review's mod: the /counsel-review command, the status line and the findings pane.
// The review itself is the plugin's skills and agents; this layer only asks, starts and shows.
// Every use of `$` stays in this file: the engine follows `$` only into functions declared here.
import type { EngineInterface, Register, RenderElement, RenderInput, Timer } from 'claude-code'

import { parseArgs, toReviewArgs } from '../src/args'
import type { Inputs } from '../src/args'
import { LEVEL_HEADINGS, detail } from '../src/findings'
import type { Finding, PaneData } from '../src/findings'
import { countsText, statusLine } from '../src/status'
import type { HelperState } from '../src/status'

const PANE_ID = 'counsel-review'
const POLL_MS = 3000
const IDLE_EVERY = 10 // while idle, read the state every 10th tick (30 s)
const PYTHONS = ['python3', '/opt/homebrew/bin/python3', '/usr/local/bin/python3', '/usr/bin/python3']
const NAME_TARGET = 'Name the PR or MR to review, for example: /counsel-review peer 482 or /counsel-review peer !97'

let cwd: string | undefined
let poll: Timer | undefined
let last: HelperState | undefined
let ticks = 0
let reading = false
let opensPaneWhenDone = false
let pane: PaneData = { findings: [], counts: null, label: '' }
const expanded = new Set<string>()
let python: { path: string; root: string; env: Record<string, string> } | undefined

/** Finds a Python 3.11+ once, and the plugin's folder. */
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
  throw new Error("counsel-review needs Python 3.11 or later (python3 on PATH, or Homebrew's)")
}

/** Runs `counsel.py <args>` and returns its JSON; rejects with the helper's own error. */
async function runHelper<T>($: EngineInterface, args: readonly string[]): Promise<T> {
  const py = await locatePython($)
  const ran = await $.process.run([py.path, `${py.root}/scripts/counsel.py`, ...args], { env: py.env, timeoutMs: 30_000 })
  let parsed: unknown
  try {
    parsed = JSON.parse(ran.stdout)
  } catch {
    throw new Error(ran.stderr.trim().split('\n').at(-1) ?? `counsel.py ${args[0]} printed no JSON`)
  }
  if (ran.exitCode !== 0 || (typeof parsed === 'object' && parsed !== null && 'error' in parsed)) {
    throw new Error(String((parsed as { error?: unknown }).error ?? `counsel.py ${args[0]} failed`))
  }
  return parsed as T
}

async function refresh($: EngineInterface): Promise<void> {
  if (reading || cwd === undefined) return
  reading = true
  try {
    const s = await runHelper<HelperState>($, ['state', '--cwd', cwd])
    $.ui.status(statusLine(s))
    const finished = last?.active === true && !s.active && s.run_id === last.run_id
    last = s
    if (finished && s.run_id !== null) await finish($, s)
  } catch (error) {
    $.ui.log(`counsel-review: ${error instanceof Error ? error.message : String(error)}`, { to: 'debug' })
  } finally {
    reading = false
  }
}

async function finish($: EngineInterface, s: HelperState): Promise<void> {
  if (s.phase === 'done' && s.counts !== null) $.ui.toast(`counsel-review: ${countsText(s.counts)}`)
  if (s.phase === 'failed') $.ui.toast('counsel-review: the review stopped; the conversation says why')
  const found = await runHelper<{ findings: Finding[] }>($, ['findings', '--run', s.run_id as string])
  pane = { findings: found.findings, counts: s.counts, label: statusLine(s) ?? 'counsel-review' }
  expanded.clear()
  $.ui.invalidate('ui.render')
  if (opensPaneWhenDone && found.findings.length > 0) void $.ui.open({ id: PANE_ID, title: 'counsel-review' })
  opensPaneWhenDone = false
}

/**
 * Runs one of the plugin's own skill commands as if the person had typed it. The engine refuses a
 * command run from inside `command.run` (it would wait on the turn that hook is holding), so it
 * goes out on the clock's next tick, once `/counsel-review` has answered.
 */
function runAfterCommand($: EngineInterface, command: string, args: string): void {
  $.clock.after(0, () => {
    $.command.run({ command, args }).catch(error => {
      $.ui.toast(`counsel-review could not start /${command}: ${error instanceof Error ? error.message : String(error)}`)
    })
  })
}

function startPolling($: EngineInterface): void {
  poll?.cancel()
  ticks = 0
  void refresh($)
  poll = $.clock.every(POLL_MS, () => {
    ticks++
    if (last?.active === true || ticks % IDLE_EVERY === 0) void refresh($)
  })
}

async function askMissing($: EngineInterface, i: Inputs): Promise<Inputs | string> {
  const mode = await $.ui.ask('Review whose code?', { header: 'Mode', options: ['Self: my branch', 'Peer: a PR or MR'] })
  i.mode = mode.startsWith('Peer') ? 'peer' : 'self'
  if (i.mode === 'peer') return NAME_TARGET
  const listed = await runHelper<{ routines: { name: string }[] }>($, ['routines', 'list'])
  const names = listed.routines.map(r => r.name)
  if (names.length > 1) i.routine = await $.ui.ask('Which routine?', { header: 'Routine', options: names.slice(0, 3) })
  const output = await $.ui.ask('Where should the findings go?', {
    header: 'Output',
    options: ['Session', 'Markdown file', 'PR / MR comments'],
  })
  i.output = output.startsWith('Markdown') ? 'md' : output.startsWith('PR') ? 'pr' : 'session'
  return i
}

function drawPane($: EngineInterface, e: RenderInput): RenderElement {
  const { Box, Button, Text } = $.ui.resolve(e)
  if (pane.counts === null) {
    return <Text dimColor>No review yet. Run /counsel-review self to review your branch.</Text>
  }
  const toggle = (id: string) => () => {
    if (expanded.has(id)) expanded.delete(id)
    else expanded.add(id)
    $.ui.invalidate('ui.render')
  }
  return (
    <Box flexDirection="column">
      <Text bold>{pane.label}</Text>
      {pane.findings.length === 0 && <Text>No findings.</Text>}
      {LEVEL_HEADINGS.map(([level, heading]) => {
        const group = pane.findings.filter(f => f.level === level)
        if (group.length === 0) return null
        return (
          <Box flexDirection="column" marginTop={1}>
            <Text bold>{`${heading} (${group.length})`}</Text>
            {group.map(f => (
              <Box flexDirection="column">
                <Button key={f.id} onPress={toggle(f.id)}>{`${expanded.has(f.id) ? '▾' : '▸'} ${f.title}`}</Button>
                {expanded.has(f.id) && (
                  <Box flexDirection="column" marginLeft={2}>
                    <Text dimColor>{detail(f)}</Text>
                    <Text>{f.blurb}</Text>
                    {f.beyond_diff !== undefined && <Text dimColor>{`Beyond the diff: ${f.beyond_diff}`}</Text>}
                  </Box>
                )}
              </Box>
            ))}
          </Box>
        )
      })}
    </Box>
  )
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    cwd = e.cwd
    await $.command.register({
      name: 'counsel-review',
      description: 'Review your branch or a PR/MR: Critical, Medium and Low findings, line by line',
      argumentHint: '<self|peer> [PR/MR] [--routine name] [--output session|md|pr] [--base ref]',
      aliases: ['cr'],
    })
    startPolling($)
    return started
  })

  on('command.run', { command: 'counsel-review' }, async ($, e) => {
    const parsed = parseArgs(e.args)
    if (parsed.errors.length > 0) return { text: `counsel-review: ${parsed.errors.join('; ')}` }
    if (parsed.routines !== undefined) {
      runAfterCommand($, 'counsel-review:routines', parsed.routines)
      return { text: `/counsel-review:routines ${parsed.routines}`.trim(), isTextDisplayOnly: true }
    }
    if (parsed.pane === true) {
      await $.ui.open({ id: PANE_ID, title: 'counsel-review' })
      return { text: 'counsel-review pane opened.' }
    }
    const inputs = e.args.trim() === '' ? await askMissing($, parsed) : parsed
    if (typeof inputs === 'string') return { text: inputs }
    if (inputs.mode === 'peer' && inputs.target === undefined) return { text: NAME_TARGET }
    opensPaneWhenDone = true
    // The review is the plugin's own skill: run it as if /counsel-review:review had been typed.
    const args = toReviewArgs(inputs)
    runAfterCommand($, 'counsel-review:review', args)
    startPolling($)
    return { text: `counsel-review: starting ${args}`, isTextDisplayOnly: true }
  }).catch(() => ({ text: 'counsel-review stopped before it started the review; `claude --debug` says why.' }))

  on('ui.render', { component: 'Pane', requestId: PANE_ID }, ($, e) => drawPane($, e))
}
