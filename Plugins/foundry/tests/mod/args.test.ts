import { expect, test } from 'claude-code/testing'

import { parseArgs, toReviewArgs } from '../../src/args'
import { routinesView, sendArgs, sendId } from '../../src/app'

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
  expect(routinesView('show pre-release')).toBe('reviews/routines/routine/pre-release')
  expect(routinesView('')).toBe('reviews/routines')
  expect(routinesView('list')).toBe('reviews/routines')
})

test('the review skill’s arguments for a clone, a diff and attached context', () => {
  expect(parseArgs('self --repo "/Users/me/Open Source/app" --base main')).toMatchObject({ mode: 'self', repo: '/Users/me/Open Source/app', base: 'main', errors: [] })
  expect(parseArgs('https://github.com/acme/app/pull/1 --clone')).toMatchObject({ mode: 'peer', clone: true, errors: [] })
  expect(parseArgs('https://github.com/acme/app/pull/1 --clone --keep-clone')).toMatchObject({ clone: true, keepClone: true, errors: [] })
  expect(parseArgs('https://github.com/acme/app/pull/1 --keep-clone').errors).toEqual(['--keep-clone goes with --clone'])
  expect(parseArgs('self --clone').errors).toEqual(['--clone needs a PR/MR link (peer mode)'])
  expect(parseArgs('https://github.com/acme/app/pull/1 --diff-only')).toMatchObject({ diffOnly: true, errors: [] })
  expect(parseArgs('self --context /work/docs --context "/work/My Notes/spec.md"').context).toEqual(['/work/docs', '/work/My Notes/spec.md'])
  const back = parseArgs('self --skills bugs,security --from 20261212-144747-5e1d --carry --others judge')
  expect([back.from, back.skills, back.carry, back.others, back.errors]).toEqual(['20261212-144747-5e1d', ['bugs', 'security'], true, 'judge', []])
  expect(parseArgs('self --carry').errors).toEqual(['--carry needs --from: the review to carry over'])
  expect(parseArgs('self --others maybe').errors).toEqual(['--others is read or judge'])
})

test('Send names one review by its id, and nothing else', () => {
  expect(sendId({ kind: 'send_review', id: '20261212-144747-5e1d' })).toBe('20261212-144747-5e1d')
  expect(sendId({ kind: 'send_review', id: '20261212-144747-5e1d; rm -rf ~' })).toBe(null)
  expect(sendId({ kind: 'send_review' })).toBe(null)
})

test('/counsel-review setup is its own word', () => {
  expect(parseArgs('setup').setup).toBe(true)
})
