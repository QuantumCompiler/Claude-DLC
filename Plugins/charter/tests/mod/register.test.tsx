import { expect, test } from 'claude-code/testing'

import {
  BROWSER, LABEL, STALE_LABEL, addressOf, addressToast, answerText, configPath, failureReason, failureToast,
  labelFor, serveArgs, statusArgs, tabFor,
} from '../../src/atlas'

// What the browser pane's tabs_context answers: JSON, then a line of prose.
const TABS = `{
  "browserOpen": true,
  "tabs": [
    {
      "tabId": "t1",
      "origin": "http://127.0.0.1:4317",
      "isActive": true
    }
  ]
}
The Browser pane is displayed.`

test('the settings file is the project\'s .claude/charter/atlas.json: no button without it', () => {
  expect(configPath('/work/acme')).toBe('/work/acme/.claude/charter/atlas.json')
  expect(configPath('/work/acme/')).toBe('/work/acme/.claude/charter/atlas.json')
})

test('the label is current unless status prints a line starting stale', () => {
  expect(labelFor('current\n')).toBe(LABEL)
  expect(labelFor('never published')).toBe(LABEL)
  expect(labelFor('current; the tracker was not checked')).toBe(LABEL)
  expect(labelFor('stale: queue changed')).toBe(STALE_LABEL)
  expect(labelFor('stale: git tags changed; the tracker was not checked\n')).toBe('◆ Atlas · stale')
  expect(LABEL).toBe('◆ Atlas')
})

test('the commands pass the config and the plugin data folder', () => {
  expect(statusArgs('/work/acme', '/data')).toEqual([
    'status', '--config', '/work/acme/.claude/charter/atlas.json', '--root', '/work/acme', '--data', '/data',
  ])
  const serve = serveArgs('/work/acme', '/data')
  expect(serve.slice(0, 2)).toEqual(['serve', '--background'])
  expect(serve).toContain('--data')
  expect(serve).toContain('/work/acme/.claude/charter/atlas.json')
})

test('a press opens the printed 127.0.0.1 address in the pane', () => {
  const url = addressOf('http://127.0.0.1:4317/index.html\n')
  expect(url).toBe('http://127.0.0.1:4317/index.html')
  expect(addressOf('noise\nhttp://127.0.0.1:9/index.html')).toBe('http://127.0.0.1:9/index.html')
  expect(addressOf('http://example.com/index.html')).toBeUndefined()
  expect(tabFor(TABS, url as string)).toBe('t1')
  expect(tabFor(TABS, 'http://127.0.0.1:9999/index.html')).toBeUndefined()
  expect(BROWSER.start).toBe('mcp__Claude_Browser__preview_start')
  expect(answerText({ result: [{ type: 'text', text: 'a' }, { type: 'text', text: 'b' }] })).toBe('a\nb')
})

test('without a browser pane the toast shows the address', () => {
  expect(addressToast('http://127.0.0.1:4317/index.html')).toBe('Atlas preview: http://127.0.0.1:4317/index.html')
})

test('a failure is a toast with the reason', () => {
  const reason = failureReason(1, '', '/work/acme/atlas/index.html is not there; build first\n')
  expect(reason).toBe('/work/acme/atlas/index.html is not there; build first')
  expect(failureToast(reason)).toContain('is not there; build first')
  expect(failureReason(1, '', '')).toBe('atlas.py exited 1')
  expect(failureReason(1, 'out line\n', '')).toBe('out line')
  expect(failureToast('Charter needs Python 3')).toBe('Could not open the Atlas: Charter needs Python 3')
})
