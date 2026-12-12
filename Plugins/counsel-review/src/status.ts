// The status line's words, from what `counsel.py state` printed. Pure: no `$`.

export type Counts = { critical: number; medium: number; low: number }

export type HelperState = {
  repo: boolean
  active: boolean
  run_id: string | null
  phase: string | null
  inputs: { mode: string; target: string | null; routine: string; output: string; forge: string | null }
  reviewers: { done: number; total: number }
  counts: Counts | null
}

const FORGE: Record<string, string> = { github: 'GitHub', gitlab: 'GitLab' }

function number(target: string): string | undefined {
  return /(\d+)\/?$/.exec(target)?.[1] ?? /^[#!]?(\d+)$/.exec(target)?.[1]
}

function modeLabel(i: HelperState['inputs']): string {
  if (i.mode !== 'peer') return 'Self'
  const n = i.target === null ? undefined : number(i.target)
  const forge = i.forge === null ? undefined : FORGE[i.forge]
  const ref = n === undefined ? '' : ` ${i.forge === 'gitlab' ? '!' : '#'}${n}`
  return `Peer${ref}${forge === undefined ? '' : ` (${forge})`}`
}

function outputLabel(i: HelperState['inputs']): string {
  if (i.output === 'md') return 'Markdown'
  if (i.output === 'pr') return i.forge === 'gitlab' ? 'MR' : 'PR'
  return 'Session'
}

export function countsText(c: Counts): string {
  return `${c.critical} Critical, ${c.medium} Medium, ${c.low} Low`
}

/** The line, or undefined outside a git repository (the line is cleared there). */
export function statusLine(s: HelperState): string | undefined {
  if (!s.repo) return undefined
  const i = s.inputs
  const routine = i.routine === 'default' ? 'Default' : i.routine
  let line = `counsel-review : Mode - ${modeLabel(i)}, Routine - ${routine}, Output - ${outputLabel(i)}`
  if (s.phase === 'reviewing') line += ` · reviewing ${s.reviewers.done}/${s.reviewers.total}`
  else if (s.phase === 'done' && s.counts !== null) line += ` · ${countsText(s.counts)}`
  else if (s.phase !== null && s.phase !== 'done') line += ` · ${s.phase}`
  return line
}
