import type { Policy } from './types'

export const A_APPROVE = [
  { value: 'none_found', label: 'Nothing is found' },
  { value: 'low', label: 'Only Low findings' },
  { value: 'medium', label: 'Only Medium or Low findings' },
  { value: 'clean', label: 'No finding gets a comment' },
  { value: 'always', label: 'Always, whatever is found' },
  { value: 'never', label: 'Never (comment only)' },
  { value: 'request_changes', label: 'Never, and request changes on every review' },
]

export const APPROVE_NOTES: Record<string, string> = {
  none_found: 'Approves only a review that found nothing at all.',
  low: 'Approves when every finding is Low, or there are none.',
  medium: 'Approves when every finding is Medium or Low, or there are none.',
  clean: 'Approves when no finding gets a comment of its own (with every level on Summary only: when nothing is found).',
  always: 'Approves every review, whatever it found, even at a level set to request changes.',
  never: 'Never approves: the review comments, or requests changes where a level says so.',
  request_changes: 'Requests changes on every review, whatever it found.',
}

/** The label and the tone of a log entry's event. */
export const A_EVENTS: Record<string, [string, 'neutral' | 'accent' | 'ok' | 'bad']> = {
  started: ['Started', 'neutral'],
  ready: ['Ready for you', 'accent'],
  posted: ['Posted', 'ok'],
  failed: ['Failed', 'bad'],
  skipped: ['Skipped', 'neutral'],
}
export const A_DECISIONS: Record<string, string> = { approve: 'approved', request_changes: 'requested changes', comment: 'commented' }
export const A_AGAIN: Record<string, string> = {
  commits: 'again: new commits', rerequested: 'again: review asked for again', revoked: 'again: approval revoked',
}

export const asAuthor = (a: string) => (/@/.test(a) ? a : '@' + a)

/** A piece of the summary: plain text, or something that goes in Mono (a repository, a login, a routine). */
export type Seg = string | { mono: string }

/** What a policy does, as parts (each a list of pieces) to join with ' · '. */
export function summaryBits(p: Policy): Seg[][] {
  const bits: Seg[][] = []
  bits.push([p.repos.length === 1 ? { mono: p.repos[0] } : p.repos.length + ' repositories'])
  if (p.authors.length) {
    const from: Seg[] = ['from ']
    p.authors.forEach((a, i) => { if (i) from.push(', '); from.push({ mono: asAuthor(a) }) })
    bits.push(from)
  } else bits.push(['from anyone who asks you'])
  const again: Record<string, string> = { rerequested: 're-request', revoked: 'revoked approval', commits: 'new commits' }
  const ra = p.review_again || []
  if (ra.length) bits.push(['again on ' + ra.map(x => again[x]).join(', ')])
  bits.push(['routine ', { mono: p.routine }])
  const lv = ({ critical: 'Critical', medium: 'Medium and up', low: 'every level' } as Record<string, string>)[p.post_min_level]
  bits.push([lv ? 'comments on ' + lv + ' (at most ' + p.max_comments + ')' : 'a summary only, no comments'])
  if (lv) bits.push([p.comments === 'finding' ? 'the findings’ own text' : 'comments written by Claude (' + p.comment_length + ')'])
  const apw = ({
    none_found: 'approves when nothing is found', low: 'approves with only Low findings',
    medium: 'approves with only Medium or Low findings', clean: 'approves when nothing gets a comment',
    always: 'always approves', request_changes: 'always requests changes',
  } as Record<string, string>)[p.approve_when]
  if (apw) bits.push([apw])
  if (p.request_changes_on !== 'never') {
    bits.push(['requests changes on ' + ({ critical: 'Critical', medium: 'Medium and up', low: 'any finding' } as Record<string, string>)[p.request_changes_on]])
  }
  return bits
}

/** One line on what a policy does, parts joined by ' · ' (plain text, for the confirmation). */
export function autoSummary(p: Policy): string {
  return summaryBits(p).map(b => b.map(s => (typeof s === 'string' ? s : s.mono)).join('')).join(' · ')
}
