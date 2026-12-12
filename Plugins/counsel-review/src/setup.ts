// A review's choices, as the app's New Review form sends them, and the review skill's arguments for them. Pure: no `$`.
import { toReviewArgs } from './args'
import type { Mode, Output } from './args'

export type Setup = {
  mode: Mode
  target: string
  routine: string
  output: Output
  base: string
  /** The repository's folder; empty for the conversation's own. */
  repo: string
  /** Peer mode with no local copy: a clone of the link's repository. */
  clone: boolean
  /** Peer mode with no local copy: only the diff. */
  diff: boolean
  routines: string[]
  /** One line under the buttons: what Save did, or why Run did not start. */
  note: string
}

const TARGET = /^([#!]?\d+|https?:\/\/\S+)$/

export function newSetup(defaults: { mode: string; routine: string; output: string }, routines: string[]): Setup {
  return {
    mode: defaults.mode === 'peer' ? 'peer' : 'self',
    target: '',
    routine: routines.includes(defaults.routine) ? defaults.routine : 'default',
    output: defaults.output === 'md' || defaults.output === 'pr' ? defaults.output : 'session',
    base: '',
    repo: '',
    clone: false,
    diff: false,
    routines: routines.length > 0 ? routines : ['default'],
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
  return {
    args: toReviewArgs({
      mode: s.mode,
      ...(s.mode === 'peer' ? { target } : {}),
      ...(s.routine === 'default' ? {} : { routine: s.routine }),
      output: s.output,
      ...(s.mode === 'self' && base !== '' ? { base } : {}),
      ...(s.diff ? { diffOnly: true as const } : s.clone ? { clone: true as const } : repo !== '' ? { repo } : {}),
      errors: [],
    }),
  }
}
