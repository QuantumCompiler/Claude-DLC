// TEMPORARY (0.21.6): the phone probe's pure parts. Delete this file with the PHONE_PROBE block of
// hooks/register.tsx, `orchestra.py probe` and tests/test_probe.py, tests/mod/probe.test.ts in one step.

/** What asked: a render ask or a session event. */
export type ProbeAsker = 'AbovePrompt' | 'openButton' | 'AbovePromptList' | 'attach' | 'detach'

export type ProbeFacts = {
  asker: ProbeAsker
  surface: string | undefined
  roster: string[]
  width?: number
  isFullscreen?: boolean
  isCollapsed?: boolean
  hasSurvey?: boolean
}

/** Keeps a record free of the sign-in code, a token and the person's home folder. */
export function scrub(text: string): string {
  return text
    .replace(/\/(?:Users|home)\/[^/\s,]+/g, '~')
    .replace(/([?&#]t=|token[=:]\s*|code[=:]\s*)[^\s&,;]+/gi, '$1<hidden>')
    .replace(/[A-Za-z0-9_-]{32,}/g, '<hidden>')
}

/** The surface as a word; a missing one reads `unknown`. */
export function surfaceName(surface: unknown): string {
  return typeof surface === 'string' && surface !== '' ? scrub(surface) : 'unknown'
}

/** The roster as one comma-joined text; sorted, so the same roster always reads the same. */
export function rosterText(roster: readonly unknown[]): string {
  const names = roster.map(surfaceName)
  return names.length === 0 ? 'none' : [...names].sort().join(',')
}

/** What was recorded before is keyed by who asked, from which surface, with which roster. */
export function probeKey(asker: ProbeAsker, surface: unknown, roster: readonly unknown[]): string {
  return `${asker}|${surfaceName(surface)}|${rosterText(roster)}`
}

/** One record's text, without a time (orchestra.py probe adds it). */
export function probeLine(facts: ProbeFacts): string {
  const parts = [
    `asked by ${facts.asker}`,
    `surface=${surfaceName(facts.surface)}`,
    `surfaces=${rosterText(facts.roster)}`,
  ]
  if (facts.width !== undefined) parts.push(`width=${facts.width}`)
  if (facts.isFullscreen !== undefined) parts.push(`fullscreen=${facts.isFullscreen}`)
  if (facts.isCollapsed !== undefined) parts.push(`collapsed=${facts.isCollapsed}`)
  if (facts.hasSurvey !== undefined) parts.push(`survey=${facts.hasSurvey}`)
  return parts.join(' ')
}

/** The toast for a surface that asked for the first time: "Orchestra probe: asked by terminal, mobile". */
export function probeToast(surfaces: readonly string[]): string {
  return `Orchestra probe: asked by ${surfaces.join(', ')}`
}

/** Reads a number or boolean out of an event's loose fields. */
export function pick(source: unknown, key: string, kind: 'number' | 'boolean'): number | boolean | undefined {
  if (source === null || typeof source !== 'object') return undefined
  const value = (source as Record<string, unknown>)[key]
  return typeof value === kind ? (value as number | boolean) : undefined
}
