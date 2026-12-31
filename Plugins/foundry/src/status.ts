// The status line's words, from what `counsel.py state` printed. Pure: no `$`.

export type Counts = { critical: number; medium: number; low: number }

export type HelperState = {
  repo: boolean
  active: boolean
  run_id: string | null
  phase: string | null
  inputs: { mode: string; target: string | null; routine: string; forge: string | null }
  reviewers: { done: number; total: number }
  counts: Counts | null
  /** Changed files no reviewer read, on a finished review that has any. */
  not_read?: number
  /** Open PRs/MRs waiting for your review (0 when checking is off). */
  waiting?: number
  /** Phone access is on: the app's server should run, so the phone can reach it. */
  phone?: boolean
}

/** One request new since the last check, as the page server tells the mod. */
export type NewRequest = { kind: string; repo: string; number: number; title: string; author: string }

/** One line of the automatic review log, as the page server tells the mod. */
export type AutoEntry = { event: string; title?: string; policy?: string; decision?: string; comments?: number; why?: string; unread?: number }

const DECISION_WORDS: Record<string, string> = { approve: 'approved', request_changes: 'requested changes', comment: 'commented' }

/** ", N files not read", or nothing when all were. */
export function notRead(n: number | undefined): string {
  return n ? `, ${n} file${n === 1 ? '' : 's'} not read` : ''
}

/** The toast when an automatic review is ready, posted or failed. */
export function autoToast(e: AutoEntry): string | undefined {
  const what = e.title ? `“${e.title}”` : 'a PR'
  if (e.event === 'posted') {
    const n = e.comments ?? 0
    return `Automatic review of ${what}: ${DECISION_WORDS[e.decision ?? 'comment'] ?? 'commented'}, ${n} comment${n === 1 ? '' : 's'}${notRead(e.unread)}`
  }
  if (e.event === 'ready') return `Automatic review of ${what} is ready${notRead(e.unread)}; post it from Reviews`
  if (e.event === 'failed') return `Automatic review of ${what} failed: ${e.why ?? 'see Settings, Automatic reviews'}`
  return undefined
}

/** The toast for review requests that just arrived, or undefined for none. */
export function requestToast(news: NewRequest[]): string | undefined {
  if (news.length === 0) return undefined
  if (news.length > 1) return `${news.length} new review requests; they're on the app's Home page`
  const n = news[0]!
  const ref = `${n.repo}${n.kind === 'gitlab' ? '!' : '#'}${n.number}`
  return `@${n.author} asked for your review on ${ref}, “${n.title}”`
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

export function countsText(c: Counts): string {
  return `${c.critical} Critical, ${c.medium} Medium, ${c.low} Low`
}

/** Counts as the report's level icons: short enough for the status line. */
export function countsIcons(c: Counts): string {
  return `🔴${c.critical} 🟠${c.medium} 🟡${c.low}`
}

/**
 * The line: mode · routine, then the run's progress or its counts; undefined outside a
 * git repository (the line is cleared there). The app labels it with the plugin's name and gives
 * it about 40 columns, so it carries no name of its own and no field labels.
 */
export function statusLine(s: HelperState): string | undefined {
  const waiting = s.waiting ? `${s.waiting} to review` : undefined
  if (!s.repo) return waiting
  const line = runLine(s)
  return waiting === undefined ? line : `${line} · ${waiting}`
}

function runLine(s: HelperState): string {
  const i = s.inputs
  const routine = i.routine === 'default' ? 'Default' : i.routine
  let line = `${modeLabel(i)} · ${routine}`
  if (s.phase === 'reviewing') line += ` · review ${s.reviewers.done}/${s.reviewers.total}`
  else if (s.phase === 'done' && s.counts !== null) line += ` · ${countsIcons(s.counts)}`
  else if (s.phase !== null && s.phase !== 'done') line += ` · ${s.phase}`
  return line
}

/** The full sentence, for the pane's heading and the finish toast, where there is room. */
export function statusSentence(s: HelperState): string {
  const i = s.inputs
  const routine = i.routine === 'default' ? 'Default' : i.routine
  return `Mode - ${modeLabel(i)}, Routine - ${routine}`
}
