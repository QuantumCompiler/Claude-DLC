import { expect, test } from 'claude-code/testing'

import { MOBILE_READ_MS, dollars, mobileLines, mobileStale, runningText } from '../../src/mobile'
import type { MobileState } from '../../src/mobile'

const state = (over: Partial<MobileState> = {}): MobileState => ({
  phone: { on: true, port: 8377, addresses: ['http://my-mac.local:8377', 'http://192.168.1.5:8377'] },
  runs: { running: 1, last: [{ title: 'Add tabs', result: 'pass', started: '2026-12-13T10:00:00Z' }] },
  cost: { usd: 1.254 },
  error: null,
  ...over,
})

test('dollars: two places, and a hint under a cent', () => {
  expect(dollars(1.254)).toBe('$1.25')
  expect(dollars(0)).toBe('$0.00')
  expect(dollars(0.004)).toBe('<$0.01')
})

test('runningText says how many are going', () => {
  expect(runningText(0)).toBe('Nothing is running now')
  expect(runningText(1)).toBe('1 run is running now')
  expect(runningText(3)).toBe('3 runs are running now')
})

test('the summary is read at most once every 20 seconds', () => {
  expect(mobileStale(undefined, 1000)).toBe(true)
  expect(mobileStale(1000, 1000 + MOBILE_READ_MS - 1)).toBe(false)
  expect(mobileStale(1000, 1000 + MOBILE_READ_MS)).toBe(true)
  expect(mobileStale(5000, 1000)).toBe(true) // the clock went back
})

test('phone on: a link for each address, and where the code is', () => {
  const lines = mobileLines(state(), undefined)
  expect(lines.filter(l => l.kind === 'link')).toEqual([
    { kind: 'link', url: 'http://my-mac.local:8377', text: 'http://my-mac.local:8377' },
    { kind: 'link', url: 'http://192.168.1.5:8377', text: 'http://192.168.1.5:8377' },
  ])
  const text = lines.map(l => l.text).join('\n')
  expect(text).toContain('The code is on your Mac: /orchestra:info.')
  expect(text).toContain('1 run is running now.')
  expect(text).toContain('Add tabs: pass')
  expect(text).toContain('Cost of recent sessions: $1.25')
})

test('phone off: says where to turn it on, with no link', () => {
  const lines = mobileLines(state({ phone: { on: false, port: 0, addresses: [] } }), undefined)
  expect(lines.some(l => l.kind === 'link')).toBe(false)
  expect(lines[0]?.text).toContain('Open on your phone')
  expect(lines[0]?.text).toContain('/orchestra:create settings')
})

test('a summary that could not be read says why', () => {
  expect(mobileLines(undefined, undefined)[0]?.text).toBe('Reading the summary…')
  expect(mobileLines(undefined, 'no python')[0]?.text).toBe('Could not read the summary: no python')
  const broken = mobileLines(state({ error: 'bad settings' }), undefined)
  expect(broken[broken.length - 1]?.text).toBe('Could not read the summary: bad settings')
})
