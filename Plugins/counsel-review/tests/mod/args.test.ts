import { expect, test } from 'claude-code/testing'

import { parseArgs, toReviewArgs } from '../../src/args'
import { reviewEvent, routinesView, sendArgs, sendId } from '../../src/app'
import { runArgs } from '../../src/setup'

test('a peer review with every flag', () => {
  const i = parseArgs('peer !97 --routine pre-release --output pr')
  expect(i.errors).toEqual([])
  expect(i.mode).toBe('peer')
  expect(i.target).toBe('!97')
  expect(i.routine).toBe('pre-release')
})

test('a bare target means peer; the old --output is ignored, since every review opens in the app', () => {
  const i = parseArgs('https://github.com/acme/app/pull/482 --output=markdown')
  expect(i.mode).toBe('peer')
  expect(i.errors).toEqual([])
  expect(toReviewArgs(i)).toBe('peer https://github.com/acme/app/pull/482')
})

test('the app asks for posting, or for Claude to write comments and generate the report', () => {
  expect(sendArgs({ id: '20261212-144747-5e1d' })).toBe('20261212-144747-5e1d')
  expect(sendArgs({ id: '20261212-144747-5e1d', what: 'report' })).toBe('20261212-144747-5e1d report')
  expect(sendArgs({ id: '../etc' })).toBe(null)
})

test('mistakes are reported, not guessed', () => {
  expect(parseArgs('self --colour red').errors).toEqual(['unknown option --colour'])
  expect(parseArgs('self --routine').errors).toEqual(['--routine needs a value'])
  expect(parseArgs('self 482').errors[0]).toContain('needs peer mode')
  expect(parseArgs('banana').errors[0]).toContain('banana')
})

test('routines and pane are their own words', () => {
  expect(parseArgs('routines new pre-release').routines).toBe('new pre-release')
  expect(parseArgs('pane').pane).toBe(true)
})

test('resolved inputs become the review skill arguments', () => {
  expect(toReviewArgs({ mode: 'peer', target: '#482', routine: 'quick', errors: [] })).toBe('peer #482 --routine quick')
  expect(toReviewArgs({ mode: 'self', errors: [] })).toBe('self')
})

test('/counsel-review:routines show <name> opens that routine in the app', () => {
  expect(routinesView('show pre-release')).toBe('routines/routine/pre-release')
  expect(routinesView('')).toBe('routines')
  expect(routinesView('list')).toBe('routines')
})

test("the app's Start review reads into the review skill's arguments", () => {
  const s = reviewEvent({ mode: 'peer', target: '!97', routine: 'swift-review', base: '', save: true })
  expect(s.save).toBe(true)
  expect(runArgs(s)).toEqual({ args: 'peer !97 --routine swift-review' })
  expect(runArgs(reviewEvent({ mode: 'peer', target: '' }))).toEqual({ problem: 'Peer mode needs a PR or MR: a number like 482 or !97, or its URL.' })
  expect(reviewEvent({ mode: 3 })).toMatchObject({ mode: 'self', routine: 'default', save: false })
})

test('New Review names the repository, or a clone for a PR link with no local copy', () => {
  expect(runArgs(reviewEvent({ mode: 'self', repo: '/Users/me/Open Source/app', base: 'release/2.4' })))
    .toEqual({ args: 'self --base release/2.4 --repo "/Users/me/Open Source/app"' })
  expect(runArgs(reviewEvent({ mode: 'peer', target: 'https://github.com/acme/app/pull/482', clone: true })))
    .toEqual({ args: 'peer https://github.com/acme/app/pull/482 --clone' })
  expect(runArgs(reviewEvent({ mode: 'peer', target: '482', clone: true })))
    .toEqual({ problem: 'Without a local copy, give the PR or MR as its link, so its repository is known.' })
  expect(parseArgs('self --repo "/Users/me/Open Source/app" --base main')).toMatchObject({ mode: 'self', repo: '/Users/me/Open Source/app', base: 'main', errors: [] })
  expect(parseArgs('https://github.com/acme/app/pull/1 --clone')).toMatchObject({ mode: 'peer', clone: true, errors: [] })
  expect(runArgs(reviewEvent({ mode: 'peer', target: 'https://github.com/acme/app/pull/482', clone: true, keep_clone: true })))
    .toEqual({ args: 'peer https://github.com/acme/app/pull/482 --clone --keep-clone' })
  expect(parseArgs('https://github.com/acme/app/pull/1 --clone --keep-clone')).toMatchObject({ clone: true, keepClone: true, errors: [] })
  expect(parseArgs('https://github.com/acme/app/pull/1 --keep-clone').errors).toEqual(['--keep-clone goes with --clone'])
  expect(parseArgs('self --clone').errors).toEqual(['--clone needs a PR/MR link (peer mode)'])
  expect(runArgs(reviewEvent({ mode: 'peer', target: 'https://github.com/acme/app/pull/482', diff: true })))
    .toEqual({ args: 'peer https://github.com/acme/app/pull/482 --diff-only' })
  expect(runArgs(reviewEvent({ mode: 'peer', target: '!97', diff: true })))
    .toEqual({ problem: 'For the diff only, give the PR or MR as its link, so its repository is known.' })
  expect(parseArgs('https://github.com/acme/app/pull/1 --diff-only')).toMatchObject({ diffOnly: true, errors: [] })
})

test('Send names one review by its id, and nothing else', () => {
  expect(sendId({ kind: 'send_review', id: '20261212-144747-5e1d' })).toBe('20261212-144747-5e1d')
  expect(sendId({ kind: 'send_review', id: '20261212-144747-5e1d; rm -rf ~' })).toBe(null)
  expect(sendId({ kind: 'send_review' })).toBe(null)
})

test('attached context folders and files go to the review skill, one --context each', () => {
  const s = reviewEvent({ mode: 'self', context: ['/work/docs', '/work/My Notes/spec.md', 3] })
  expect(s.context).toEqual(['/work/docs', '/work/My Notes/spec.md'])
  expect(runArgs(s)).toEqual({ args: 'self --context /work/docs --context "/work/My Notes/spec.md"' })
  expect(parseArgs('self --context /work/docs --context "/work/My Notes/spec.md"').context).toEqual(['/work/docs', '/work/My Notes/spec.md'])
  expect(runArgs({ ...s, context: ['docs'] })).toEqual({ problem: 'Context folders and files need their full path.' })
})

test('Run again: picked skills, the review it starts from, carry-over and other people’s comments', () => {
  const s = reviewEvent({ mode: 'self', routine: 'default', from: '20261212-144747-5e1d', skills: ['bugs', 'security'], carry: true, others: 'judge' })
  const args = 'self --skills bugs,security --from 20261212-144747-5e1d --carry --others judge'
  expect(runArgs(s)).toEqual({ args })
  const back = parseArgs(args)
  expect([back.from, back.skills, back.carry, back.others, back.errors]).toEqual(['20261212-144747-5e1d', ['bugs', 'security'], true, 'judge', []])
  expect(parseArgs('self --carry').errors).toEqual(['--carry needs --from: the review to carry over'])
  expect(parseArgs('self --others maybe').errors).toEqual(['--others is read or judge'])
  expect(runArgs({ ...s, others: '', carry: false, skills: [], from: '' })).toEqual({ args: 'self' })
})
