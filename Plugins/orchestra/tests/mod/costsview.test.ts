import { expect, test } from 'claude-code/testing'

import {
  byProject,
  groupByDay,
  perDay,
  projectName,
  sortSessions,
  splitRecent,
  stackOrder,
  tokens,
  usd,
} from '../../app/src/views/costsView'
import type { Session } from '../../app/src/views/costsView'

const at = (day: number, hour = 12) => new Date(2026, 11, day, hour).toISOString()

const session = (id: string, over: Partial<Session> = {}): Session => ({
  session: id,
  project: 'alpha',
  start: at(17),
  total_usd: 1,
  by_model_usd: { 'claude-opus-5-5': 1 },
  by_agent: {},
  by_kind_usd: {},
  ...over,
})

test('usd: one format, a hint under half a cent, strings accepted', () => {
  expect(usd(1234.5)).toBe('$1,234.50')
  expect(usd('12.346')).toBe('$12.35')
  expect(usd(0)).toBe('$0.00')
  expect(usd(0.004)).toBe('<$0.01')
  expect(usd('0.001')).toBe('<$0.01')
})

test('tokens: compact counts', () => {
  expect(tokens(842)).toBe('842')
  expect(tokens(12400)).toBe('12.4k')
  expect(tokens('8200000')).toBe('8.2M')
  expect(tokens(1.3e9)).toBe('1.3B')
})

test('stackOrder: top three by total, the rest folded into Other', () => {
  const totals = { a: 5, b: 4, c: 3, d: 2, e: 1 }
  expect(stackOrder(Object.keys(totals), totals)).toEqual([
    { key: 'a', label: 'a' },
    { key: 'b', label: 'b' },
    { key: 'c', label: 'c' },
    { key: 'other', label: 'Other' },
  ])
  expect(stackOrder(['a', 'b'], totals)).toHaveLength(2)
})

test('projectName: name, last folder of the path, unknown', () => {
  expect(projectName(session('a', { name: 'atlas', project: '/work/other' }))).toBe('atlas')
  expect(projectName(session('a', { project: '/work/repos/atlas/' }))).toBe('atlas')
  expect(projectName(session('a', { project: '/work/repos/atlas' }))).toBe('atlas')
  expect(projectName(session('a', { project: undefined }))).toBe('unknown project')
})

test('perDay: starts at the first day with spend, at least seven days, ending on the newest', () => {
  const columns = perDay(
    [
      session('a', { start: at(17), by_model_usd: { 'claude-opus-5-5': '2', 'claude-sonnet-5-5': 1 } }),
      session('b', { start: at(10), by_model_usd: { 'claude-opus-5-5': 0.5 } }),
    ],
    'model',
  )
  expect(columns).toHaveLength(8)
  expect(columns[7].label).toBe('17')
  expect(columns[7].parts).toEqual({ 'opus-5-5': 2, 'sonnet-5-5': 1 })
  expect(columns[0].label).toBe('10')
  expect(columns[0].parts).toEqual({ 'opus-5-5': 0.5 })
  expect(columns[1].parts).toEqual({})
  expect(perDay([], 'model')).toEqual([])
})

test('perDay: a single day still gets seven columns, the range never passes fourteen', () => {
  expect(perDay([session('a')], 'model')).toHaveLength(7)
  const columns = perDay([session('a'), session('b', { start: at(4) }), session('c', { start: at(1) })], 'model')
  expect(columns).toHaveLength(14)
  expect(columns[0].label).toBe('4')
})

test('perDay: by project, an unnamed project is unknown', () => {
  const columns = perDay([session('a', { project: undefined, total_usd: '3' })], 'project')
  expect(columns[columns.length - 1].parts).toEqual({ 'unknown project': 3 })
})

test('byProject: sorted by cost, string money, no-figure sessions count zero', () => {
  const rows = byProject([
    session('a', { project: 'small', total_usd: '1' }),
    session('b', { project: 'big', total_usd: '5' }),
    session('c', { project: 'big', total_usd: 2 }),
    session('d', { project: 'broken', error: 'unreadable', total_usd: 9 }),
  ])
  expect(rows.map(r => r.label)).toEqual(['big', 'small'])
  expect(rows[0].value).toBe(7)
  expect(rows[0].color).toBe(0)
  expect(rows[1].color).toBe(1)
})

test('sortSessions: by cost and by started, without changing the input', () => {
  const list = [
    session('a', { total_usd: 1, start: at(15) }),
    session('b', { total_usd: '3', start: at(16) }),
    session('c', { total_usd: 2, start: at(17) }),
  ]
  expect(sortSessions(list, 'cost', 'desc').map(s => s.session)).toEqual(['b', 'c', 'a'])
  expect(sortSessions(list, 'cost', 'asc').map(s => s.session)).toEqual(['a', 'c', 'b'])
  expect(sortSessions(list, 'started', 'desc').map(s => s.session)).toEqual(['c', 'b', 'a'])
  expect(list.map(s => s.session)).toEqual(['a', 'b', 'c'])
})

test('groupByDay: headings and day totals', () => {
  const now = new Date(2026, 11, 18, 12)
  const groups = groupByDay(
    [
      session('a', { start: at(18), total_usd: 2 }),
      session('b', { start: at(18, 9), total_usd: '3' }),
      session('c', { start: at(17), total_usd: 1 }),
      session('d', { start: at(10), total_usd: 1 }),
    ],
    now,
  )
  expect(groups.map(g => g.heading)).toEqual(['Today', 'Yesterday', 'Thu, Dec 10'])
  expect(groups[0].total).toBe(5)
  expect(groups[0].sessions).toHaveLength(2)
})

test('splitRecent: today is Recent, the rest Previous', () => {
  const now = new Date(2026, 11, 18, 12)
  const { recent, previous } = splitRecent(
    [session('a', { start: at(18) }), session('b', { start: at(17) })],
    now,
  )
  expect(recent.map(s => s.session)).toEqual(['a'])
  expect(previous.map(s => s.session)).toEqual(['b'])
})
