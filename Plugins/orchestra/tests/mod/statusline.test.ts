import { expect, test } from 'claude-code/testing'

import { orchestraAgent, statusWord } from '../../src/statusline'
import type { BarState } from '../../src/statusline'

const ROLES = {
  main: 'Conductor', 'orchestra-digest': 'Reader', 'orchestra-digest-deep': 'Senior Reader',
  'orchestra-inventory': 'Inventory', 'orchestra-draft': 'Drafter', 'orchestra-draft-strong': 'Senior Drafter',
  'orchestra-review': 'Reviewer',
}

function bar(over: Partial<BarState> = {}): BarState {
  return { disabled: false, error: null, roles: ROLES, skipped_at: null, ...over }
}

const NOW = 1_800_000_000

test('idle shows the main role', () => {
  expect(statusWord(bar(), undefined, [], NOW)).toBe('Conductor')
})

test('a running agent shows its role name from the settings', () => {
  expect(statusWord(bar(), undefined, ['orchestra-digest'], NOW)).toBe('Reader')
  expect(statusWord(bar({ roles: { ...ROLES, 'orchestra-draft': 'Composer' } }), undefined, ['orchestra-draft'], NOW)).toBe('Composer')
})

test('several agents at once', () => {
  expect(statusWord(bar(), undefined, ['orchestra-digest', 'orchestra-digest'], NOW)).toBe('Reader ×2')
  expect(statusWord(bar(), undefined, ['orchestra-digest', 'orchestra-draft'], NOW)).toBe('Reader, Drafter')
  expect(statusWord(bar(), undefined, ['orchestra-digest', 'orchestra-draft', 'orchestra-review'], NOW)).toBe('Reader, Drafter +1')
})

test('Skipped shows for ten seconds after the decision, then the role again', () => {
  expect(statusWord(bar({ skipped_at: NOW - 3 }), undefined, [], NOW)).toBe('Skipped')
  expect(statusWord(bar({ skipped_at: NOW - 11 }), undefined, [], NOW)).toBe('Conductor')
})

test('a running role outranks Skipped', () => {
  expect(statusWord(bar({ skipped_at: NOW - 1 }), undefined, ['orchestra-review'], NOW)).toBe('Reviewer')
})

test('Disabled outranks everything but Error', () => {
  expect(statusWord(bar({ disabled: true }), undefined, ['orchestra-digest'], NOW)).toBe('Disabled')
  expect(statusWord(bar({ disabled: true, error: 'bad settings' }), undefined, [], NOW)).toBe('Error')
})

test('Error when the helper reports one or cannot run', () => {
  expect(statusWord(bar({ error: 'a post-read hook failed' }), undefined, [], NOW)).toBe('Error')
  expect(statusWord(undefined, 'no python', [], NOW)).toBe('Error')
})

test('blank until the first read comes back', () => {
  expect(statusWord(undefined, undefined, ['orchestra-digest'], NOW)).toBe(undefined)
})

test("only Orchestra's agents count", () => {
  expect(orchestraAgent('foundry:digest')).toBe('orchestra-digest')
  expect(orchestraAgent('foundry:digest-deep')).toBe('orchestra-digest-deep')
  expect(orchestraAgent('general-purpose')).toBe(undefined)
  expect(orchestraAgent(undefined)).toBe(undefined)
})
