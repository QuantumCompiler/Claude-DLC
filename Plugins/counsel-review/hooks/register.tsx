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
import {
  SYSTEM, TOOLS, asDraft, choiceOf, draftLines, newChat, renderPrompt, textOf, toolCalls, waitsForPerson,
} from '../src/creator'
import type { Block, Chat, Turn } from '../src/creator'
import {
  GROUPS, edit, label, newDraft, options, pending, reset, saveArgs, shown, skillOn, toggleSkill,
} from '../src/settings'
import type { Described, Draft, Row } from '../src/settings'
import { countsText, statusLine, statusSentence } from '../src/status'
import type { HelperState } from '../src/status'

const PANE_ID = 'counsel-review'
const SETUP_ID = 'counsel-review-setup'
const SETTINGS_ID = 'counsel-review-settings'
const CREATE_ID = 'counsel-review-create'
const CREATE_STEPS = 12 // model calls in one go before the creator must hand back to the person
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
let described: Described | undefined
let draft: Draft = newDraft()
let chat: Chat = newChat()
let chatModel: string | undefined
let typed = ''
let chatGen = 0 // a reopened pane is a new chat: replies still on their way to the old one are dropped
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

function changeDraft($: EngineInterface, next: Draft): void {
  draft = next
  $.ui.invalidate('ui.render')
}

async function openSettings($: EngineInterface): Promise<void> {
  described = await runHelper<Described>($, ['settings', '--all'])
  draft = newDraft()
  $.ui.invalidate('ui.render')
  await $.ui.open({ id: SETTINGS_ID, title: 'counsel-review settings', focus: true, closeOnEscape: true })
}

/** Saves every change at once; on a refused value nothing is saved and the edits stay. */
async function saveSettings($: EngineInterface): Promise<void> {
  const d = described
  const count = pending(draft)
  if (d === undefined || count === 0) return changeDraft($, { ...draft, note: 'Nothing to save.' })
  described = await runHelper<Described>($, saveArgs(draft, d.skills))
  changeDraft($, { ...newDraft(), note: `Saved ${count} change${count === 1 ? '' : 's'} to ${described.file}.` })
  void refresh($)
}

function drawSettingRow($: EngineInterface, e: RenderInput, row: Row): RenderElement {
  const { Box, Button, Input, Select, Text } = $.ui.resolve(e)
  const text = shown(row, draft)
  const resetting = draft.resets.includes(row.key)
  const where = resetting ? 'back to the default on save' : draft.edits[row.key] !== undefined ? 'changed, not saved' : row.set ? 'set in settings.toml' : 'default'
  return (
    <Box key={`row-${row.key}`} flexDirection="column">
      {row.kind === 'choice'
        ? <Select key={`v-${row.key}`} label={label(row.key)} options={options(row, text)} value={text}
            onSelect={v => changeDraft($, edit(draft, row, v))} />
        : <Input key={`v-${row.key}`} label={label(row.key)} value={text} placeholder="none"
            onInput={v => changeDraft($, edit(draft, row, v))} onSubmit={v => changeDraft($, edit(draft, row, v))} />}
      <Box flexDirection="row" gap={2}>
        <Text dimColor>{where}</Text>
        {row.set && !resetting && <Button key={`reset-${row.key}`} onPress={() => changeDraft($, reset(draft, row.key))}>Reset</Button>}
      </Box>
    </Box>
  )
}

function drawSettings($: EngineInterface, e: RenderInput): RenderElement {
  const { Box, Button, Select, Text } = $.ui.resolve(e)
  const d = described
  if (d === undefined) return <Text dimColor>Run /counsel-review:settings to open counsel-review's settings.</Text>
  const rows = new Map(d.settings.map(r => [r.key, r]))
  const count = pending(draft)
  return (
    <Box flexDirection="column">
      <Text dimColor>{d.file}</Text>
      <Box flexDirection="column" overflowY="scroll">
        {GROUPS.map(g => (
          <Box key={`group-${g.title}`} flexDirection="column" marginTop={1}>
            <Text bold>{g.title}</Text>
            <Text dimColor>{g.note}</Text>
            {g.keys.flatMap(k => {
              const row = rows.get(k)
              return row === undefined ? [] : [drawSettingRow($, e, row)]
            })}
          </Box>
        ))}
        <Box key="group-skills" flexDirection="column" marginTop={1}>
          <Text bold>Review skills</Text>
          <Text dimColor>Off: no routine that uses "all" runs it. A routine that names it still does.</Text>
          {d.skills.map(s => (
            <Box key={`skill-${s.name}`} flexDirection="column">
              {s.file_enabled
                ? <Select key={`on-${s.name}`} label={`${s.name}${s.local ? ' (local)' : ''}`}
                    options={[{ value: 'on', label: 'On' }, { value: 'off', label: 'Off' }]}
                    value={skillOn(s, draft) ? 'on' : 'off'}
                    onSelect={v => changeDraft($, toggleSkill(draft, s, v === 'on'))} />
                : <Text key={`on-${s.name}`}>{s.name}: off in its own file</Text>}
              <Text dimColor>{s.applies}</Text>
            </Box>
          ))}
          {d.skills_off_set && !draft.resets.includes('skills_off') && (
            <Button key="reset-skills" onPress={() => changeDraft($, reset(draft, 'skills_off'))}>Turn every skill back on</Button>
          )}
        </Box>
      </Box>
      <Box flexDirection="row" gap={2} marginTop={1}>
        <Button key="save" autoFocus onPress={() => void saveSettings($).catch(err => changeDraft($, { ...draft, note: failed('Not saved', err) }))}>
          {count > 0 ? `Save ${count} change${count === 1 ? '' : 's'}` : 'Save'}
        </Button>
        <Button key="discard" onPress={() => changeDraft($, newDraft())}>Discard changes</Button>
        <Button key="close" onPress={() => void $.ui.close({ id: SETTINGS_ID })}>Close</Button>
      </Box>
      {draft.note !== '' && <Text dimColor>{draft.note}</Text>}
    </Box>
  )
}

function changeChat($: EngineInterface, next: Partial<Chat>): void {
  chat = { ...chat, ...next }
  $.ui.invalidate('ui.render')
}

/** Answers one of the creator's tools; ask_choice and propose_draft only change what the pane shows. */
async function answerTool($: EngineInterface, name: string, input: Record<string, unknown>, gen: number): Promise<{ result: string; isError: boolean }> {
  const toolResult = (result: string, isError = false) => ({ result, isError })
  try {
    if (name === 'list_skills') {
      const listed = await runHelper<{ skills: { name: string; applies: string; local: boolean; enabled: boolean }[] }>($, ['skills'])
      return toolResult(JSON.stringify(listed.skills.map(k => ({ name: k.name, applies: k.applies, local: k.local, on: k.enabled }))))
    }
    if (name === 'read_skill') {
      const shown = await runHelper<{ text: string }>($, ['create', 'show-skill', '--name', String(input['name'] ?? '')])
      return toolResult(shown.text)
    }
    if (name === 'check_draft' || name === 'propose_draft') {
      const d = asDraft(input['draft'])
      const checked = await runHelper<{ problems: string[] }>($, ['create', 'check', '--draft', JSON.stringify(d)])
      if (checked.problems.length > 0) return toolResult(`Problems:\n- ${checked.problems.join('\n- ')}`, name === 'propose_draft')
      if (name === 'check_draft') return toolResult('No problems.')
      if (gen === chatGen) changeChat($, { proposal: d, choices: null })
      return toolResult('Shown to the user with Save, Keep talking and Cancel. Their answer comes as their next message.')
    }
    if (name === 'ask_choice') {
      const c = choiceOf(input)
      if (c === null) return toolResult('ask_choice needs a question and at least two options.', true)
      if (gen === chatGen) changeChat($, { choices: c })
      return toolResult('Shown to the user as buttons. Their answer comes as their next message.')
    }
    return toolResult(`No tool named ${name}.`, true)
  } catch (error) {
    return toolResult(failed('That failed', error), true)
  }
}

/** Runs the creator until it waits for the person: each reply's text goes into the pane, each tool is answered. */
async function creatorTurn($: EngineInterface): Promise<void> {
  if (chat.busy) return
  const gen = chatGen
  changeChat($, { busy: true })
  try {
    chatModel ??= await $.session.model()
    for (let step = 0; step < CREATE_STEPS; step++) {
      const reply = await $.model.complete({ model: chatModel, system: SYSTEM, prompt: renderPrompt(chat.turns), tools: TOOLS, maxTokens: 4000 })
      if (gen !== chatGen) return
      if (!reply.isAnswered) {
        changeChat($, { lines: [...chat.lines, { who: 'note', text: `The creator could not answer (${reply.reason}). Type again to retry.` }] })
        return
      }
      const content = (reply.content ?? [{ type: 'text', text: reply.text }]) as Block[]
      const said = textOf(content)
      if (said !== '') changeChat($, { turns: [...chat.turns, { kind: 'creator', text: said }], lines: [...chat.lines, { who: 'creator', text: said }] })
      const calls = toolCalls(content)
      if (calls.length === 0) return
      const done: Turn[] = []
      for (const c of calls) done.push({ kind: 'tool', name: c.name, input: c.input, ...(await answerTool($, c.name, c.input, gen)) })
      if (gen !== chatGen) return
      changeChat($, { turns: [...chat.turns, ...done] })
      if (calls.some(c => waitsForPerson(c.name)) && (chat.choices !== null || chat.proposal !== null)) return
    }
    changeChat($, { lines: [...chat.lines, { who: 'note', text: 'The creator paused. Type to carry on.' }] })
  } catch (error) {
    $.ui.log(failed('counsel-review creator', error), { to: 'debug' })
    if (gen === chatGen) changeChat($, { lines: [...chat.lines, { who: 'note', text: failed('The creator stopped', error) }] })
  } finally {
    if (gen === chatGen) changeChat($, { busy: false })
  }
}

/** The person's words (typed, or a button's answer) go to the creator with what it is owed. */
function say($: EngineInterface, text: string): void {
  const words = text.trim()
  if (words === '' || chat.busy || chat.saved) return
  typed = ''
  changeChat($, {
    turns: [...chat.turns, { kind: 'you', text: words }],
    lines: [...chat.lines, { who: 'you', text: words }],
    choices: null, proposal: null,
  })
  void creatorTurn($)
}

async function openCreate($: EngineInterface, args: string): Promise<void> {
  chatGen++
  chat = newChat()
  typed = ''
  const start = args.trim() === '' ? 'Hi.' : `I want to create: ${args.trim()}`
  chat.turns = [{ kind: 'you', text: start }]
  $.ui.invalidate('ui.render')
  await $.ui.open({ id: CREATE_ID, title: 'counsel-review: create', focus: true })
  // The first reply comes after the command has returned, outside its hook.
  $.clock.after(0, () => void creatorTurn($))
}

async function saveCreated($: EngineInterface): Promise<void> {
  const d = chat.proposal
  if (d === null) return
  const saved = await runHelper<{ written: string[] }>($, ['create', 'save', '--draft', JSON.stringify(d)])
  const name = d.routine !== null ? `routine "${String(d.routine['name'])}"` : `skill "${String(d.skills[0]?.['name'] ?? '')}"`
  const use = d.routine !== null ? ` Use it with /counsel-review self --routine ${String(d.routine['name'])}, or pick it in /cr setup.` : ''
  changeChat($, {
    saved: true, proposal: null, choices: null,
    lines: [...chat.lines, { who: 'note', text: `Saved: ${saved.written.join(', ')}.${use}` }],
  })
  $.ui.toast(`counsel-review: saved the ${name}`)
}

function drawCreate($: EngineInterface, e: RenderInput): RenderElement {
  const { Box, Button, Input, Text } = $.ui.resolve(e)
  const c = chat
  return (
    <Box flexDirection="column">
      <Box flexDirection="column" overflowY="scroll">
        {c.lines.map((line, i) => (
          <Box key={`line-${i}`} flexDirection="column" marginTop={1}>
            {line.who === 'note'
              ? <Text dimColor>{line.text}</Text>
              : <Text><Text bold>{line.who === 'you' ? 'You: ' : 'Creator: '}</Text>{line.text}</Text>}
          </Box>
        ))}
        {c.choices !== null && (
          <Box key="choices" flexDirection="row" gap={2} marginTop={1}>
            {c.choices.options.map((o, i) => <Button key={`choice-${i}`} onPress={() => say($, o)}>{o}</Button>)}
          </Box>
        )}
        {c.proposal !== null && (
          <Box key="proposal" flexDirection="column" marginTop={1} borderStyle="round" paddingX={1}>
            <Text bold>Draft</Text>
            {draftLines(c.proposal).map((t, i) => <Text key={`d-${i}`}>{t}</Text>)}
            <Box flexDirection="row" gap={2} marginTop={1}>
              <Button key="save" onPress={() => void saveCreated($).catch(err => changeChat($, { lines: [...chat.lines, { who: 'note', text: failed('Not saved', err) }] }))}>Save</Button>
              <Button key="talk" onPress={() => changeChat($, { proposal: null })}>Keep talking</Button>
              <Button key="cancel" onPress={() => void $.ui.close({ id: CREATE_ID })}>Cancel</Button>
            </Box>
          </Box>
        )}
      </Box>
      {c.busy && <Text dimColor>Creator is thinking…</Text>}
      {c.saved
        ? <Button key="close" onPress={() => void $.ui.close({ id: CREATE_ID })}>Close</Button>
        : <Input key="reply" label="You" placeholder={c.choices !== null ? 'pick above, or type something else' : 'type a reply'}
            autoFocus value={typed} onInput={v => { typed = v; $.ui.invalidate('ui.render') }} onSubmit={v => say($, v)} />}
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
      argumentHint: '<self|peer|setup|settings|create> [PR/MR] [--routine name] [--output session|md|pr] [--base ref]',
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
    if (parsed.create !== undefined) {
      await openCreate($, parsed.create)
      return { text: 'counsel-review create opened.', isTextDisplayOnly: true }
    }
    if (parsed.settings === true) {
      await openSettings($)
      return { text: 'counsel-review settings opened.', isTextDisplayOnly: true }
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

  // /counsel-review:settings is the plugin's skill; answering it here opens the pane instead of a model turn.
  on('command.run', { command: 'counsel-review:settings' }, async ($, e, next) => {
    try {
      await openSettings($)
      return { text: 'counsel-review settings opened.', isTextDisplayOnly: true }
    } catch (error) {
      $.ui.log(failed('counsel-review settings pane', error), { to: 'debug' })
      return next(e) // the skill shows the settings as text instead
    }
  })
  on('ui.render', { component: 'Pane', requestId: SETTINGS_ID }, ($, e) => drawSettings($, e))

  // /counsel-review:create is the plugin's skill; answering it here runs it as a side chat in its own pane.
  on('command.run', { command: 'counsel-review:create' }, async ($, e, next) => {
    try {
      await openCreate($, e.args)
      return { text: 'counsel-review create opened in its own pane.', isTextDisplayOnly: true }
    } catch (error) {
      $.ui.log(failed('counsel-review create pane', error), { to: 'debug' })
      return next(e) // the skill runs the same questions in the main conversation instead
    }
  })
  on('ui.render', { component: 'Pane', requestId: CREATE_ID }, ($, e) => drawCreate($, e))
}
