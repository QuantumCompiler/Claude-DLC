import { expect, test } from 'claude-code/testing'

import { parseArgs, toReviewArgs } from '../../src/args'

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
