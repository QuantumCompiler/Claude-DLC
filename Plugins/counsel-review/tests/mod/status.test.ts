import { expect, test } from 'claude-code/testing'

import { statusLine } from '../../src/status'
import type { HelperState } from '../../src/status'

function state(over: Partial<HelperState> = {}, inputs: Partial<HelperState['inputs']> = {}): HelperState {
  return {
    repo: true, active: false, run_id: null, phase: null, reviewers: { done: 0, total: 0 }, counts: null,
    ...over,
    inputs: { mode: 'self', target: null, routine: 'default', output: 'session', forge: 'github', ...inputs },
  }
}

test('idle shows what a bare run would do', () => {
  expect(statusLine(state())).toBe('counsel-review : Mode - Self, Routine - Default, Output - Session')
})

test('a run in progress shows its phase', () => {
  expect(statusLine(state({ active: true, phase: 'hunting' }))).toBe('counsel-review : Mode - Self, Routine - Default, Output - Session · hunting')
  expect(statusLine(state({ active: true, phase: 'reviewing', reviewers: { done: 4, total: 6 } }))).toMatch(/ · reviewing 4\/6$/)
})

test('a finished run shows its counts', () => {
  expect(statusLine(state({ phase: 'done', counts: { critical: 1, medium: 3, low: 4 } }))).toMatch(/ · 1 Critical, 3 Medium, 4 Low$/)
})

test('a specialised GitLab peer review', () => {
  expect(statusLine(state({}, { mode: 'peer', target: 'https://gitlab.example.com/team/app/-/merge_requests/97', routine: 'pre-release', output: 'pr', forge: 'gitlab' })))
    .toBe('counsel-review : Mode - Peer !97 (GitLab), Routine - pre-release, Output - MR')
  expect(statusLine(state({}, { mode: 'peer', target: '482', output: 'md' })))
    .toBe('counsel-review : Mode - Peer #482 (GitHub), Routine - Default, Output - Markdown')
})

test('outside a repository the line is cleared', () => {
  expect(statusLine(state({ repo: false }))).toBe(undefined)
})
