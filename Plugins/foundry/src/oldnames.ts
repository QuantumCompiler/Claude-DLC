/**
 * Counsel Review's old command names, answered for two releases after the plugin became Foundry (0.15.0).
 * `/counsel-review`, `/cr` and `/counsel-review:<name>` no longer exist, so they are heard in `prompt.submit` as
 * the line typed. One table, pure data and functions; hooks/register.tsx answers with it.
 *
 * REMOVE THIS FILE (and its hook and test) in the third release after 0.15.0.
 */

/** What a typed old line asks for: the words after it, and the old sub-name ('' for the bare command). */
export type Typed = { name: string; args: string; typed: string }

const NAMES = ['', 'review', 'create', 'info', 'routines', 'settings', 'store', 'open', 'send']

export function typedOld(line: string): Typed | undefined {
  const m = /^\s*\/(counsel-review(?::([a-z-]+))?|cr)(?:\s+([\s\S]*?))?\s*$/.exec(line)
  if (m === null) return undefined
  const name = m[2] ?? ''
  return NAMES.includes(name) ? { name, args: m[3] ?? '', typed: `/${m[1]}` } : undefined
}

/** The visible command that does the old sub-name's job, and its arguments. */
export function renamed(name: string, args: string): { command: string; args: string } {
  const [verb, words] = ({
    '': ['run', ''], review: ['run', ''], send: ['run', 'send'], create: ['create', ''],
    settings: ['create', 'settings'], store: ['create', 'store'], info: ['info', ''],
    routines: ['info', 'routines'], open: ['info', 'open'],
  } as Record<string, [string, string]>)[name] as [string, string]
  return { command: `foundry:${verb}`, args: [words, args.trim()].filter(w => w !== '').join(' ') }
}

/** The one line that says the new name. */
export function notice(t: Typed): string {
  const now = renamed(t.name, '')
  const bare = t.name === '' && t.args.trim() === ''
  const say = bare ? '/foundry:info open' : `/${now.command} ${now.args}`.trim()
  return `${t.typed} is now ${say} (Counsel Review is part of Foundry).`
}

/** True when a command was typed or sent by the person: false for a plugin's own call, which is not answered again. */
export function typedByPerson(origin: unknown): boolean {
  const kind = origin !== null && typeof origin === 'object' ? (origin as { kind?: unknown }).kind : undefined
  return kind !== 'plugin' && kind !== 'mod'
}

/** The text of a `prompt.submit` event, whichever field the engine puts it in. */
export function typedLine(e: unknown): string | undefined {
  if (e === null || typeof e !== 'object') return undefined
  const o = e as { text?: unknown; prompt?: unknown }
  if (typeof o.text === 'string') return o.text
  if (typeof o.prompt === 'string') return o.prompt
  return undefined
}
