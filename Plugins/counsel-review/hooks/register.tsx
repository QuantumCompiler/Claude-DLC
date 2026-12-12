// counsel-review's mod: the /counsel-review command, the status line and the findings pane.
// The review itself is the plugin's skills and agents; this layer only asks, starts and shows.
// Every use of `$` stays in this file: the engine follows `$` only into functions declared here.
import type { EngineInterface, Register, RenderElement, RenderInput, Timer } from 'claude-code'

import { parseArgs, toReviewArgs } from '../src/args'
import type { Inputs } from '../src/args'
import { LEVEL_HEADINGS, detail } from '../src/findings'
import type { Finding, PaneData } from '../src/findings'
import { MODE_OPTIONS, OUTPUT_OPTIONS, newSetup, runArgs } from '../src/setup'
import type { Setup } from '../src/setup'
import { countsText, statusLine, statusSentence } from '../src/status'
import type { HelperState } from '../src/status'

const PANE_ID = 'counsel-review'
const SETUP_ID = 'counsel-review-setup'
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
let setup: Setup | undefined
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
  pane = { findings: found.findings, counts: s.counts, label: statusSentence(s) }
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

/** Reads the saved defaults and the routines, and opens the setup pane on them. */
async function openSetup($: EngineInterface): Promise<void> {
  const [defaults, listed] = await Promise.all([
    runHelper<{ mode: string; routine: string; output: string }>($, ['settings']),
    runHelper<{ routines: { name: string }[] }>($, ['routines', 'list']),
  ])
  setup = newSetup(defaults, listed.routines.map(r => r.name))
  $.ui.invalidate('ui.render')
  await $.ui.open({ id: SETUP_ID, title: 'counsel-review setup', focus: true, closeOnEscape: true })
}

function changeSetup($: EngineInterface, change: Partial<Setup>): void {
  if (setup === undefined) return
  setup = { ...setup, note: '', ...change }
  $.ui.invalidate('ui.render')
}

/** Run review: the review skill on the pane's choices, started from the press, outside any command hook. */
async function runFromSetup($: EngineInterface): Promise<void> {
  if (setup === undefined) return
  const ready = runArgs(setup)
  if ('problem' in ready) {
    changeSetup($, { note: ready.problem })
    return
  }
  opensPaneWhenDone = true
  await $.ui.close({ id: SETUP_ID })
  startPolling($)
  await $.command.run({ command: 'counsel-review:review', args: ready.args })
}

/** Save as my defaults: what a bare /counsel-review run and the status line use. */
async function saveFromSetup($: EngineInterface): Promise<void> {
  if (setup === undefined) return
  const s = setup
  const saved = await runHelper<{ mode: string; routine: string; output: string }>($, [
    'settings', '--mode', s.mode, '--routine', s.routine, '--output', s.output,
  ])
  changeSetup($, { note: `Saved as your defaults: ${saved.mode}, ${saved.routine}, ${saved.output}.` })
  void refresh($)
}

function failed(what: string, error: unknown): string {
  return `${what}: ${error instanceof Error ? error.message : String(error)}`
}

function drawSetup($: EngineInterface, e: RenderInput): RenderElement {
  const { Box, Button, Input, Select, Text } = $.ui.resolve(e)
  const s = setup
  if (s === undefined) return <Text dimColor>Run /counsel-review setup to set up a review.</Text>
  return (
    <Box flexDirection="column">
      <Select key="mode" label="Mode" autoFocus options={MODE_OPTIONS} value={s.mode}
        onSelect={v => changeSetup($, { mode: v === 'peer' ? 'peer' : 'self' })} />
      {s.mode === 'peer' && (
        <Input key="target" label="PR / MR" placeholder="482, !97 or a URL" value={s.target}
          onInput={v => changeSetup($, { target: v })} onSubmit={v => changeSetup($, { target: v })} />
      )}
      <Select key="routine" label="Routine" options={s.routines.map(r => ({ value: r }))} value={s.routine}
        onSelect={v => changeSetup($, { routine: v })} />
      <Select key="output" label="Output" options={OUTPUT_OPTIONS} value={s.output}
        onSelect={v => changeSetup($, { output: v === 'md' || v === 'pr' ? v : 'session' })} />
      {s.mode === 'self' && (
        <Input key="base" label="Base" placeholder="the default branch" value={s.base}
          onInput={v => changeSetup($, { base: v })} onSubmit={v => changeSetup($, { base: v })} />
      )}
      <Box flexDirection="row" gap={2} marginTop={1}>
        <Button key="run" onPress={() => void runFromSetup($).catch(err => changeSetup($, { note: failed('Could not start', err) }))}>
          Run review
        </Button>
        <Button key="save" onPress={() => void saveFromSetup($).catch(err => changeSetup($, { note: failed('Could not save', err) }))}>
          Save as my defaults
        </Button>
      </Box>
      {s.note !== '' && <Text dimColor>{s.note}</Text>}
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
      argumentHint: '<self|peer|setup> [PR/MR] [--routine name] [--output session|md|pr] [--base ref]',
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
    if (parsed.setup === true) {
      await openSetup($)
      return { text: 'counsel-review setup opened.', isTextDisplayOnly: true }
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
  on('ui.render', { component: 'Pane', requestId: SETUP_ID }, ($, e) => drawSetup($, e))
}
