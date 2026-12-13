// The /counsel-review:create chat: its instructions, its tools, and what the web page shows.
// Pure: no `$`. The mod runs the conversation with $.model.complete and answers the tools.

export type Block = { type: string; [field: string]: unknown }

/** One step of the side chat as the creator sees it again on its next call. */
export type Turn =
  | { kind: 'you'; text: string }
  | { kind: 'creator'; text: string }
  | { kind: 'tool'; name: string; input: Record<string, unknown>; result: string; isError: boolean }

export type Line = { who: 'you' | 'creator' | 'note'; text: string }

export type Checklist = { question: string; options: { label: string; detail: string }[]; picked: string[] }

export type Draft = { skills: Record<string, unknown>[]; routine: Record<string, unknown> | null }

export type Chat = {
  turns: Turn[]
  lines: Line[]
  /** A question with fixed answers, drawn as buttons. */
  choices: { question: string; options: string[] } | null
  /** A pick-several question, drawn as checkboxes, with what is ticked so far. */
  checklist: Checklist | null
  /** A draft that checked out, waiting for Save. */
  proposal: Draft | null
  busy: boolean
  saved: boolean
  /** What Save wrote and how to use it, shown in the page's closing banner. */
  savedText: string
  /** Cancelled from the page: nothing was saved. */
  closed: boolean
}

/** What the web page draws: the chat, with the draft as readable lines. */
export type PageState = {
  lines: Line[]
  choices: Chat['choices']
  checklist: { question: string; options: { label: string; detail: string }[] } | null
  proposal: { lines: string[] } | null
  busy: boolean
  saved: boolean
  savedText: string
  closed: boolean
}

export function pageState(c: Chat): PageState {
  return {
    lines: c.lines,
    choices: c.choices,
    checklist: c.checklist === null ? null : { question: c.checklist.question, options: c.checklist.options },
    proposal: c.proposal === null ? null : { lines: draftLines(c.proposal) },
    busy: c.busy,
    saved: c.saved,
    savedText: c.savedText,
    closed: c.closed,
  }
}

/** One thing the person did on the page, as the server queued it. */
export type PageEvent =
  | { kind: 'say'; text: string }
  | { kind: 'pick'; picked: string[] }
  | { kind: 'save' }
  | { kind: 'talk' }
  | { kind: 'close' }

export function asEvents(v: unknown): PageEvent[] {
  const list = typeof v === 'object' && v !== null && Array.isArray((v as Record<string, unknown>)['events'])
    ? ((v as Record<string, unknown>)['events'] as unknown[]) : []
  const out: PageEvent[] = []
  for (const e of list) {
    if (typeof e !== 'object' || e === null) continue
    const r = e as Record<string, unknown>
    if (r['kind'] === 'say' && typeof r['text'] === 'string') out.push({ kind: 'say', text: r['text'] })
    else if (r['kind'] === 'pick' && Array.isArray(r['picked'])) out.push({ kind: 'pick', picked: r['picked'].filter((x): x is string => typeof x === 'string') })
    else if (r['kind'] === 'save' || r['kind'] === 'talk' || r['kind'] === 'close') out.push({ kind: r['kind'] })
  }
  return out
}

export function newChat(): Chat {
  return { turns: [], lines: [], choices: null, checklist: null, proposal: null, busy: false, saved: false, savedText: '', closed: false }
}

export const SYSTEM = `You are counsel-review's creator, in a chat on a small local web page, separate from the user's main Claude Code conversation. You help the user create ONE of: a new review skill, or a new routine. counsel-review reviews code changes; a review skill is one concern a reviewer agent investigates (security, bugs, ...); a routine picks which skills a review runs and how.

Talk plainly and briefly: one question at a time, a few sentences at most. Never list choices in your text. A question with one answer from a fixed set is ask_choice (buttons on the page). A question where the user picks several from a list is pick_many (checkboxes, any number of items); the user can still type something else.

1. If the user has not said, ask_choice: "New review skill" or "New routine".
2. New skill: ask what it should look for, and what makes a finding Critical, Medium or Low for it. Call read_skill("bugs") once to see the shape. Then build the skill: name (lowercase letters, digits, dashes), title, applies (one line: which changes it is for), summary (one or two sentences), investigate (concrete steps, one line each), levels {critical, medium, low} (one line each), not_a_finding (lines), example (one finding: level, title, file, start_line, end_line, blurb, optional fix, confidence).
3. New routine: FIRST ask_choice whether it should use "Existing skills", "Brand new skills", or "A mix". For existing or a mix, call list_skills, then pick_many with every skill as an option (label: its name, detail: what it applies to). The answer lists the ticked names; "all of them" means use "all". For new or a mix, build each new skill as in step 2, one at a time. Then ask_choice whether the hunter chooses among the skills for each change ("Hunter chooses") or all of them always run ("Always run all"); ask_choice the minimum level to report ("low", "medium", "critical"); ask for notes for the reviewers (optional) and a name.
4. When everything is known, call check_draft with the draft and fix every problem (ask the user where only they can answer). Then call propose_draft with the same draft: the pane shows it with Save, Keep talking and Cancel. Saving is the user's button, never yours. If they keep talking, change the draft and propose again.

The draft: {"skills": [new skills], "routine": null or {"name", "title", "skills": [names] or "all", "hunter": true|false, "min_level", "notes"}}. For a new skill alone, routine is null. A routine's skills may name existing skills and skills new in the same draft. Never reuse a name that is taken: pick another with the user.`

export const TOOLS = [
  {
    name: 'list_skills',
    description: "Every review skill there is: name, what changes it applies to, from the store or the user's own, on or off.",
    inputSchema: { type: 'object', properties: {} },
  },
  {
    name: 'read_skill',
    description: 'The full text of one review skill, to use as the model for a new one.',
    inputSchema: { type: 'object', properties: { name: { type: 'string' } }, required: ['name'] },
  },
  {
    name: 'ask_choice',
    description: 'Ask the user a question with fixed answers, shown as buttons. Their answer arrives as their next message; say nothing after calling it.',
    inputSchema: {
      type: 'object',
      properties: { question: { type: 'string' }, options: { type: 'array', items: { type: 'string' }, minItems: 2, maxItems: 8 } },
      required: ['question', 'options'],
    },
  },
  {
    name: 'pick_many',
    description: 'Ask the user to pick any number of items from a list, shown as checkboxes with All, None and Done. Their picks arrive as their next message; say nothing after calling it.',
    inputSchema: {
      type: 'object',
      properties: {
        question: { type: 'string' },
        options: {
          type: 'array',
          minItems: 1,
          maxItems: 40,
          items: { type: 'object', properties: { label: { type: 'string' }, detail: { type: 'string' } }, required: ['label'] },
        },
      },
      required: ['question', 'options'],
    },
  },
  {
    name: 'check_draft',
    description: 'Check a draft; returns every problem, or none.',
    inputSchema: { type: 'object', properties: { draft: { type: 'object' } }, required: ['draft'] },
  },
  {
    name: 'propose_draft',
    description: 'Show the finished, checked draft to the user with Save, Keep talking and Cancel. Wait for them after calling it.',
    inputSchema: { type: 'object', properties: { draft: { type: 'object' } }, required: ['draft'] },
  },
] as const

export type ToolCall = { id: string; name: string; input: Record<string, unknown> }

export function textOf(content: readonly Block[]): string {
  return content.filter(b => b.type === 'text' && typeof b['text'] === 'string').map(b => b['text'] as string).join('\n').trim()
}

export function toolCalls(content: readonly Block[]): ToolCall[] {
  return content
    .filter(b => b.type === 'tool_use' && typeof b['id'] === 'string' && typeof b['name'] === 'string')
    .map(b => ({ id: b['id'] as string, name: b['name'] as string, input: (b['input'] ?? {}) as Record<string, unknown> }))
}

/**
 * The whole side chat as one prompt: each call sends the transcript so far, the tool calls and their
 * results included, and asks for the creator's next step.
 */
export function renderPrompt(turns: readonly Turn[]): string {
  const lines = turns.map(t =>
    t.kind === 'you' ? `USER: ${t.text}`
      : t.kind === 'creator' ? `CREATOR: ${t.text}`
        : `CREATOR called ${t.name}(${JSON.stringify(t.input)}) → ${t.isError ? 'ERROR: ' : ''}${t.result}`,
  )
  return [
    'The side chat so far:',
    '<transcript>',
    ...lines,
    '</transcript>',
    '',
    'You are CREATOR. Take your next step: say something to the user, call a tool, or both. If your last tool call was ask_choice, pick_many or propose_draft and the user has not answered it yet, do not repeat it.',
  ].join('\n')
}

/** Reads a draft the model sent; anything else becomes the empty draft, which check_draft refuses. */
export function asDraft(v: unknown): Draft {
  const d = (typeof v === 'object' && v !== null ? v : {}) as Record<string, unknown>
  const skills = Array.isArray(d['skills']) ? (d['skills'] as Record<string, unknown>[]) : []
  const routine = typeof d['routine'] === 'object' && d['routine'] !== null ? (d['routine'] as Record<string, unknown>) : null
  return { skills, routine }
}

function str(v: unknown): string {
  return typeof v === 'string' ? v : ''
}

/** The draft in a few readable lines for the pane's card. */
export function draftLines(d: Draft): string[] {
  const out: string[] = []
  const r = d.routine
  if (r !== null) {
    const skills = r['skills'] === 'all' ? 'all skills' : Array.isArray(r['skills']) ? (r['skills'] as string[]).join(', ') : ''
    out.push(`Routine "${str(r['name'])}"${str(r['title']) && str(r['title']) !== str(r['name']) ? `: ${str(r['title'])}` : ''}`)
    out.push(`  skills: ${skills}`)
    out.push(`  ${r['hunter'] === true ? 'the hunter chooses for each change' : 'every skill always runs'} · minimum level: ${str(r['min_level'])}`)
    if (str(r['notes'])) out.push(`  notes: ${str(r['notes'])}`)
  }
  for (const s of d.skills) {
    const levels = (typeof s['levels'] === 'object' && s['levels'] !== null ? s['levels'] : {}) as Record<string, unknown>
    out.push(`New skill "${str(s['name'])}": ${str(s['applies'])}`)
    out.push(`  Critical: ${str(levels['critical'])}`)
    out.push(`  Medium: ${str(levels['medium'])}`)
    out.push(`  Low: ${str(levels['low'])}`)
  }
  return out
}

/** Whether the creator must now wait for the person: ask_choice, or a proposal that was shown. */
export function waitsForPerson(name: string): boolean {
  return name === 'ask_choice' || name === 'pick_many' || name === 'propose_draft'
}

export function checklistOf(input: Record<string, unknown>): Checklist | null {
  const raw = Array.isArray(input['options']) ? input['options'] : []
  const options: { label: string; detail: string }[] = []
  for (const o of raw) {
    const label = typeof o === 'string' ? o : typeof o === 'object' && o !== null ? str((o as Record<string, unknown>)['label']) : ''
    const detail = typeof o === 'object' && o !== null ? str((o as Record<string, unknown>)['detail']) : ''
    if (label !== '' && !options.some(x => x.label === label)) options.push({ label, detail })
  }
  return options.length > 0 ? { question: str(input['question']), options: options.slice(0, 40), picked: [] } : null
}

/** Ticks or unticks one item, keeping the list's own order. */
export function toggle(list: Checklist, label: string): Checklist {
  const on = new Set(list.picked)
  if (on.has(label)) on.delete(label)
  else on.add(label)
  return { ...list, picked: list.options.map(o => o.label).filter(l => on.has(l)) }
}

export function pickAll(list: Checklist, all: boolean): Checklist {
  return { ...list, picked: all ? list.options.map(o => o.label) : [] }
}

/** What Done sends as the person's answer. */
export function pickedAnswer(list: Checklist): string {
  if (list.picked.length === 0) return 'None of them.'
  if (list.picked.length === list.options.length && list.options.length > 1) return `All of them: ${list.picked.join(', ')}`
  return `Picked: ${list.picked.join(', ')}`
}

export function choiceOf(input: Record<string, unknown>): { question: string; options: string[] } | null {
  const options = Array.isArray(input['options']) ? input['options'].filter((o): o is string => typeof o === 'string' && o !== '') : []
  return options.length >= 2 ? { question: str(input['question']), options: options.slice(0, 8) } : null
}
