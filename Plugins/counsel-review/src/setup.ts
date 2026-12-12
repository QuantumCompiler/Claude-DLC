// The setup pane's choices, as plain values: what it shows, and what Run and Save do with it. Pure: no `$`.
import { toReviewArgs } from './args'
import type { Mode, Output } from './args'

export type Setup = {
  mode: Mode
  target: string
  routine: string
  output: Output
  base: string
  routines: string[]
  /** One line under the buttons: what Save did, or why Run did not start. */
  note: string
}

export const MODE_OPTIONS = [
  { value: 'self', label: 'Self: my branch' },
  { value: 'peer', label: 'Peer: a PR or MR' },
] as const

export const OUTPUT_OPTIONS = [
  { value: 'session', label: 'Session' },
  { value: 'md', label: 'Markdown file' },
  { value: 'pr', label: 'PR / MR comments' },
] as const

const TARGET = /^([#!]?\d+|https?:\/\/\S+)$/

export function newSetup(defaults: { mode: string; routine: string; output: string }, routines: string[]): Setup {
  return {
    mode: defaults.mode === 'peer' ? 'peer' : 'self',
    target: '',
    routine: routines.includes(defaults.routine) ? defaults.routine : 'default',
    output: defaults.output === 'md' || defaults.output === 'pr' ? defaults.output : 'session',
    base: '',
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
  return {
    args: toReviewArgs({
      mode: s.mode,
      ...(s.mode === 'peer' ? { target } : {}),
      ...(s.routine === 'default' ? {} : { routine: s.routine }),
      output: s.output,
      ...(s.mode === 'self' && base !== '' ? { base } : {}),
      errors: [],
    }),
  }
}
