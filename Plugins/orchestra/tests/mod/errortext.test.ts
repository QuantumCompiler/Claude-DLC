import { expect, test } from 'claude-code/testing'

import { errorText } from '../../app/src/errorText'

test('a network failure says the page server did not answer', () => {
  for (const m of ['Failed to fetch', 'NetworkError when attempting to fetch resource.', 'Load failed', 'TypeError: x']) {
    const text = errorText(m)
    expect(text).toContain("Orchestra's page server did not answer.")
    expect(text).toContain('Press Retry')
    expect(text).toContain('close and reopen Orchestra')
  }
})

test('an API error is given as the server worded it', () => {
  expect(errorText("Orchestra could not build this page (KeyError: 'orchestra').")).toBe(
    "Orchestra could not build this page: Orchestra could not build this page (KeyError: 'orchestra').")
  expect(errorText('status 404')).toBe('Orchestra could not build this page: status 404')
})

test('a very long message keeps its first sentence', () => {
  const long = 'The first thing went wrong. ' + 'More detail. '.repeat(40)
  expect(errorText(long)).toBe('Orchestra could not build this page: The first thing went wrong.')
})
