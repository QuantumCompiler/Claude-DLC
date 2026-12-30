// The status line's one word, from what `orchestra.py statusbar` printed and the Orchestra agents
// running now. Pure: no `$`.

import type { Compact } from './compact'

/** What `orchestra.py statusbar` prints. */
export type BarState = {
  disabled: boolean
  error: string | null
  /** Agent name (orchestra-digest, ...) and `main` → the name Orchestra's settings give it. */
  roles: Record<string, string>
  /** When Orchestra last let something through on purpose, in seconds since the epoch. */
  skipped_at: number | null
  /** Set when the app is to be served to a phone, so it must be running. */
  phone?: boolean
  /** A Conductor, Lead or Drafter session's auto-compact number. */
  compact?: Compact
}

/** How long "Skipped" stays on the line after the decision, in seconds. */
export const SKIPPED_FOR = 10

const PREFIX = 'orchestra:'
/** Foundry's agents that Orchestra runs or guards (stages, Digest's readers): named on the line by the same role settings. */
const STAGES = ['digest', 'digest-deep', 'inventory', 'implement', 'implement-strong', 'implement-review', 'build', 'build-strong', 'build-review', 'draft', 'draft-strong', 'review']

/** The agent an Agent tool call starts, when it is one of Orchestra's (foundry:digest → orchestra-digest). */
export function orchestraAgent(subagentType: string | undefined): string | undefined {
  if (subagentType?.startsWith(PREFIX)) return subagentType.slice(PREFIX.length)
  const stage = subagentType?.startsWith('foundry:') ? subagentType.slice('foundry:'.length) : ''
  return STAGES.includes(stage) ? `orchestra-${stage}` : undefined
}

/** The names of the running agents: `Reader`, `Reader ×2`, `Reader, Drafter`. */
function runningText(running: readonly string[], roles: Record<string, string>): string {
  const names = running.map(a => roles[a] ?? a)
  const unique = [...new Set(names)]
  if (unique.length === 1) return names.length > 1 ? `${unique[0]} ×${names.length}` : (unique[0] as string)
  return unique.length > 2 ? `${unique.slice(0, 2).join(', ')} +${unique.length - 2}` : unique.join(', ')
}

/**
 * The word: Error, then Disabled, then the running role(s), then Skipped (for a few seconds after
 * Orchestra let something through), then the main role. `failure` is set when the helper could not
 * be run or read at all. Undefined (the line left blank) before the first read has come back.
 */
export function statusWord(s: BarState | undefined, failure: string | undefined, running: readonly string[], now: number): string | undefined {
  if (failure !== undefined) return 'Error'
  if (s === undefined) return undefined
  if (s.error !== null) return 'Error'
  if (s.disabled) return 'Disabled'
  if (running.length > 0) return runningText(running, s.roles)
  if (s.skipped_at !== null && now - s.skipped_at >= 0 && now - s.skipped_at < SKIPPED_FOR) return 'Skipped'
  return s.roles['main'] ?? 'Conductor'
}
