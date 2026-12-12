import { expect, mock, test } from 'claude-code/testing'

import { parseArgs } from '../../src/args'
import {
  SYSTEM, TOOLS, asDraft, choiceOf, draftLines, renderPrompt, textOf, toolCalls, waitsForPerson,
} from '../../src/creator'

test('/cr create passes what to create along', () => {
  expect(parseArgs('create').create).toBe('')
  expect(parseArgs('create a routine for releases').create).toBe('a routine for releases')
})

test("the creator asks first about existing, new or mixed skills for a routine", () => {
  expect(SYSTEM).toContain('"Existing skills", "Brand new skills", or "A mix"')
  expect(TOOLS.map(t => t.name)).toEqual(['list_skills', 'read_skill', 'ask_choice', 'check_draft', 'propose_draft'])
})

test('reply blocks are read into text and tool calls', () => {
  const content = [
    { type: 'text', text: 'Which one?' },
    { type: 'tool_use', id: 't1', name: 'ask_choice', input: { question: 'Make what?', options: ['New review skill', 'New routine'] } },
  ]
  expect(textOf(content)).toBe('Which one?')
  expect(toolCalls(content)).toEqual([{ id: 't1', name: 'ask_choice', input: { question: 'Make what?', options: ['New review skill', 'New routine'] } }])
  expect(waitsForPerson('ask_choice')).toBe(true)
  expect(waitsForPerson('list_skills')).toBe(false)
  expect(choiceOf({ question: 'q', options: ['only one'] })).toBe(null)
})

test('each call carries the whole side chat, tool results included', () => {
  const prompt = renderPrompt([
    { kind: 'you', text: 'Hi.' },
    { kind: 'tool', name: 'ask_choice', input: { question: 'Make what?', options: ['New review skill', 'New routine'] }, result: 'Shown to the user as buttons.', isError: false },
    { kind: 'you', text: 'New routine' },
    { kind: 'tool', name: 'propose_draft', input: {}, result: 'Problems: no name', isError: true },
  ])
  expect(prompt).toContain('USER: Hi.')
  expect(prompt).toContain('CREATOR called ask_choice({"question":"Make what?","options":["New review skill","New routine"]}) → Shown to the user as buttons.')
  expect(prompt).toContain('USER: New routine')
  expect(prompt).toContain('→ ERROR: Problems: no name')
  expect(prompt.indexOf('USER: Hi.')).toBeLessThan(prompt.indexOf('USER: New routine'))
})

test('a draft reads back as a short card', () => {
  const d = asDraft({
    skills: [{ name: 'api-contracts', applies: 'HTTP handlers', levels: { critical: 'a', medium: 'b', low: 'c' } }],
    routine: { name: 'api-release', title: 'API release', skills: ['security', 'api-contracts'], hunter: false, min_level: 'medium', notes: 'n' },
  })
  expect(draftLines(d)).toEqual([
    'Routine "api-release": API release', '  skills: security, api-contracts', '  every skill always runs · minimum level: medium', '  notes: n',
    'New skill "api-contracts": HTTP handlers', '  Critical: a', '  Medium: b', '  Low: c',
  ])
  expect(asDraft('nonsense')).toEqual({ skills: [], routine: null })
})

test('/counsel-review:create opens its own pane and starts the side chat there, not in the main conversation', async ($, on) => {
  const clock = mock.clock(on)
  const calls: any[] = []
  const opened: string[] = []
  const logged: string[] = []
  on('ui.log', (_: unknown, e: any) => { logged.push(String(e.text ?? JSON.stringify(e))); return { value: undefined } })
  on('ui.status', () => ({ value: undefined }))
  on('ui.invalidate', () => ({ value: undefined }))
  on('command.register', () => ({ value: { command: 'counsel-review' } }))
  on('session.start', (_: unknown, e: any) => ({ cwd: e.cwd }))
  on('ui.open', (_: unknown, e: any) => {
    opened.push(e.id)
    return { value: { isPlaced: true } }
  })
  on('session.model', () => ({ value: 'claude-opus-5-5' }))
  on('model.complete', (_: unknown, e: any) => {
    calls.push(e)
    return { value: { isAnswered: true, text: '', content: [{ type: 'tool_use', id: 't1', name: 'ask_choice', input: { question: 'Make what?', options: ['New review skill', 'New routine'] } }], usage: { input_tokens: 1, output_tokens: 1, cache_read_input_tokens: 0, cache_creation_input_tokens: 0 } } }
  })
  let skillRan = false
  on('command.run', { command: 'counsel-review:create' }, () => {
    skillRan = true
    return {}
  })
  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
  const ran = await $.command.run({ command: 'counsel-review:create', args: 'a routine', origin: { kind: 'composer' }, presentation: { isFullscreen: false, columns: 100 } })
  expect(ran.text).toBe('counsel-review create opened in its own pane.')
  expect(skillRan).toBe(false)
  expect(opened).toEqual(['counsel-review-create'])
  await clock.advance(1)
  expect(logged.filter(l => l.includes('creator'))).toEqual([])
  expect(calls.length).toBe(1)
  expect(calls[0].model).toBe('claude-opus-5-5')
  expect(calls[0].system).toBe(SYSTEM)
  expect(calls[0].prompt).toContain('USER: I want to create: a routine')
  expect(calls[0].tools.map((t: any) => t.name)).toContain('ask_choice')
})
