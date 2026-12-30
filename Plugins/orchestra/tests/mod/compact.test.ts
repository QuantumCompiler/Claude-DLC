import { expect, test } from 'claude-code/testing'

import { overWindow, windowChange } from '../../src/compact'

test('windowChange: a role gets its number', () => {
  expect(windowChange(400000, undefined, undefined)).toEqual({ value: '400000' })
  expect(windowChange(400000, '400000', '400000')).toBeUndefined()
})

test('windowChange: a changed number is taken, up or down', () => {
  expect(windowChange(100000, '400000', '400000')).toEqual({ value: '100000' })
  expect(windowChange(500000, '400000', '400000')).toEqual({ value: '500000' })
})

test('windowChange: a value the user set wins', () => {
  expect(windowChange(400000, '200000', undefined)).toBeUndefined()
  expect(windowChange(400000, '200000', '400000')).toBeUndefined()
  expect(windowChange(0, '200000', '400000')).toBeUndefined()
})

test('windowChange: Claude\'s own, or no role, sets nothing and unsets only what Orchestra set', () => {
  expect(windowChange(0, undefined, undefined)).toBeUndefined()
  expect(windowChange(0, '400000', '400000')).toEqual({ value: undefined })
})

test('overWindow: names the role, the number and the window', () => {
  expect(overWindow('lead', 400000, 200000)).toContain('the window (200000) is used')
})
