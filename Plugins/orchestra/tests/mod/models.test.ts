import { expect, test } from 'claude-code/testing'

import { modelForArgs, namedModel, notSet, ranAsAsked, setsModel, shortName } from '../../src/models'

test('only new agents of these plugins get a model', () => {
  for (const plugin of ['orchestra', 'foundry', 'charter', 'atelier', 'compass']) {
    expect(setsModel({ subagentType: `${plugin}:draft` })).toBe(true)
  }
  expect(setsModel({ subagentType: 'Explore' })).toBe(false)
  expect(setsModel({ subagentType: 'other:draft' })).toBe(false)
  expect(setsModel({ subagentType: 'foundry:draft', fork: true })).toBe(false)
  expect(setsModel({ subagentType: 'foundry:draft', resume: { agentId: 'a' } })).toBe(false)
})

test('the question and its answer', () => {
  expect(modelForArgs('foundry:draft', undefined)).toEqual(['model-for', '--agent', 'foundry:draft'])
  expect(modelForArgs('foundry:draft', 'opus')).toEqual(['model-for', '--agent', 'foundry:draft', '--model', 'opus'])
  expect(namedModel('{"model": "claude-sonnet-9-1", "wanted": "sonnet", "pinned": false}')).toBe('claude-sonnet-9-1')
  expect(namedModel('{"model": null, "wanted": "inherit", "pinned": false}')).toBeUndefined()
  expect(() => namedModel('Traceback')).toThrow()
})

test('a dated id of the model asked counts', () => {
  expect(ranAsAsked('claude-haiku-9-1', 'claude-haiku-9-1-20991001')).toBe(true)
  expect(ranAsAsked('claude-sonnet-9-1[1m]', 'claude-sonnet-9-1')).toBe(true)
  expect(ranAsAsked('claude-sonnet-9-1', 'claude-sonnet-9')).toBe(false)
})

test('a model that was not set is said by name', () => {
  expect(shortName('claude-sonnet-9-1')).toBe('Sonnet 9.1')
  expect(shortName('claude-haiku-9-20991001')).toBe('Haiku 9')
  expect(shortName('opus')).toBe('Opus')
  expect(notSet('foundry:draft')).toBe("Orchestra could not set the model for foundry:draft; it runs Claude Code's own choice.")
  expect(notSet('foundry:draft', 'claude-sonnet-9-1', 'claude-opus-9')).toContain('(Opus 9, not Sonnet 9.1)')
})
