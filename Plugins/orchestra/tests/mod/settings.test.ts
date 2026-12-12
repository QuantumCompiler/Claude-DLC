import { expect, test } from 'claude-code/testing'

import { asText, edit, grouped, modelOptions, newDraft, overridden, pending, reset, saveArgs, shown, sourceText } from '../../src/settings'
import type { Row } from '../../src/settings'

function row(over: Partial<Row> & { key: string }): Row {
  return { kind: 'int', value: 50000, default: 50000, source: 'default', user: null, project: null, readonly: false, comment: '', ...over }
}

const GATE = row({ key: 'gate.read_min_bytes' })
const NOISY = row({ key: 'filter.noisy_commands', kind: 'list', value: ['make', 'npm test'], default: ['make', 'npm test'] })
const ON = row({ key: 'enabled', kind: 'bool', value: true, default: true })
const ROLE = row({ key: 'roles.draft', kind: 'str', value: 'Composer', default: 'Drafter', source: 'user (/x/settings.json)', user: 'Composer' })

test('values show as text the pane can edit', () => {
  expect(asText('bool', true)).toBe('on')
  expect(asText('list', ['make', 'npm test'])).toBe('make, npm test')
  expect(asText('int', 50000)).toBe('50000')
})

test('an edit is kept until it matches the value in force again', () => {
  let d = edit(newDraft(), GATE, '80000')
  expect(shown(GATE, d)).toBe('80000')
  expect(pending(d)).toBe(1)
  d = edit(d, GATE, '50000')
  expect(pending(d)).toBe(0)
  expect(shown(NOISY, d)).toBe('make, npm test')
})

test('reset drops an override from the chosen scope only', () => {
  expect(overridden(ROLE, 'user')).toBe(true)
  expect(overridden(ROLE, 'project')).toBe(false)
  const d = reset(edit(newDraft(), ROLE, 'Scribe'), ROLE)
  expect(d.edits).toEqual({})
  expect(d.resets).toEqual(['roles.draft'])
})

test('save arguments carry the scope, the edits and the resets', () => {
  let d = edit(newDraft('project'), GATE, '80000')
  d = edit(d, NOISY, 'make, ninja')
  d = reset(d, ROLE)
  expect(saveArgs(d)).toEqual(['settings', '--scope', 'project', '--set', 'gate.read_min_bytes=80000',
    '--set', 'filter.noisy_commands=make, ninja', '--reset', 'roles.draft'])
})

test('settings fall into their groups', () => {
  const g = grouped([ON, GATE, NOISY, ROLE, row({ key: 'tune.min_runs' })])
  expect(g.map(x => x.title)).toEqual(['Switches', 'Read gate', 'Output filter', 'Status line names', 'Tuning'])
})

test('where a value comes from', () => {
  expect(sourceText(GATE)).toBe('default')
  expect(sourceText(ROLE)).toBe('set for all projects')
  expect(sourceText(row({ key: 'enabled', source: 'environment (ORCHESTRA=off)' }))).toBe('set by ORCHESTRA=off')
})

test('an unusual model stays choosable', () => {
  expect(modelOptions('claude-haiku-4-5')[0]).toEqual({ value: 'claude-haiku-4-5' })
  expect(modelOptions('claude-haiku-5-5').filter(o => o.value === 'claude-haiku-5-5').length).toBe(1)
})
