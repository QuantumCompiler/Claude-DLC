import { expect, test } from 'claude-code/testing'

import { parseArgs, toReviewArgs } from '../../src/args'
import { reviewEvent, routinesView, sendId } from '../../src/app'
import { runArgs } from '../../src/setup'

test('a peer review with every flag', () => {
  const i = parseArgs('peer !97 --routine pre-release --output pr')
  expect(i.errors).toEqual([])
  expect(i.mode).toBe('peer')
  expect(i.target).toBe('!97')
  expect(i.routine).toBe('pre-release')
  expect(i.output).toBe('pr')
})

test('a bare target means peer; output names are forgiving', () => {
  const i = parseArgs('https://github.com/acme/app/pull/482 --output=markdown')
  expect(i.mode).toBe('peer')
  expect(i.output).toBe('md')
  expect(parseArgs('self --output mr').output).toBe('pr')
})

test('mistakes are reported, not guessed', () => {
  expect(parseArgs('self --colour red').errors).toEqual(['unknown option --colour'])
  expect(parseArgs('self --output fax').errors[0]).toContain('--output must be')
  expect(parseArgs('self --routine').errors).toEqual(['--routine needs a value'])
  expect(parseArgs('self 482').errors[0]).toContain('needs peer mode')
  expect(parseArgs('banana').errors[0]).toContain('banana')
})

test('routines and pane are their own words', () => {
  expect(parseArgs('routines new pre-release').routines).toBe('new pre-release')
  expect(parseArgs('pane').pane).toBe(true)
})

test('resolved inputs become the review skill arguments', () => {
  expect(toReviewArgs({ mode: 'peer', target: '#482', routine: 'quick', output: 'pr', errors: [] })).toBe('peer #482 --routine quick --output pr')
  expect(toReviewArgs({ mode: 'self', errors: [] })).toBe('self')
})

test('/counsel-review:routines show <name> opens that routine in the app', () => {
  expect(routinesView('show pre-release')).toBe('routines/routine/pre-release')
  expect(routinesView('')).toBe('routines')
  expect(routinesView('list')).toBe('routines')
})

test("the app's Start review reads into the review skill's arguments", () => {
  const s = reviewEvent({ mode: 'peer', target: '!97', routine: 'swift-review', output: 'pr', base: '', save: true })
  expect(s.save).toBe(true)
  expect(runArgs(s)).toEqual({ args: 'peer !97 --routine swift-review --output pr' })
  expect(runArgs(reviewEvent({ mode: 'peer', target: '' }))).toEqual({ problem: 'Peer mode needs a PR or MR: a number like 482 or !97, or its URL.' })
  expect(reviewEvent({ output: 'fax', mode: 3 })).toMatchObject({ mode: 'self', output: 'session', routine: 'default', save: false })
})

test('New Review names the repository, or a clone for a PR link with no local copy', () => {
  expect(runArgs(reviewEvent({ mode: 'self', repo: '/Users/me/Open Source/app', base: 'release/2.4' })))
    .toEqual({ args: 'self --output session --base release/2.4 --repo "/Users/me/Open Source/app"' })
  expect(runArgs(reviewEvent({ mode: 'peer', target: 'https://github.com/acme/app/pull/482', clone: true })))
    .toEqual({ args: 'peer https://github.com/acme/app/pull/482 --output session --clone' })
  expect(runArgs(reviewEvent({ mode: 'peer', target: '482', clone: true })))
    .toEqual({ problem: 'Without a local copy, give the PR or MR as its link, so its repository is known.' })
  expect(parseArgs('self --repo "/Users/me/Open Source/app" --base main')).toMatchObject({ mode: 'self', repo: '/Users/me/Open Source/app', base: 'main', errors: [] })
  expect(parseArgs('https://github.com/acme/app/pull/1 --clone')).toMatchObject({ mode: 'peer', clone: true, errors: [] })
  expect(parseArgs('self --clone').errors).toEqual(['--clone needs a PR/MR link (peer mode)'])
  expect(runArgs(reviewEvent({ mode: 'peer', target: 'https://github.com/acme/app/pull/482', diff: true })))
    .toEqual({ args: 'peer https://github.com/acme/app/pull/482 --output session --diff-only' })
  expect(runArgs(reviewEvent({ mode: 'peer', target: '!97', diff: true })))
    .toEqual({ problem: 'For the diff only, give the PR or MR as its link, so its repository is known.' })
  expect(parseArgs('https://github.com/acme/app/pull/1 --diff-only')).toMatchObject({ diffOnly: true, errors: [] })
})

test('Send names one review by its id, and nothing else', () => {
  expect(sendId({ kind: 'send_review', id: '20261212-144747-5e1d' })).toBe('20261212-144747-5e1d')
  expect(sendId({ kind: 'send_review', id: '20261212-144747-5e1d; rm -rf ~' })).toBe(null)
  expect(sendId({ kind: 'send_review' })).toBe(null)
})
