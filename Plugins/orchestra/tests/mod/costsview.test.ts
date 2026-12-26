import { expect, test } from 'claude-code/testing'

import { formatDay as dayLabel, formatTokens as tokens, formatUsd as usd } from '../../app/vendor/ink/react/format'
import { busiestDay, busiestModel, byModel, byModelName, byProject, estMark, figureIn, kindsByModelName, kindTotals, mainModelIn, modelCount, modelName, perDay, projectName, splitRecent, stackOrder, totalsBy, usageTokens } from '../../app/src/views/costsView'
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
  expect(columns[7]!.label).toBe('17')
  expect(columns[7]!.parts).toEqual({ 'Opus 5.5': 2, 'Sonnet 5.5': 1 })
  expect(columns[0]!.label).toBe('10')
  expect(columns[0]!.parts).toEqual({ 'Opus 5.5': 0.5 })
  expect(columns[1]!.parts).toEqual({})
  expect(perDay([], 'model')).toEqual([])
})

test('perDay: a single day still gets seven columns, the range never passes fourteen', () => {
  expect(perDay([session('a')], 'model')).toHaveLength(7)
  const columns = perDay([session('a'), session('b', { start: at(4) }), session('c', { start: at(1) })], 'model')
  expect(columns).toHaveLength(14)
  expect(columns[0]!.label).toBe('4')
})

test('perDay: by project, an unnamed project is unknown', () => {
  const columns = perDay([session('a', { project: undefined, total_usd: '3' })], 'project')
  expect(columns[columns.length - 1]!.parts).toEqual({ 'unknown project': 3 })
})

test('byProject: sorted by cost, string money, no-figure sessions count zero', () => {
  const rows = byProject([
    session('a', { project: 'small', total_usd: '1' }),
    session('b', { project: 'big', total_usd: '5' }),
    session('c', { project: 'big', total_usd: 2 }),
    session('d', { project: 'broken', error: 'unreadable', total_usd: 9 }),
  ])
  expect(rows.map(r => r.label)).toEqual(['big', 'small'])
  expect(rows[0]!.value).toBe(7)
  expect(rows[0]!.color).toBe(0)
  expect(rows[1]!.color).toBe(1)
})

test('estMark: a dollar figure with an estimated call in it is marked, tokens never are', () => {
  const guessed = session('a', { estimated_calls: 2 })
  expect(estMark([session('b'), guessed])).toBe(' est.')
  expect(estMark([session('b')])).toBe('')
  expect(estMark([guessed], 'usage')).toBe('')
  expect(estMark([session('c', { estimated_calls: 1, error: 'unreadable' })])).toBe('')
})

test('dayLabel: Today, Yesterday, else the short date', () => {
  const now = new Date(2026, 11, 18, 12)
  expect(dayLabel(new Date(2026, 11, 18, 9), now)).toBe('Today')
  expect(dayLabel(new Date(2026, 11, 17, 9), now)).toBe('Yesterday')
  expect(dayLabel(new Date(2026, 11, 10, 9), now)).toBe('Thu, Dec 10')
})

const counted = (id: string, over: Partial<Session> = {}): Session => session(id, {
  tokens_by_kind: { input: 100, cache_write_5m: 20, cache_write_1h: 10, cache_read: 800, output: 70, web_searches: 2 },
  tokens_by_model_kind: {
    'claude-opus-5-5': { input: 60, output: 50, cache_read: 500, cache_write: 20 },
    'claude-haiku-5-5': { input: 40, output: 20, cache_read: 300, cache_write: 10 },
  },
  ...over,
})

test('usage: tokens counted, web searches left out, errors without counts have none', () => {
  expect(usageTokens(counted('a'))).toBe(1000)
  expect(figureIn(counted('a'), 'usage')).toBe(1000)
  expect(figureIn(counted('a', { total_usd: 3 }), 'api')).toBe(3)
  const failed = session('b', { error: 'unknown model', total_usd: undefined })
  expect(figureIn(failed, 'usage')).toBeUndefined()
  expect(figureIn(failed, 'api')).toBeUndefined()
  // an error row the ledger could still count shows its tokens in Usage, and no figure in API
  expect(figureIn(counted('c', { error: 'x' }), 'usage')).toBe(1000)
  expect(figureIn(counted('c', { error: 'x' }), 'api')).toBeUndefined()
})

test('usage: per day and by model are stacked by tokens', () => {
  const sessions = [counted('a'), counted('b', { start: at(16) })]
  expect(totalsBy(sessions, 'model', 'usage')).toEqual({ 'Opus 5.5': 1260, 'Haiku 5.5': 740 })
  const days = perDay(sessions, 'model', 14, 'usage')
  expect(days[days.length - 1]!.parts['Opus 5.5']).toBe(630)
  expect(byModel(sessions, 'usage').map(r => r.label)).toEqual(['Opus 5.5', 'Haiku 5.5'])
  expect(byProject(sessions, 'usage')[0]!.value).toBe(2000)
})

test('usage: kind totals fold the two cache-write sizes, busiest model and day', () => {
  const sessions = [counted('a'), counted('b', { start: at(16), tokens_by_kind: { input: 1, output: 1, cache_read: 0, cache_write_5m: 0, cache_write_1h: 0 } })]
  expect(kindTotals(sessions)).toEqual({ input: 101, output: 71, cache_read: 800, cache_write: 30 })
  expect(busiestModel(sessions, 'usage')).toBe('Opus 5.5')
  expect(busiestDay(sessions, 'usage')?.total).toBe(1000)
  expect(mainModelIn(counted('a'), 'usage')).toBe('claude-opus-5-5')
})

test('modelName: ids, aliases and display names', () => {
  expect(modelName('claude-opus-5-6')).toBe('Opus 5.6')
  expect(modelName('claude-haiku-4-5-20251001')).toBe('Haiku 4.5')
  expect(modelName('claude-3-5-sonnet-20241022')).toBe('Sonnet 3.5')
  expect(modelName('us.anthropic.claude-sonnet-5-6')).toBe('Sonnet 5.6')
  expect(modelName('claude-nova-7')).toBe('Nova 7')
  expect(modelName('sonnet[1m]')).toBe('Sonnet')
  expect(modelName('Claude Opus 5.6')).toBe('Opus 5.6')
  expect(modelName('inherit')).toBe('inherit')
  expect(modelName('<synthetic>')).toBe('<synthetic>')
})

test('models with one name are one row: a dated and an undated id add up', () => {
  const two = { 'claude-haiku-4-5': '2', 'claude-haiku-4-5-20251001': 2, 'claude-opus-5-5': 3 }
  expect(byModelName(two)).toEqual({ 'Haiku 4.5': 4, 'Opus 5.5': 3 })
  expect(kindsByModelName({ 'claude-haiku-4-5': { input: 1 }, 'claude-haiku-4-5-20251001': { input: 2, output: 3 } })).toEqual({ 'Haiku 4.5': { input: 3, output: 3 } })
  const s = session('a', { by_model_usd: two })
  expect(totalsBy([s], 'model')).toEqual({ 'Haiku 4.5': 4, 'Opus 5.5': 3 })
  expect(modelCount(s)).toBe(2)
  expect(mainModelIn(s, 'api')).toBe('claude-haiku-4-5')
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
