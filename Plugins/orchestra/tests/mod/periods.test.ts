import { expect, test } from 'claude-code/testing'

import { PERIODS, periodColumns, periodNote, periodTitle } from '../../app/src/views/costsView'
import type { Session } from '../../app/src/views/costsView'
import { asPeriod } from '../../app/src/unitLogic'

const when = (y: number, mo: number, d: number, h = 12, mi = 0) => new Date(y, mo - 1, d, h, mi).toISOString()

const session = (id: string, start: string | undefined, usd = 1, over: Partial<Session> = {}): Session => ({
  session: id,
  project: 'alpha',
  start,
  total_usd: usd,
  by_model_usd: { 'claude-opus-5-5': usd },
  by_agent: {},
  by_kind_usd: {},
  ...over,
})

const total = (parts: Record<string, number>) => Object.values(parts).reduce((a, b) => a + b, 0)

test('periods: the five units, their caps and the setting reader', () => {
  expect(PERIODS.map(p => [p.value, p.label, p.cap])).toEqual([
    ['year', 'Years', 5], ['month', 'Months', 12], ['day', 'Days', 14], ['hour', 'Hours', 24], ['run', 'Per run', 30],
  ])
  expect(asPeriod('hour')).toBe('hour')
  expect(asPeriod('week')).toBe('day')
  expect(asPeriod(undefined)).toBe('day')
})

test('periodTitle and periodNote follow the unit and the period', () => {
  expect(periodTitle('day', 'api')).toBe('Cost per day')
  expect(periodTitle('hour', 'usage')).toBe('Tokens per hour')
  expect(periodTitle('run', 'api')).toBe('Cost per run')
  expect(periodTitle('year', 'usage')).toBe('Tokens per year')
  expect(periodNote('hour')).toBe('Showing the latest 24 hours.')
  expect(periodNote('run')).toBe('Showing the latest 30 runs.')
})

test('year: five consecutive years ending at the newest, across a year boundary', () => {
  const cols = periodColumns([session('a', when(2025, 12, 31)), session('b', when(2026, 1, 1))], 'model', 'year')
  expect(cols.map(c => c.label)).toEqual(['2022', '2023', '2024', '2025', '2026'])
  expect(total(cols[3]!.parts)).toBe(1)
  expect(total(cols[4]!.parts)).toBe(1)
  expect(total(cols[0]!.parts)).toBe(0)
})

test('month: twelve months, the year in the long label, across a year boundary', () => {
  const cols = periodColumns([session('a', when(2025, 12, 31)), session('b', when(2026, 1, 2))], 'model', 'month')
  expect(cols).toHaveLength(12)
  expect(cols[11]!.label).toBe('Jan')
  expect(cols[11]!.longLabel).toBe('Jan 2026')
  expect(cols[10]!.label).toBe('Dec')
  expect(cols[10]!.longLabel).toBe('Dec 2025')
  expect(total(cols[10]!.parts)).toBe(1)
  expect(total(cols[11]!.parts)).toBe(1)
  expect(cols[0]!.label).toBe('Feb')
})

test('hour: 24 consecutive hours across midnight, empty ones kept', () => {
  const cols = periodColumns([session('a', when(2026, 12, 17, 23, 30)), session('b', when(2026, 12, 18, 1, 5), 2)], 'model', 'hour')
  expect(cols).toHaveLength(24)
  expect(cols[23]!.label).toBe('1')
  expect(total(cols[23]!.parts)).toBe(2)
  expect(cols[21]!.label).toBe('23')
  expect(total(cols[21]!.parts)).toBe(1)
  expect(total(cols[22]!.parts)).toBe(0)
  expect(cols[23]!.longLabel).toContain('Fri, Dec 18')
})

test('day: keeps the existing perDay behaviour', () => {
  const cols = periodColumns([session('a', when(2026, 12, 17))], 'model', 'day')
  expect(cols).toHaveLength(7)
  expect(cols[6]!.label).toBe('17')
})

test('run: the newest 30 sessions, oldest to newest, one column each', () => {
  const sessions = Array.from({ length: 35 }, (_, i) => session('s' + i, when(2026, 12, 1, 0, i), i + 1))
  const cols = periodColumns(sessions.slice().reverse(), 'model', 'run')
  expect(cols).toHaveLength(30)
  expect(cols[0]!.label).toBe('1')
  expect(cols[29]!.label).toBe('30')
  expect(total(cols[0]!.parts)).toBe(6)
  expect(total(cols[29]!.parts)).toBe(35)
  expect(cols[29]!.longLabel.replace(/\s/g, ' ')).toBe('alpha · Dec 1, 12:34 AM')
})

test('run: skips errors, zero values and sessions without a time', () => {
  const sessions = [
    session('a', when(2026, 12, 17, 9)),
    session('b', when(2026, 12, 17, 10), 0, { error: 'boom', total_usd: null }),
    session('c', when(2026, 12, 17, 11), 0),
    session('d', undefined),
  ]
  const cols = periodColumns(sessions, 'model', 'run')
  expect(cols).toHaveLength(1)
  expect(total(cols[0]!.parts)).toBe(1)
})

test('usage mode counts tokens, not dollars', () => {
  const s = session('a', when(2026, 12, 17), 9, { tokens_by_kind: { input: 10, output: 5, cache_read: 0, cache_write_5m: 0, cache_write_1h: 0 } as never, tokens_by_model_kind: { 'claude-opus-5-5': { input: 10, output: 5 } } })
  const cols = periodColumns([s], 'model', 'month', 'usage')
  expect(total(cols[11]!.parts)).toBe(15)
})

test('no sessions with a time gives no columns', () => {
  for (const p of ['year', 'month', 'day', 'hour', 'run'] as const) expect(periodColumns([session('a', undefined)], 'model', p)).toEqual([])
})
