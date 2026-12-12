import { expect, test } from 'claude-code/testing'

import { parseArgs } from '../../src/args'
import { newSetup, runArgs } from '../../src/setup'

const DEFAULTS = { mode: 'self', routine: 'default', output: 'session' }

test('/counsel-review setup is its own word', () => {
  expect(parseArgs('setup').setup).toBe(true)
})

test('the pane starts on the saved defaults', () => {
  const s = newSetup({ mode: 'peer', routine: 'quick', output: 'md' }, ['default', 'quick'])
  expect([s.mode, s.routine, s.output]).toEqual(['peer', 'quick', 'md'])
})

test('a saved routine that no longer exists falls back to default', () => {
  expect(newSetup({ ...DEFAULTS, routine: 'gone' }, ['default']).routine).toBe('default')
})

test('the defaults run a plain self review', () => {
  expect(runArgs(newSetup(DEFAULTS, ['default']))).toEqual({ args: 'self --output session' })
})

test('every choice reaches the review skill', () => {
  const s = { ...newSetup(DEFAULTS, ['default', 'pre-release']), mode: 'peer' as const, target: ' !97 ', routine: 'pre-release', output: 'pr' as const }
  expect(runArgs(s)).toEqual({ args: 'peer !97 --routine pre-release --output pr' })
  const self = { ...newSetup(DEFAULTS, ['default']), base: 'release/2.0', output: 'md' as const }
  expect(runArgs(self)).toEqual({ args: 'self --output md --base release/2.0' })
})

test('peer mode without a usable PR says why instead of running', () => {
  const s = { ...newSetup(DEFAULTS, ['default']), mode: 'peer' as const }
  expect(runArgs(s)).toEqual({ problem: 'Peer mode needs a PR or MR: a number like 482 or !97, or its URL.' })
  expect('problem' in runArgs({ ...s, target: 'banana' })).toBe(true)
})

test('a base typed while in peer mode is not sent', () => {
  const s = { ...newSetup(DEFAULTS, ['default']), mode: 'peer' as const, target: '482', base: 'main' }
  expect(runArgs(s)).toEqual({ args: 'peer 482 --output session' })
})
