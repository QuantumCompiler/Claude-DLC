// Foundry's mod: its commands, the status line, and the web app's bridge.
// The web app (scripts/page_server.py serving app/dist/) shows the home page and every view; this mod
// starts its server, sends it to the view a command names, runs the creator's model, and follows the
// reviews the app starts. The review itself is Orchestra's engine running the plugin's job pack.
// Every use of `$` stays in this file: the engine follows `$` only into functions declared here.
import type { EngineInterface, Register, Timer } from 'claude-code'

import { parseArgs, toReviewArgs } from '../src/args'
import { routinesView, sendArgs } from '../src/app'
import type { View } from '../src/app'
import {
  TOOLS, systemPrompt, asEvents, attachOf, attachedBlock, attachedNames, checklistOf, choiceOf, newChat, pageState, pickedAnswer, renderPrompt, textOf,
  toolCalls, waitsForPerson,
} from '../src/creator'
import type { Attached, Block, Chat, Kind, Proposal, Turn } from '../src/creator'
import { notice, renamed, typedByPerson, typedLine, typedOld } from '../src/oldnames'
import type { Typed } from '../src/oldnames'
import { BROWSER, answerText, buttonLabel, tabFor } from '../src/pane'
import { autoToast, countsText, notRead, requestToast, statusLine } from '../src/status'
import type { AutoEntry, HelperState, NewRequest } from '../src/status'
import { buttonRow } from '../vendor/ink-mod/buttonRow'

const CREATE_STEPS = 12 // model calls in one go before the creator must hand back to the person
const POLL_MS = 3000
const IDLE_EVERY = 10 // while idle, read the state every 10th tick (30 s)
const PYTHONS = ['python3', '/opt/homebrew/bin/python3', '/usr/local/bin/python3', '/usr/bin/python3']
const NAME_TARGET = 'Name the PR or MR to review, for example: /foundry:run peer 482 or /foundry:run peer !97'

let cwd: string | undefined
let poll: Timer | undefined
let last: HelperState | undefined
let ticks = 0
let reading = false
let showsReviewWhenDone = false
/** A review started from the app on another repository, or a clone: the status line follows the newest review anywhere. */
let watchAny = false
let chat: Chat = newChat()
/** Whether a creator chat has started: before one, the Create view offers to start one. */
let chatOpen = false
let chatModel: string | undefined
let chatGen = 0 // a new /foundry:create is a new chat: replies still on their way to the old one are dropped
/** The web app's server (scripts/page_server.py), while it runs: one for the session. */
type PageServer = { base: string; url: string; token: string; proc: AsyncGenerator<unknown, unknown> }
let app: PageServer | undefined
/** Where a command last sent the app; the page follows each new seq once. */
let nav: { view: View; seq: number } = { view: '', seq: 0 }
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
  throw new Error("Foundry needs Python 3.11 or later (python3 on PATH, or Homebrew's)")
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
    const s = await runHelper<HelperState>($, ['state', '--cwd', cwd, ...(watchAny ? ['--latest'] : [])])
    $.ui.status(statusLine(s))
    if ((s.waiting ?? 0) !== (last?.waiting ?? 0)) $.ui.invalidate('ui.render')
    const finished = last?.active === true && !s.active && s.run_id === last.run_id
    last = s
    if (finished && s.run_id !== null) await finish($, s)
    // The phone reaches the app only while its server runs: start it once phone access is on.
    if (s.phone === true && app === undefined) {
      try {
        await startApp($)
      } catch (error) {
        $.ui.log(failed('Foundry phone access', error), { to: 'debug' })
      }
    }
  } catch (error) {
    $.ui.log(`Foundry: ${error instanceof Error ? error.message : String(error)}`, { to: 'debug' })
  } finally {
    reading = false
  }
}

async function finish($: EngineInterface, s: HelperState): Promise<void> {
  if (s.phase === 'done' && s.counts !== null) $.ui.toast(countsText(s.counts) + notRead(s.not_read))
  if (s.phase === 'failed') $.ui.toast('The review stopped')
  // An open review page updates by itself; an app the review was started from goes to the finished review.
  if (showsReviewWhenDone && s.run_id !== null) await sendTo($, `reviews/${s.run_id}`)
  showsReviewWhenDone = false
  watchAny = false
}

/**
 * Runs one of the plugin's own skill commands as if the person had typed it. The engine refuses a
 * command run from inside `command.run` (it would wait on the turn that hook is holding), so it
 * goes out on the clock's next tick, once the command has answered.
 */
function runAfterCommand($: EngineInterface, command: string, args: string): void {
  $.clock.after(0, () => {
    $.command.run({ command, args }).catch(error => {
      $.ui.toast(`Could not start /${command}: ${error instanceof Error ? error.message : String(error)}`)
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

function failed(what: string, error: unknown): string {
  return `${what}: ${error instanceof Error ? error.message : String(error)}`
}

function changeChat($: EngineInterface, next: Partial<Chat>): void {
  chat = { ...chat, ...next }
  void pushState($)
}

/** Sends the page what to draw now: the creator's chat, and the view a command last named. */
async function pushState($: EngineInterface): Promise<void> {
  const p = app
  if (p === undefined) return
  try {
    await $.http.fetch(`${p.base}/mod/state`, {
      method: 'POST', headers: { 'X-Token': p.token, 'Content-Type': 'application/json' },
      body: JSON.stringify({ chat: chatOpen ? pageState(chat) : null, nav }), timeoutMs: 10_000,
    })
  } catch (error) {
    $.ui.log(failed('Foundry app', error), { to: 'debug' })
  }
}

/** The app's server: the one already running, or a new one, with its event loop. */
async function startApp($: EngineInterface): Promise<PageServer> {
  const running = app
  if (running !== undefined) {
    try {
      if ((await $.http.fetch(`${running.base}/api/ping`, { headers: { 'X-Token': running.token }, timeoutMs: 5000 })).ok) return running
    } catch {
      // gone: start another
    }
    void running.proc.return(undefined)
    app = undefined
  }
  const py = await locatePython($)
  const where = cwd === undefined ? [] : ['--cwd', cwd]
  // The session it is for: a server this session started before (a reload) gives up the app's address at once.
  const owner = await $.session.info().then(i => i.transcriptPath, () => '')
  const proc = $.process.spawn({ argv: [py.path, `${py.root}/scripts/page_server.py`, ...where, ...(owner === '' ? [] : ['--owner', owner])], env: py.env })
  let out = ''
  while (!out.includes('\n')) {
    const piece = await proc.next()
    if (piece.done === true) throw new Error("the app's server stopped before it started")
    if (piece.value.stream === 'stdout') out += piece.value.text
  }
  const info = JSON.parse(out.slice(0, out.indexOf('\n'))) as { port: number; token: string; url: string; fixed?: boolean }
  if (info.fixed === false) $.ui.toast(`Another session has the app at its usual address, so this one is at port ${info.port}`)
  const started: PageServer = { base: `http://127.0.0.1:${info.port}`, url: info.url, token: info.token, proc }
  app = started
  // The child lives as long as this loop: it ends when the server exits on its own (idle) or the module unloads.
  void (async () => {
    try {
      for await (const piece of proc) $.ui.log(`Foundry app: ${piece.text}`, { to: 'debug' })
    } catch {
      // ended
    }
    if (app === started) app = undefined
  })()
  await pushState($)
  void listen($, started)
  return started
}

/** Whether a page of the app has asked its server for anything lately: then it is open somewhere. */
/** Whether the app is open in a tab. Whether that tab is on screen, no page can tell: a background tab
    of the browser pane reports itself visible and draws frames like the front one. */
async function pageOpen($: EngineInterface, p: PageServer): Promise<boolean> {
  try {
    const got = await $.http.fetch(`${p.base}/mod/page`, { headers: { 'X-Token': p.token }, timeoutMs: 2000 })
    const seen = (JSON.parse(got.text) as { seen_ago: number | null }).seen_ago
    return seen !== null && seen < 5  // an open page checks in every 2 s; a closed pane says no goodbye
  } catch {
    return false
  }
}

/** Sends an open app to a view; does nothing when no app is running. */
async function sendTo($: EngineInterface, view: View): Promise<void> {
  if (app === undefined) return
  nav = { view, seq: nav.seq + 1 }
  await pushState($)
}

const VIEW_NAMES: Record<string, string> = {
  '': 'Home', implement: 'Implement', reviews: 'Reviews', create: 'Create', store: 'Store', settings: 'Settings',
}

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

/** An address that opens the page once: the one it started with is used up after its first opening. */
async function freshUrl($: EngineInterface, p: PageServer): Promise<string> {
  try {
    const got = await $.http.fetch(`${p.base}/api/link`, { headers: { 'X-Token': p.token }, timeoutMs: 5000 })
    const url = (JSON.parse(got.text) as { url?: unknown }).url
    if (got.ok && typeof url === 'string') return url
  } catch {
    // the address it started with
  }
  return p.url
}

/**
 * Shows a view of the app and brings it into sight. An app already open in a tab goes to the view by itself;
 * the mod then brings that tab forward, or opens the app in a new one, through the browser pane's own tools,
 * with no model call. Only where there is no browser pane does `/foundry:info open` do it, in one short
 * step in the conversation.
 */
async function showView($: EngineInterface, view: View): Promise<{ text: string; isTextDisplayOnly: true }> {
  const p = await startApp($)
  await sendTo($, view)
  const name = view === 'reviews/new' ? 'New Review' : view.startsWith('reviews/routines') ? 'Routines & Skills' : VIEW_NAMES[view.split('/')[0] ?? ''] ?? 'Foundry'
  // An open page moves to the view at once by itself; the pane's tools only bring it into sight.
  const open = await pageOpen($, p)
  const url = await freshUrl($, p)
  if (await openInPane($, `${url}#/${view}`, !open)) {
    return { text: `Foundry: ${open ? 'showing' : 'opened'} ${name}`, isTextDisplayOnly: true }
  }
  runAfterCommand($, 'foundry:info', `open ${url}#/${view}${open ? ' already-open' : ''}`)
  return { text: `Foundry: ${open ? 'showing' : 'opening'} ${name}`, isTextDisplayOnly: true }
}

/** Hears what the person does in the app for as long as its server runs. */
async function listen($: EngineInterface, p: PageServer): Promise<void> {
  let misses = 0
  while (app === p) {
    try {
      const got = await $.http.fetch(`${p.base}/mod/events?wait=20`, { headers: { 'X-Token': p.token }, timeoutMs: 30_000 })
      if (!got.ok) throw new Error(`status ${got.status}`)
      misses = 0
      const raw = JSON.parse(got.text) as { events?: Record<string, unknown>[] }
      for (const ev of raw.events ?? []) {
        if (ev['kind'] === 'review_started') followReview($, ev)
        else if (ev['kind'] === 'review_failed') $.ui.toast(`Foundry: ${String(ev['why'] ?? 'the review failed')}`)
        else if (ev['kind'] === 'new_chat') await startChatWith($, typeof ev['args'] === 'string' ? ev['args'] : '', attachOf(ev['attach']))
        else if (ev['kind'] === 'send_review') sendReview($, ev)
        else if (ev['kind'] === 'start_build') startBuild($, ev)
        else if (ev['kind'] === 'auto') {
          const toast = autoToast((ev['entry'] ?? {}) as AutoEntry)
          if (toast !== undefined) $.ui.toast(toast)
        } else if (ev['kind'] === 'inbox') {
          const toast = requestToast(Array.isArray(ev['new']) ? ev['new'] as NewRequest[] : [])
          if (toast !== undefined) $.ui.toast(toast)
          void refresh($)  // the status line's count
        }
      }
      if (!chatOpen) continue
      for (const ev of asEvents(raw)) {
        if (ev.kind === 'say') await sayWith($, ev.text, ev.attach)
        else if (ev.kind === 'pick') {
          const list = chat.checklist
          say($, list === null ? `Picked: ${ev.picked.join(', ') || 'none'}` : pickedAnswer({ ...list, picked: ev.picked.filter(x => list.options.some(o => o.label === x)) }))
        } else if (ev.kind === 'save') {
          await saveCreated($).catch(err => changeChat($, { busy: false, lines: [...chat.lines, { who: 'note', text: failed('Not saved', err) }] }))
        } else if (ev.kind === 'saved') {
          if (chat.proposal?.post !== undefined) savedCreated($, chat.proposal.text ?? 'Saved.')
        } else if (ev.kind === 'talk') changeChat($, { proposal: null })
        else if (ev.kind === 'close') changeChat($, { closed: true, proposal: null, choices: null, checklist: null })
      }
    } catch (error) {
      if (++misses >= 3) {
        $.ui.log(failed('Foundry app went away', error), { to: 'debug' })
        if (app === p) app = undefined
        return
      }
    }
  }
}

/**
 * Generate report or Post in the app: `/foundry:run send` writes the comments Claude owes and generates the
 * report, or shows the latest report's draft and posts it only after you say yes there.
 */
function sendReview($: EngineInterface, ev: Record<string, unknown>): void {
  const args = sendArgs(ev)
  if (args === null) return
  $.ui.toast(args.endsWith(' report')
    ? 'Foundry: Claude is writing your comments in the conversation, then generates the report'
    : 'Foundry: your review is in the conversation; it shows the draft before anything is posted')
  runAfterCommand($, 'foundry:run', `send ${args}`)
}

/** New implementation in the app: an implementation runs in this session, as `/foundry:run implement …` typed here does. */
function startBuild($: EngineInterface, ev: Record<string, unknown>): void {
  const args = ev['args']
  if (typeof args !== 'string' || !(args.startsWith('implement ') || args.startsWith('build ')) || /[\r\n]/.test(args)) return
  $.ui.toast('Foundry: starting your implementation in the conversation')
  runAfterCommand($, 'foundry:run', args)
}

/** A review the app's server started on Orchestra's engine: follow it, and go to it when it finishes. */
function followReview($: EngineInterface, ev: Record<string, unknown>): void {
  showsReviewWhenDone = true
  // A review of another repository (or of a clone) is not this folder's: follow the newest review anywhere.
  watchAny = ev['elsewhere'] === true
  startPolling($)
}

/** Answers one of the creator's tools; ask_choice and propose_draft only change what the pane shows. */
async function answerTool($: EngineInterface, name: string, input: Record<string, unknown>, gen: number): Promise<{ result: string; isError: boolean }> {
  const toolResult = (result: string, isError = false) => ({ result, isError })
  try {
    if (name === 'list_existing') {
      const got = await runHelper<{ existing: unknown }>($, ['create', 'existing', '--kind', String(input['kind'] ?? '')])
      return toolResult(JSON.stringify(got.existing))
    }
    if (name === 'read_skill') {
      const shown = await runHelper<{ text: string }>($, ['create', 'show-skill', '--name', String(input['name'] ?? '')])
      return toolResult(shown.text)
    }
    if (name === 'check_draft' || name === 'propose_draft') {
      const args = ['create', 'check', '--kind', String(input['kind'] ?? ''), '--draft', JSON.stringify(input['draft'] ?? {})]
      const checked = await runHelper<Proposal & { problems: string[] }>($, args)
      if (checked.problems.length > 0) return toolResult(`Problems:\n- ${checked.problems.join('\n- ')}`, name === 'propose_draft')
      if (name === 'check_draft') return toolResult('No problems.')
      if (gen === chatGen) changeChat($, { proposal: checked, choices: null, checklist: null })
      return toolResult('Shown to the user with Save, Keep talking and Cancel. Their answer comes as their next message.')
    }
    if (name === 'pick_many') {
      const list = checklistOf(input)
      if (list === null) return toolResult('pick_many needs a question and at least one option.', true)
      if (gen === chatGen) changeChat($, { checklist: list, choices: null })
      return toolResult('Shown to the user as checkboxes. Their picks come as their next message.')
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
    const { kinds } = await runHelper<{ kinds: Kind[] }>($, ['create', 'kinds'])
    const system = systemPrompt(kinds)
    for (let step = 0; step < CREATE_STEPS; step++) {
      const reply = await $.model.complete({ model: chatModel, system, prompt: renderPrompt(chat.turns), tools: TOOLS, maxTokens: 4000 })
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
      if (calls.some(c => waitsForPerson(c.name)) && (chat.choices !== null || chat.checklist !== null || chat.proposal !== null)) return
    }
    changeChat($, { lines: [...chat.lines, { who: 'note', text: 'The creator paused. Type to carry on.' }] })
  } catch (error) {
    $.ui.log(failed('Foundry creator', error), { to: 'debug' })
    if (gen === chatGen) changeChat($, { lines: [...chat.lines, { who: 'note', text: failed('The creator stopped', error) }] })
  } finally {
    if (gen === chatGen) changeChat($, { busy: false })
  }
}

/** Reads what was attached to one message into the block the creator gets; null, with a note in the
 *  pane, when it can't be read. */
async function readAttached($: EngineInterface, attach: readonly string[]): Promise<string | null> {
  try {
    return attachedBlock(await runHelper<Attached>($, ['attach', 'read', '--items', JSON.stringify(attach)]))
  } catch (error) {
    changeChat($, { lines: [...chat.lines, { who: 'note', text: failed('Couldn’t read what you attached, so nothing was sent', error) }] })
    return null
  }
}

/** Your message with the folders and files attached to it: they go with this message only. */
async function sayWith($: EngineInterface, text: string, attach: readonly string[]): Promise<void> {
  if (attach.length === 0) { say($, text); return }
  if (text.trim() === '' || chat.busy || chat.saved || chat.closed) return
  changeChat($, { busy: true })
  const block = await readAttached($, attach)
  changeChat($, { busy: false })
  if (block !== null) say($, text, { block, names: attachedNames(attach) })
}

/** The person's words (typed, or a button's answer) go to the creator with what it is owed. */
function say($: EngineInterface, text: string, attached?: { block: string; names: string[] }): void {
  const words = text.trim()
  if (words === '' || chat.busy || chat.saved || chat.closed) return
  changeChat($, {
    turns: [...chat.turns, { kind: 'you', text: attached === undefined ? words : `${words}\n\n${attached.block}` }],
    lines: [...chat.lines, attached === undefined ? { who: 'you', text: words } : { who: 'you', text: words, attached: attached.names }],
    choices: null, checklist: null, proposal: null,
  })
  void creatorTurn($)
}

/** A new chat started from the page, with anything attached to its first message. */
async function startChatWith($: EngineInterface, args: string, attach: readonly string[]): Promise<void> {
  if (attach.length === 0 || args.trim() === '') { startChat($, args); return }
  const block = await readAttached($, attach)
  if (block !== null) startChat($, args, { block, names: attachedNames(attach) })
}

/** Starts a new creator chat in the app's Create view. */
function startChat($: EngineInterface, args: string, attached?: { block: string; names: string[] }): void {
  chatGen++
  const start = args.trim() === '' ? 'Hi.' : `I want to create: ${args.trim()}`
  chat = attached === undefined
    ? { ...newChat(), turns: [{ kind: 'you', text: start }] }
    : { ...newChat(), turns: [{ kind: 'you', text: `${start}\n\n${attached.block}` }], lines: [{ who: 'you', text: args.trim(), attached: attached.names }] }
  chatOpen = true
  void pushState($)
  // The first reply comes after whatever started the chat has returned.
  $.clock.after(0, () => void creatorTurn($))
}

async function saveCreated($: EngineInterface): Promise<void> {
  const d = chat.proposal
  if (d === null || d.post !== undefined) return // a kind with post is saved by the page itself
  const saved = await runHelper<{ text: string }>($, ['create', 'save', '--kind', d.kind, '--draft', JSON.stringify(d.draft)])
  savedCreated($, saved.text)
}

function savedCreated($: EngineInterface, text: string): void {
  changeChat($, { saved: true, see: chat.proposal?.see ?? null, proposal: null, choices: null, checklist: null, savedText: text })
  $.ui.toast('Saved')
}

/** The app failed to start: says why, for the command's reply. */
function noApp($: EngineInterface, error: unknown): { text: string } {
  $.ui.log(failed('Foundry app', error), { to: 'debug' })
  return { text: `Foundry could not start its web app (${error instanceof Error ? error.message : String(error)}). \`claude --debug\` says more; /foundry:run self still starts a review.` }
}

/** A review was just asked for: an open app follows it on Reviews, under Running now, and opens it when it ends. */
async function watchReview($: EngineInterface): Promise<void> {
  startPolling($)
  showsReviewWhenDone = app !== undefined
  await sendTo($, 'reviews')
}

/** Opens a new creator chat in the app when there is something to say or none is open. */
async function openCreate($: EngineInterface, what: string): Promise<{ text: string; isTextDisplayOnly: true }> {
  await startApp($)
  if (what.trim() !== '' || !chatOpen) startChat($, what)
  return await showView($, 'create')
}

/** The app view an old or `/foundry:run` word names; undefined when the words are not about the app. */
function viewOf(parsed: ReturnType<typeof parseArgs>): View | undefined {
  if (parsed.setup === true) return 'reviews/new'
  if (parsed.pane === true) return 'reviews/latest'
  if (parsed.routines !== undefined) return routinesView(parsed.routines)
  if (parsed.settings === true) return 'settings'
  if (parsed.store === true) return 'store'
  return undefined
}

/**
 * A typed old name, once its hook has returned: the app where the old command opened it, else the new command.
 */
async function runOld($: EngineInterface, typed: Typed): Promise<void> {
  const { name, args } = typed
  const parsed = name === '' || name === 'review' ? parseArgs(args) : undefined
  const view = name === '' && args.trim() === '' ? '' : name === 'settings' ? 'settings' : name === 'store' ? 'store'
    : name === 'routines' ? routinesView(args) : parsed === undefined ? undefined : viewOf(parsed)
  try {
    if (view !== undefined) {
      const shown = await showView($, view)
      return $.ui.toast(shown.text)
    }
    if (parsed?.create !== undefined || name === 'create') {
      await openCreate($, parsed?.create ?? args)
      return
    }
  } catch (error) {
    $.ui.log(failed('Foundry app', error), { to: 'debug' })
  }
  if (parsed !== undefined && parsed.errors.length > 0) return $.ui.toast(`Foundry: ${parsed.errors.join('; ')}`)
  if (parsed?.mode === 'peer' && parsed.target === undefined) return $.ui.toast(NAME_TARGET)
  if (parsed?.mode !== undefined) await watchReview($)
  const now = renamed(name, parsed?.mode === undefined ? args : toReviewArgs(parsed))
  await $.command.run({ command: now.command, args: now.args })
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    cwd = e.cwd
    startPolling($)
    return started
  })

  // The Foundry button above the prompt: a press opens the app's home page, as `/foundry:info open` does,
  // with no model call. It shows how many review requests wait for you. buttonRow puts it in one row with the
  // buttons of other plugins that use the same file (Ink/mod/buttonRow.tsx).
  on('ui.render', { plugin: 'foundry', component: 'openButton' }, ($, e) => {
    const { Button } = $.ui.resolve(e)
    return (
      <Button key={`claude-dlc-button-foundry-${e.requestId}`} label={buttonLabel(last?.waiting ?? 0)} onPress={() => {
        showView($, '').catch(error => $.ui.toast(failed('Could not open the app', error)))
      }} />
    )
  })
  buttonRow(on)

  // The old names (src/oldnames.ts): none exists any more, so each is heard as the line typed. The line is
  // dropped (the drop's words are what the person reads), and what it now is runs just after.
  on('prompt.submit', async ($, e, next) => {
    const typed = typedOld(typedLine(e) ?? '')
    if (typed === undefined) return next(e)
    $.clock.after(50, () => {
      runOld($, typed).catch(error => $.ui.toast(failed('Could not run the new command', error)))
    })
    return { drop: notice(typed) }
  })

  // /foundry:run: a review is followed by the app from here; every word, building included, is the skill's to route.
  on('command.run', { command: 'foundry:run' }, async ($, e, next) => {
    if (!typedByPerson(e.origin)) return next(e)
    const parsed = parseArgs(e.args)
    try {
      const view = viewOf(parsed)
      if (view !== undefined) return await showView($, view)
      if (parsed.create !== undefined) return await openCreate($, parsed.create)
      if (parsed.mode !== undefined) {
        if (parsed.errors.length > 0) return { text: `Foundry: ${parsed.errors.join('; ')}` }
        if (parsed.mode === 'peer' && parsed.target === undefined) return { text: NAME_TARGET }
        await watchReview($)
      }
    } catch (error) {
      $.ui.log(failed('Foundry app', error), { to: 'debug' })
    }
    return next(e)
  }).catch(() => ({ text: 'Foundry stopped before it answered; `claude --debug` says why.' }))

  // The commands open their views of the app; each skill runs only when the app cannot start, and then does
  // its job in the conversation instead. A skill the mod itself starts is left to run.
  on('command.run', { command: 'foundry:routines' }, async ($, e, next) => {
    if (!typedByPerson(e.origin)) return next(e)
    try {
      return await showView($, routinesView(e.args))
    } catch (error) {
      $.ui.log(failed('Foundry app', error), { to: 'debug' })
      return next(e)
    }
  })
  // /foundry:info answers in the conversation, with no model call; without the mod, its skill prints the same
  // through counsel.py.
  on('command.run', { command: 'foundry:info' }, async ($, e, next) => {
    if (!typedByPerson(e.origin)) return next(e)
    const [word = '', ...rest] = e.args.trim().split(/\s+/)
    try {
      if (word === 'routines' || word === 'skills') return await showView($, routinesView(rest.join(' ')))
      if (word === 'open' && rest.length === 0) return await showView($, '')
      if (word !== '') return next(e)
      const p = await startApp($)
      const py = await locatePython($)
      const ran = await $.process.run([py.path, `${py.root}/scripts/counsel.py`, 'info', '--desktop', await freshUrl($, p)], { env: py.env, timeoutMs: 15_000 })
      if (ran.exitCode !== 0) return next(e)
      return { text: ran.stdout.trim() }
    } catch (error) {
      $.ui.log(failed('Foundry info', error), { to: 'debug' })
      return next(e)
    }
  })
  // `/foundry:create` with no arguments asks first (the skill); with words, the app's creator, settings or Store.
  on('command.run', { command: 'foundry:create' }, async ($, e, next) => {
    const what = e.args.trim()
    if (!typedByPerson(e.origin) || what === '') return next(e)
    try {
      if (what === 'settings' || what === 'store') return await showView($, what)
      return await openCreate($, what)
    } catch (error) {
      $.ui.log(failed('Foundry app', error), { to: 'debug' })
      return next(e)
    }
  })
}
