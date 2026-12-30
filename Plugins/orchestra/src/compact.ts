// Auto-compact per role: what a session's CLAUDE_CODE_AUTO_COMPACT_WINDOW is to be. Pure: no `$`.

export type Role = 'conductor' | 'lead' | 'drafter'

/** A session's role and its number from Orchestra's settings; 0 is Claude's own (leave it alone). */
export type Compact = { role: Role; tokens: number }

/**
 * What to do with the variable, or undefined to touch nothing. `tokens` is the role's number (0 for Claude's own
 * and for a session with no role), `current` the variable as it stands, `ours` what Orchestra last set (kept in a
 * variable of its own, so that a value inherited from the session that started this one is told from the user's).
 * A value the user set wins. `value` undefined unsets, which only ever removes what Orchestra set.
 */
export function windowChange(tokens: number, current: string | undefined, ours: string | undefined): { value: string | undefined } | undefined {
  if (current !== undefined && current !== ours) return undefined
  const value = tokens > 0 ? String(tokens) : undefined
  return value === current && value === ours ? undefined : { value }
}

/** Said once when the number is larger than the model's context window. */
export function overWindow(role: Role, tokens: number, window: number): string {
  return `Orchestra: this ${role}'s auto-compact number (${tokens}) is over the model's context window, so the window (${window}) is used.`
}
