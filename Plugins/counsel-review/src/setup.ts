// A review's choices, as the app's New Review form sends them, and the review skill's arguments for them. Pure: no `$`.
import { toReviewArgs } from './args'
import type { Mode } from './args'

export type Setup = {
  mode: Mode
  target: string
  routine: string
  base: string
  /** The repository's folder; empty for the conversation's own. */
  repo: string
  /** Peer mode with no local copy: a clone of the link's repository. */
  clone: boolean
  /** With a clone: keep it after the review (it is deleted by default). */
  keepClone: boolean
  /** Peer mode with no local copy: only the diff. */
  diff: boolean
  routines: string[]
  /** Extra folders and files attached as context for the reviewers. */
  context: string[]
  /** Run again: the review it starts from, the skills picked by hand, whether to carry the last review over,
   * and what to do with other people's comments ('' for nothing). */
  from: string
  skills: string[]
  carry: boolean
  others: '' | 'read' | 'judge'
  /** One line under the buttons: what Save did, or why Run did not start. */
  note: string
}

const TARGET = /^([#!]?\d+|https?:\/\/\S+)$/

export function newSetup(defaults: { mode: string; routine: string }, routines: string[]): Setup {
  return {
    mode: defaults.mode === 'peer' ? 'peer' : 'self',
    target: '',
    routine: routines.includes(defaults.routine) ? defaults.routine : 'default',
    base: '',
    repo: '',
    clone: false,
    keepClone: false,
    diff: false,
    routines: routines.length > 0 ? routines : ['default'],
    context: [],
    from: '',
    skills: [],
    carry: false,
    others: '',
    note: '',
  }
}

/** The review skill's arguments for these choices, or why they can't run yet. */
export function runArgs(s: Setup): { args: string } | { problem: string } {
  const target = s.target.trim()
  const base = s.base.trim()
  if (s.mode === 'peer' && target === '') return { problem: 'Peer mode needs a PR or MR: a number like 482 or !97, or its URL.' }
  if (s.mode === 'peer' && !TARGET.test(target)) return { problem: `"${target}" isn't a PR or MR number or URL.` }
  if (/\s/.test(base)) return { problem: 'The base branch name has a space in it.' }
  const repo = s.repo.trim()
  if (s.clone && s.mode !== 'peer') return { problem: 'Only a PR or MR can be reviewed without a local copy.' }
  if (s.diff && s.mode !== 'peer') return { problem: 'Only a PR or MR can be reviewed from its diff alone.' }
  if (s.diff && !/^https?:\/\//.test(target)) return { problem: 'For the diff only, give the PR or MR as its link, so its repository is known.' }
  if (s.clone && !/^https?:\/\//.test(target)) return { problem: 'Without a local copy, give the PR or MR as its link, so its repository is known.' }
  const context = s.context.map(c => c.trim()).filter(c => c !== '')
  if (context.some(c => c.includes('"'))) return { problem: 'A context path has a quote mark in it, which can’t be passed on.' }
  if (context.some(c => !c.startsWith('/') && !c.startsWith('~'))) return { problem: 'Context folders and files need their full path.' }
  if (context.length > 20) return { problem: 'Attach at most 20 context folders and files.' }
  if (s.from !== '' && !/^\d{8}-\d{6}-[0-9a-f]{4}$/.test(s.from)) return { problem: 'That isn’t a review to run again.' }
  if (s.carry && s.from === '') return { problem: 'Carrying the last review over needs the review it starts from.' }
  if (s.skills.some(k => !/^[a-z0-9][a-z0-9-]*$/.test(k))) return { problem: 'A skill name can only have lowercase letters, digits and dashes.' }
  return {
    args: toReviewArgs({
      mode: s.mode,
      ...(s.mode === 'peer' ? { target } : {}),
      ...(s.routine === 'default' ? {} : { routine: s.routine }),
      ...(s.mode === 'self' && base !== '' ? { base } : {}),
      ...(s.diff ? { diffOnly: true as const } : s.clone ? { clone: true as const, ...(s.keepClone ? { keepClone: true as const } : {}) } : repo !== '' ? { repo } : {}),
      ...(context.length > 0 ? { context } : {}),
      ...(s.skills.length > 0 ? { skills: s.skills } : {}),
      ...(s.from !== '' ? { from: s.from } : {}),
      ...(s.carry ? { carry: true as const } : {}),
      ...(s.others !== '' ? { others: s.others } : {}),
      errors: [],
    }),
  }
}
