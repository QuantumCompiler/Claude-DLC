/**
 * The old command names, kept working for two releases after 0.10.0 folded the menu down to `/orchestra:conduct`,
 * `/orchestra:create` and `/orchestra:info`. One table, pure data and functions; hooks/register.tsx answers with it.
 *
 * REMOVE THIS TABLE (and its hooks and test) in the third release after 0.10.0, which is 0.13.0.
 *
 * A name is heard in one of two hooks:
 * - `command.run` while it is still a hidden skill (`user-invocable: false`): `routines`. The
 *   model still reaches those with the Skill tool, which `command.run` does not see.
 * - `prompt.submit` once it no longer exists: `build`, `port` (0.64.0), `open`, `settings`, `record`, `compare`, `tune`, `cost`, `status`, `why`.
 */

export type OldName = {
  /** The old name, without `orchestra:`. */
  name: string
  /** Where it is heard. */
  heard: 'command.run' | 'prompt.submit'
  /** The visible command that does it now, and the words that go before the typed arguments. */
  command: 'conduct' | 'create' | 'info' | 'foundry:run'
  words: string
  /** Answered by the mod itself, with no model, when it can: the app, or the settings page (its hash). */
  own?: { hash: string }
}

export const OLD_NAMES: readonly OldName[] = [
  { name: 'build', heard: 'prompt.submit', command: 'foundry:run', words: 'build' },
  { name: 'routines', heard: 'command.run', command: 'info', words: 'routines' },
  { name: 'port', heard: 'prompt.submit', command: 'foundry:run', words: 'port' },
  { name: 'open', heard: 'prompt.submit', command: 'info', words: 'open', own: { hash: '' } },
  { name: 'settings', heard: 'prompt.submit', command: 'create', words: 'settings', own: { hash: '#/settings' } },
  { name: 'record', heard: 'prompt.submit', command: 'conduct', words: 'record' },
  { name: 'compare', heard: 'prompt.submit', command: 'conduct', words: 'compare' },
  { name: 'tune', heard: 'prompt.submit', command: 'create', words: 'tune' },
  { name: 'cost', heard: 'prompt.submit', command: 'info', words: 'cost' },
  { name: 'status', heard: 'prompt.submit', command: 'info', words: 'status' },
  { name: 'why', heard: 'prompt.submit', command: 'info', words: 'why' },
]

/** The table's row for a name (with or without `orchestra:`) heard in the given hook. */
export function oldName(name: string, heard: OldName['heard']): OldName | undefined {
  const bare = name.replace(/^orchestra:/, '')
  return OLD_NAMES.find(o => o.name === bare && o.heard === heard)
}

/** A typed line such as `/orchestra:cost` or `/orchestra:tune --apply`: the old name's row and its arguments. */
export function typedOld(line: string): { old: OldName; args: string } | undefined {
  const m = /^\s*\/orchestra:([a-z][a-z-]*)(?:\s+([\s\S]*?))?\s*$/.exec(line)
  const old = m?.[1] === undefined ? undefined : oldName(m[1], 'prompt.submit')
  return old === undefined ? undefined : { old, args: m?.[2] ?? '' }
}

/** What the old name now runs: the visible command and its arguments, with the typed arguments passed on. */
export function renamed(old: OldName, args: string): { command: string; args: string } {
  const command = old.command.includes(':') ? old.command : `orchestra:${old.command}`
  return { command, args: [old.words, args.trim()].filter(w => w !== '').join(' ') }
}

/** The one line that says the new name. */
export function notice(old: OldName): string {
  return `/orchestra:${old.name} is now /${renamed(old, '').command} ${old.words}.`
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
