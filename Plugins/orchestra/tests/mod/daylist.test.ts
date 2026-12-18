import { expect, test } from 'claude-code/testing'

import { dateOf, dayKey, newest, newestFirst, splitToday, startOfDay } from '../../app/src/views/dayList'

const now = new Date(2026, 11, 17, 15)
const at = (day: number, hour = 12) => new Date(2026, 11, day, hour)

test('dayKey: local year-month-day, zero padded', () => {
  expect(dayKey(new Date(2026, 0, 5, 23, 59))).toBe('2026-01-05')
  expect(dayKey(at(17))).toBe('2026-12-17')
})

test('startOfDay: local midnight', () => {
  const d = startOfDay(at(17, 18))
  expect(d.getHours()).toBe(0)
  expect(dayKey(d)).toBe('2026-12-17')
})

test('dateOf: a date, or undefined', () => {
  expect(dateOf('')).toBe(undefined)
  expect(dateOf(undefined)).toBe(undefined)
  expect(dateOf('not a date')).toBe(undefined)
  expect(dayKey(dateOf(at(3).toISOString())!)).toBe('2026-12-03')
})

test('splitToday: today is recent, everything else including undated is previous', () => {
  const items = [
    { id: 'a', t: at(17, 1) },
    { id: 'b', t: at(16, 23) },
    { id: 'c', t: undefined },
    { id: 'd', t: at(17, 23) },
  ]
  const { recent, previous } = splitToday(items, x => x.t, now)
  expect(recent.map(x => x.id)).toEqual(['a', 'd'])
  expect(previous.map(x => x.id)).toEqual(['b', 'c'])
})

test('newestFirst: newest first, undated last, equal dates keep their order', () => {
  const items = [
    { id: 'a', t: at(15) },
    { id: 'b', t: undefined },
    { id: 'c', t: at(17) },
    { id: 'd', t: at(15) },
  ]
  expect(newestFirst(items, x => x.t).map(x => x.id)).toEqual(['c', 'a', 'd', 'b'])
  expect(items.map(x => x.id)).toEqual(['a', 'b', 'c', 'd'])
})

test('newest: the latest date, or undefined', () => {
  expect(dayKey(newest([at(3), undefined, at(9)], x => x)!)).toBe('2026-12-09')
  expect(newest([undefined], x => x)).toBe(undefined)
  expect(newest([] as Date[], x => x)).toBe(undefined)
})

test('splitToday: no items', () => {
  const { recent, previous } = splitToday([] as Date[], x => x, now)
  expect(recent).toEqual([])
  expect(previous).toEqual([])
})
