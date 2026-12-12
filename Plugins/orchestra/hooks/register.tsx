// Orchestra's mod.
// - The status line: one word for the role running now (named in Orchestra's settings), or Skipped,
//   Disabled or Error. Watches Orchestra's agent calls as they start and end, and asks orchestra.py
//   for the rest every few seconds.
// - The settings pane: answers /orchestra:settings (the plugin's skill, which runs only when this
//   mod does not answer) by opening a pane over `orchestra.py settings`.
// Every use of `$` stays in this file: the engine follows `$` only into functions declared here.
import type { EngineInterface, Register, RenderElement, RenderInput, Timer } from 'claude-code'

import {
  BOOL_OPTIONS, SCOPE_OPTIONS, edit, grouped, isModel, label, modelOptions, newDraft, overridden, pending,
  reset, saveArgs, shown, sourceText,
} from '../src/settings'
import type { Described, Draft, Row } from '../src/settings'

import { SKIPPED_FOR, orchestraAgent, statusWord } from '../src/statusline'
import type { BarState } from '../src/statusline'

const SETTINGS_ID = 'orchestra-settings'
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
let described: Described | undefined
let draft: Draft = newDraft()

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

/** Runs `orchestra.py [--project cwd] <args>` and returns its JSON; rejects with the helper's own error. */
async function runHelper<T>($: EngineInterface, args: readonly string[]): Promise<T> {
  const py = await locatePython($)
  const project = cwd === undefined ? [] : ['--project', cwd]
  const ran = await $.process.run([py.path, `${py.root}/scripts/orchestra.py`, ...project, ...args], { env: py.env, timeoutMs: 30_000 })
  let parsed: unknown
  try {
    parsed = JSON.parse(ran.stdout)
  } catch {
    throw new Error(ran.stderr.trim().split('\n').at(-1) ?? `orchestra.py ${args[0]} printed no JSON`)
  }
  if (typeof parsed === 'object' && parsed !== null && 'error' in parsed) {
    throw new Error(String((parsed as { error: unknown }).error))
  }
  if (ran.exitCode !== 0) throw new Error(`orchestra.py ${args[0]} exited ${ran.exitCode}`)
  return parsed as T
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
}

function changeDraft($: EngineInterface, next: Draft): void {
  draft = next
  $.ui.invalidate('ui.render')
}

function failed(what: string, error: unknown): string {
  return `${what}: ${error instanceof Error ? error.message : String(error)}`
}

async function openSettings($: EngineInterface): Promise<void> {
  described = await runHelper<Described>($, ['settings'])
  draft = newDraft(draft.scope)
  $.ui.invalidate('ui.render')
  await $.ui.open({ id: SETTINGS_ID, title: 'Orchestra settings', focus: true, closeOnEscape: true })
}

/** Saves every change at once into the chosen file; on a refused value nothing is saved and the edits stay. */
async function saveSettings($: EngineInterface): Promise<void> {
  const count = pending(draft)
  if (count === 0) return changeDraft($, { ...draft, note: 'Nothing to save.' })
  described = await runHelper<Described>($, saveArgs(draft))
  const where = draft.scope === 'user' ? described.scopes.user : described.scopes.project
  changeDraft($, { ...newDraft(draft.scope), note: `Saved ${count} change${count === 1 ? '' : 's'} to ${where}.` })
  void refresh($)
}

function drawRow($: EngineInterface, e: RenderInput, row: Row): RenderElement {
  const { Box, Button, Input, Select, Text } = $.ui.resolve(e)
  const text = shown(row, draft)
  const changed = draft.edits[row.key] !== undefined
  const resetting = draft.resets.includes(row.key)
  const control = row.readonly
    ? <Text key={`v-${row.key}`}>{label(row.key)}: {text}</Text>
    : row.kind === 'bool'
      ? <Select key={`v-${row.key}`} label={label(row.key)} options={BOOL_OPTIONS} value={text}
          onSelect={v => changeDraft($, edit(draft, row, v))} />
      : isModel(row)
        ? <Select key={`v-${row.key}`} label={label(row.key)} options={modelOptions(text)} value={text}
            onSelect={v => changeDraft($, edit(draft, row, v))} />
        : <Input key={`v-${row.key}`} label={label(row.key)} value={text}
            placeholder={row.kind === 'list' ? 'comma-separated' : undefined}
            onInput={v => changeDraft($, edit(draft, row, v))} onSubmit={v => changeDraft($, edit(draft, row, v))} />
  const where = row.readonly
    ? 'set in the agent file; shown for reference'
    : resetting ? `back to ${draft.scope === 'user' ? 'the default' : 'the all-projects value'} on save`
      : changed ? 'changed, not saved' : sourceText(row)
  return (
    <Box key={`row-${row.key}`} flexDirection="column">
      {control}
      <Box flexDirection="row" gap={2}>
        <Text dimColor>{where}</Text>
        {!row.readonly && !resetting && overridden(row, draft.scope) && (
          <Button key={`reset-${row.key}`} onPress={() => changeDraft($, reset(draft, row))}>Reset</Button>
        )}
      </Box>
    </Box>
  )
}

function drawSettings($: EngineInterface, e: RenderInput): RenderElement {
  const { Box, Button, Select, Text } = $.ui.resolve(e)
  const d = described
  if (d === undefined) return <Text dimColor>Run /orchestra:settings to open Orchestra's settings.</Text>
  const scopes = d.scopes.project === null ? SCOPE_OPTIONS.slice(0, 1) : SCOPE_OPTIONS
  const count = pending(draft)
  return (
    <Box flexDirection="column">
      <Select key="scope" label="Save to" options={scopes} value={draft.scope} autoFocus
        onSelect={v => changeDraft($, { ...draft, scope: v === 'project' ? 'project' : 'user', note: '' })} />
      <Text dimColor>{draft.scope === 'user' ? d.scopes.user : d.scopes.project} · a project's file wins over all projects</Text>
      {d.environment !== null && (
        <Text dimColor>{d.environment} is set for this session and overrides the Orchestra switch until it ends.</Text>
      )}
      <Box flexDirection="column" overflowY="scroll">
        {grouped(d.settings).map(g => (
          <Box key={`group-${g.title}`} flexDirection="column" marginTop={1}>
            <Text bold>{g.title}</Text>
            {g.rows.map(row => drawRow($, e, row))}
          </Box>
        ))}
      </Box>
      <Box flexDirection="row" gap={2} marginTop={1}>
        <Button key="save" onPress={() => void saveSettings($).catch(err => changeDraft($, { ...draft, note: failed('Not saved', err) }))}>
          {count > 0 ? `Save ${count} change${count === 1 ? '' : 's'}` : 'Save'}
        </Button>
        <Button key="discard" onPress={() => changeDraft($, newDraft(draft.scope))}>Discard changes</Button>
        <Button key="close" onPress={() => void $.ui.close({ id: SETTINGS_ID })}>Close</Button>
      </Box>
      {draft.note !== '' && <Text dimColor>{draft.note}</Text>}
    </Box>
  )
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

  // /orchestra:settings is the plugin's skill; answering it here opens the pane instead of a model turn.
  on('command.run', { command: 'orchestra:settings' }, async ($, e, next) => {
    try {
      await openSettings($)
      return { text: 'Orchestra settings opened.', isTextDisplayOnly: true }
    } catch (error) {
      $.ui.log(failed('orchestra settings pane', error), { to: 'debug' })
      return next(e) // the skill shows the settings as text instead
    }
  })

  on('ui.render', { component: 'Pane', requestId: SETTINGS_ID }, ($, e) => drawSettings($, e))
}
