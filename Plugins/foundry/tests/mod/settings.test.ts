import { expect, test } from 'claude-code/testing'

import { parseArgs } from '../../src/args'

test('/cr settings opens Settings', () => {
  expect(parseArgs('settings').settings).toBe(true)
})

test('/cr store opens the Store', () => {
  expect(parseArgs('store').store).toBe(true)
  expect(parseArgs('store').mode).toBe(undefined)
})
