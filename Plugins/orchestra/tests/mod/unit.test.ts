import { expect, test } from 'claude-code/testing'

import { formatTokens as tokens, formatUsd as usd } from '../../app/vendor/ink/react/format'
import { NO_PLAN_LIMITS, STALE_SECONDS, ago, asOf, asUnit, formatCostWith, limitLines, measure, resetsText } from '../../app/src/unitLogic'

const fmt = { usd, tokens }

test('formatCost: dollars in API, compact tokens in Usage, never a dollar sign in Usage', () => {
  expect(formatCostWith(fmt, 1234.5, 'api')).toBe('$1,234.50')
  expect(formatCostWith(fmt, 12400, 'usage')).toBe('12.4k')
  expect(formatCostWith(fmt, '8200000', 'usage')).toBe('8.2M')
  expect(formatCostWith(fmt, 0.004, 'usage')).not.toContain('$')
})

test('asUnit: anything but usage is api', () => {
  expect(asUnit('usage')).toBe('usage')
  expect(asUnit('api')).toBe('api')
  expect(asUnit(undefined)).toBe('api')
  expect(asUnit('dollars')).toBe('api')
})

test('measure: the word a title uses', () => {
  expect(measure('api')).toBe('cost')
  expect(measure('usage')).toBe('tokens')
})

test('ago and asOf', () => {
  expect(ago(30)).toBe('under a minute')
  expect(ago(180)).toBe('3 min')
  expect(ago(7800)).toBe('2 h 10 min')
  expect(asOf(180)).toBe('as of 3 min ago')
  expect(asOf(STALE_SECONDS + 600)).toBe('last seen 40 min ago, may be out of date')
  expect(asOf(undefined)).toBe('')
})

test('resetsText: a countdown within a day, a weekday and time after', () => {
  const now = new Date(2026, 11, 14, 8, 0)
  const soon = now.getTime() / 1000 + 2 * 3600 + 10 * 60
  expect(resetsText(soon, now)).toBe('resets in 2 h 10 min')
  const later = new Date(2026, 11, 21, 9, 0).getTime() / 1000
  expect(resetsText(later, now)).toBe('resets Mon 9:00 AM')
})

test('limitLines: a missing window is left out, nothing is invented', () => {
  const now = new Date(2026, 11, 14, 8, 0)
  const t = now.getTime() / 1000
  const lines = limitLines({ available: true, five_hour: { used_percentage: 42, resets_at: t + 7800 } }, now)
  expect(lines.map(l => l.key)).toEqual(['five_hour'])
  expect(lines[0]!.text).toBe('5-hour limit 42% used, resets in 2 h 10 min')
  expect(limitLines({ available: false }, now)).toEqual([])
  expect(limitLines(null, now)).toEqual([])
  expect(NO_PLAN_LIMITS).toContain('No plan-limit data yet.')
})
