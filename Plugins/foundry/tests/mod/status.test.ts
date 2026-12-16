import { expect, test } from 'claude-code/testing'

import { autoToast, requestToast, statusLine, statusSentence } from '../../src/status'
import type { HelperState } from '../../src/status'
import { buttonLabel } from '../../src/pane'

function state(over: Partial<HelperState> = {}, inputs: Partial<HelperState['inputs']> = {}): HelperState {
  return {
    repo: true, active: false, run_id: null, phase: null, reviewers: { done: 0, total: 0 }, counts: null,
    ...over,
    inputs: { mode: 'self', target: null, routine: 'default', forge: 'github', ...inputs },
  }
}

test('idle shows what a bare run would do', () => {
  expect(statusLine(state())).toBe('Self · Default')
  expect(statusSentence(state())).toBe('Mode - Self, Routine - Default')
})

test('a run in progress shows its phase', () => {
  expect(statusLine(state({ active: true, phase: 'hunting' }))).toBe('Self · Default · hunting')
  expect(statusLine(state({ active: true, phase: 'reviewing', reviewers: { done: 4, total: 6 } }))).toMatch(/ · review 4\/6$/)
})

test('a finished run shows its counts', () => {
  expect(statusLine(state({ phase: 'done', counts: { critical: 1, medium: 3, low: 4 } }))).toBe('Self · Default · 🔴1 🟠3 🟡4')
})

test('a specialised GitLab peer review', () => {
  expect(statusLine(state({}, { mode: 'peer', target: 'https://gitlab.example.com/team/app/-/merge_requests/97', routine: 'pre-release', forge: 'gitlab' })))
    .toBe('Peer !97 (GitLab) · pre-release')
  expect(statusLine(state({}, { mode: 'peer', target: '482' })))
    .toBe('Peer #482 (GitHub) · Default')
})

test('the idle line fits the app status column', () => {
  expect((statusLine(state()) as string).length).toBeLessThanOrEqual(40)
  expect((statusLine(state({ active: true, phase: 'reviewing', reviewers: { done: 10, total: 10 } })) as string).length).toBeLessThanOrEqual(40)
})

test('outside a repository the line is cleared', () => {
  expect(statusLine(state({ repo: false }))).toBe(undefined)
})

test('review requests waiting show on the status line, even outside a repository', () => {
  expect(statusLine(state({ waiting: 2 }))).toBe('Self · Default · 2 to review')
  expect(statusLine(state({ repo: false, waiting: 1 }))).toBe('1 to review')
  expect(statusLine(state({ repo: false, waiting: 0 }))).toBeUndefined()
})

test('a toast for review requests that just arrived', () => {
  const one = { kind: 'gitlab', repo: 'team/app', number: 7, title: 'Cache', author: 'kim' }
  expect(requestToast([])).toBeUndefined()
  expect(requestToast([one])).toBe('@kim asked for your review on team/app!7, “Cache”')
  expect(requestToast([one, { ...one, kind: 'github', number: 8 }])).toBe("2 new review requests; they're on the app's Home page")
})

test('the button above the prompt names the app and the requests waiting', () => {
  expect(buttonLabel(0)).toBe('◆ Counsel Review')
  expect(buttonLabel(3)).toBe('◆ Counsel Review · 3')
})

test('toasts for automatic reviews', () => {
  expect(autoToast({ event: 'posted', title: 'Fix totals', decision: 'approve', comments: 0 })).toBe('Automatic review of “Fix totals”: approved, 0 comments')
  expect(autoToast({ event: 'posted', title: 'Fix totals', decision: 'request_changes', comments: 1 })).toBe('Automatic review of “Fix totals”: requested changes, 1 comment')
  expect(autoToast({ event: 'ready', title: 'Fix totals' })).toBe('Automatic review of “Fix totals” is ready; post it from Reviews')
  expect(autoToast({ event: 'failed', title: 'Fix totals', why: 'gh is not installed' })).toBe('Automatic review of “Fix totals” failed: gh is not installed')
  expect(autoToast({ event: 'started' })).toBeUndefined()
})
