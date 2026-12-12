// The /counsel-review:create side chat: its instructions, its tools, and what the pane shows.
// Pure: no `$`. The mod runs the conversation with $.model.complete and answers the tools.

export type Block = { type: string; [field: string]: unknown }

/** One step of the side chat as the creator sees it again on its next call. */
export type Turn =
  | { kind: 'you'; text: string }
  | { kind: 'creator'; text: string }
  | { kind: 'tool'; name: string; input: Record<string, unknown>; result: string; isError: boolean }

export type Line = { who: 'you' | 'creator' | 'note'; text: string }

export type Draft = { skills: Record<string, unknown>[]; routine: Record<string, unknown> | null }

export type Chat = {
  turns: Turn[]
  lines: Line[]
  /** A question with fixed answers, drawn as buttons. */
  choices: { question: string; options: string[] } | null
  /** A draft that checked out, waiting for Save. */
  proposal: Draft | null
  busy: boolean
  saved: boolean
}

export function newChat(): Chat {
  return { turns: [], lines: [], choices: null, proposal: null, busy: false, saved: false }
}

export const SYSTEM = `You are counsel-review's creator, in a small chat pane beside the user's main Claude Code conversation. You help the user create ONE of: a new review skill, or a new routine. counsel-review reviews code changes; a review skill is one concern a reviewer agent investigates (security, bugs, ...); a routine picks which skills a review runs and how.

Talk plainly and briefly: one question at a time, a few sentences at most. Whenever a question has fixed answers, call ask_choice with them instead of listing them in text; the user can still type something else.

1. If the user has not said, ask_choice: "New review skill" or "New routine".
2. New skill: ask what it should look for, and what makes a finding Critical, Medium or Low for it. Call read_skill("bugs") once to see the shape. Then build the skill: name (lowercase letters, digits, dashes), title, applies (one line: which changes it is for), summary (one or two sentences), investigate (concrete steps, one line each), levels {critical, medium, low} (one line each), not_a_finding (lines), example (one finding: level, title, file, start_line, end_line, blurb, optional fix, confidence).
3. New routine: FIRST ask_choice whether it should use "Existing skills", "Brand new skills", or "A mix". For existing or a mix, call list_skills and let the user pick (ask_choice with the names plus "All skills" where it fits, or let them type several). For new or a mix, build each new skill as in step 2, one at a time. Then ask_choice whether the hunter chooses among the skills for each change ("Hunter chooses") or all of them always run ("Always run all"); ask_choice the minimum level to report ("low", "medium", "critical"); ask for notes for the reviewers (optional) and a name.
4. When everything is known, call check_draft with the draft and fix every problem (ask the user where only they can answer). Then call propose_draft with the same draft: the pane shows it with Save, Keep talking and Cancel. Saving is the user's button, never yours. If they keep talking, change the draft and propose again.

The draft: {"skills": [new skills], "routine": null or {"name", "title", "skills": [names] or "all", "hunter": true|false, "min_level", "notes"}}. For a new skill alone, routine is null. A routine's skills may name existing skills and skills new in the same draft. Never reuse a name that is taken: pick another with the user.`

export const TOOLS = [
  {
    name: 'list_skills',
    description: "Every review skill there is: name, what changes it applies to, built-in or the user's own, on or off.",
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
    'You are CREATOR. Take your next step: say something to the user, call a tool, or both. If your last tool call was ask_choice or propose_draft and the user has not answered it yet, do not repeat it.',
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
  return name === 'ask_choice' || name === 'propose_draft'
}

export function choiceOf(input: Record<string, unknown>): { question: string; options: string[] } | null {
  const options = Array.isArray(input['options']) ? input['options'].filter((o): o is string => typeof o === 'string' && o !== '') : []
  return options.length >= 2 ? { question: str(input['question']), options: options.slice(0, 8) } : null
}
