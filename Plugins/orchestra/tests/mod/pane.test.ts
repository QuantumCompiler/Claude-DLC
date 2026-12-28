import { expect, test } from 'claude-code/testing'

import { answerText, originOf, tabFor } from '../../src/pane'

// What the browser pane's tabs_context answers: JSON, then a line of prose.
const TABS = `{
  "browserOpen": true,
  "tabs": [
    {
      "tabId": "t1",
      "origin": "https://example.com",
      "isActive": false
    },
    {
      "tabId": "t2",
      "origin": "http://127.0.0.1:4317",
      "isActive": true
    }
  ]
}
The Browser pane is displayed.`

test('the tab already on the app is found by its origin', () => {
  expect(tabFor(TABS, 'http://127.0.0.1:4317/?t=abc#/settings')).toBe('t2')
  expect(tabFor(TABS, 'http://127.0.0.1:9999/')).toBeUndefined()
  expect(tabFor('{\n  "browserOpen": false,\n  "tabs": []\n}\nNot open yet.', 'http://127.0.0.1:4317/')).toBeUndefined()
  expect(tabFor('not json', 'http://127.0.0.1:4317/')).toBeUndefined()
})

test('a new one-time link reuses the tab on the app', () => {
  expect(tabFor(TABS, 'http://127.0.0.1:4317/?k=1.a.b#/settings')).toBe('t2')
  expect(tabFor(TABS, 'http://127.0.0.1:4317/?k=2.c.d')).toBe('t2')
  expect(tabFor(TABS, 'http://127.0.0.1:4317/orchestra')).toBe('t2')
})

test('origins and answers', () => {
  expect(originOf('HTTP://127.0.0.1:4317/x?y#z')).toBe('http://127.0.0.1:4317')
  expect(originOf('file:///tmp/a')).toBeUndefined()
  expect(answerText({ text: 'a' })).toBe('a')
  expect(answerText({ result: [{ type: 'text', text: 'a' }, { type: 'text', text: 'b' }] })).toBe('a\nb')
  expect(answerText({ deny: 'no' })).toBe('')
})
