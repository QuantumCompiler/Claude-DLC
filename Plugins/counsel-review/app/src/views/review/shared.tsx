import type { CSSProperties, ReactNode } from 'react'
import { DIM } from '../routines/shared'
import type { Finding, Review, Triage, TriageChange, TriageMap } from './types'

export { DIM }

/** The levels switched off in the findings list: kept across review pages, as the old page kept them. */
export const hidden: Record<string, boolean> = {}

export const canPost = (r: Review): boolean => !!(r.post && r.post.possible)

export const DECISION_LABELS: Record<string, string> = { comment: 'Comment only', approve: 'Approve', request_changes: 'Request changes' }
export const VERDICT_LABELS: Record<string, string> = { valid: 'valid', invalid: 'not valid', unsure: 'not sure' }

/** The skills that found a finding. */
export const skillNames = (f: Finding): string => (f.skills || []).join(', ')

/** A link out of the app: a new tab, no opener. */
export function OutLink({ href, children }: { href: string; children: ReactNode }) {
  return <a href={href} target="_blank" rel="noopener">{children}</a>
}

/** Whether an address from the PR/MR may be a link: http(s) only. */
export const isHttp = (url?: string): url is string => !!url && /^https?:\/\//i.test(url)

/** Scrolls to a node and marks it for a moment. */
export function flash(node: HTMLElement | null): void {
  if (!node) return
  node.scrollIntoView({ block: 'center' })
  const before = { background: node.style.background, outline: node.style.outline }
  node.style.background = 'var(--ink-accent-soft)'
  node.style.outline = 'var(--ink-border) solid var(--ink-accent)'
  setTimeout(() => { node.style.background = before.background; node.style.outline = before.outline }, 1800)
}

/** Saves a change to one finding's call; answers the call as the page server now keeps it. */
export type Save = (id: string, change: TriageChange) => Promise<Partial<Triage> | undefined>

/** One finding's call, with what is assumed when nothing was saved. */
export function callOf(tri: TriageMap, id: string): Triage {
  return { verdict: null, note: '', added: false, custom: true, write: 'generated', length: 'standard', human: 70, ...(tri[id] || {}) }
}

export const SPACER: CSSProperties = { flex: 1 }
export const LABEL: CSSProperties = { fontSize: 'var(--ink-text-s)', fontWeight: 'var(--ink-weight-strong)', color: 'var(--ink-text-dim)' }
export const ERR: CSSProperties = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-bad)' }
