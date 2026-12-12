import { expect, test } from 'claude-code/testing'

import { parseArgs } from '../../src/args'
import { edit, newDraft, options, pending, reset, saveArgs, shown, skillOn, toggleSkill } from '../../src/settings'
import type { Row, Skill } from '../../src/settings'

const OUTPUT: Row = { key: 'output', kind: 'choice', value: 'session', default: 'session', set: false, options: ['session', 'md', 'pr'] }
const HOSTS: Row = { key: 'gitlab_hosts', kind: 'list', value: ['git.a.example'], default: [], set: true, options: null }

function skill(name: string, over: Partial<Skill> = {}): Skill {
  return { name, applies: '', local: false, file_enabled: true, on: true, ...over }
}
const SKILLS = [skill('bugs'), skill('security', { on: false }), skill('mine', { local: true, file_enabled: false, on: false })]

test('/cr settings opens the pane', () => {
  expect(parseArgs('settings').settings).toBe(true)
})

test('edits come back to nothing when undone', () => {
  let d = edit(newDraft(), OUTPUT, 'md')
  expect(pending(d)).toBe(1)
  d = edit(d, OUTPUT, 'session')
  expect(pending(d)).toBe(0)
  expect(shown(HOSTS, d)).toBe('git.a.example')
})

test('choices carry readable labels and keep an unusual current value', () => {
  expect(options(OUTPUT, 'md').map(o => o.value)).toEqual(['md', 'session', 'pr'])
  expect(options(OUTPUT, 'session')[0]?.label).toBe('Session: in the chat')
})

test('skill switches save as one skills_off list', () => {
  let d = toggleSkill(newDraft(), SKILLS[0] as Skill, false)
  d = toggleSkill(d, SKILLS[1] as Skill, true)
  d = edit(d, HOSTS, 'git.a.example, git.b.example')
  expect(saveArgs(d, SKILLS)).toEqual(['settings', '--set', 'gitlab_hosts=git.a.example, git.b.example', '--set', 'skills_off=bugs'])
})

test('turning every skill back on resets skills_off', () => {
  const d = reset(toggleSkill(newDraft(), SKILLS[0] as Skill, false), 'skills_off')
  expect(skillOn(SKILLS[1] as Skill, d)).toBe(true)
  expect(skillOn(SKILLS[2] as Skill, d)).toBe(false)
  expect(saveArgs(d, SKILLS)).toEqual(['settings', '--reset', 'skills_off'])
})
