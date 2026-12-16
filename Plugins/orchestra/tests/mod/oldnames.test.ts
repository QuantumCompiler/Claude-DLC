import { expect, test } from 'claude-code/testing'

import { OLD_NAMES, notice, oldName, renamed, typedByPerson, typedLine, typedOld } from '../../src/oldnames'

test('every old name maps to one of the three visible commands', () => {
  expect(OLD_NAMES.map(o => o.name).sort()).toEqual(
    ['build', 'compare', 'cost', 'open', 'port', 'record', 'routines', 'settings', 'status', 'tune', 'why'],
  )
  for (const o of OLD_NAMES) expect(['conduct', 'create', 'info']).toContain(o.command)
})

test('hidden skills are heard in command.run, removed ones in prompt.submit', () => {
  for (const name of ['build', 'routines', 'port']) expect(oldName(name, 'command.run')?.name).toBe(name)
  for (const name of ['open', 'settings', 'record', 'compare', 'tune', 'cost', 'status', 'why']) {
    expect(oldName(name, 'prompt.submit')?.name).toBe(name)
    expect(oldName(name, 'command.run')).toBeUndefined()
  }
  expect(oldName('orchestra:build', 'command.run')?.name).toBe('build')
  expect(oldName('conduct', 'command.run')).toBeUndefined()
  expect(oldName('digest', 'command.run')).toBeUndefined()
})

test('the arguments are passed on to the new command', () => {
  const at = (name: string, heard: 'command.run' | 'prompt.submit') => {
    const o = oldName(name, heard)
    if (o === undefined) throw new Error(name)
    return o
  }
  const newLine = (o: Parameters<typeof renamed>[0], args: string) => {
    const r = renamed(o, args)
    return r.args === '' ? `/${r.command}` : `/${r.command} ${r.args}`
  }
  expect(renamed(at('build', 'command.run'), '--rules r.md')).toEqual({ command: 'orchestra:conduct', args: 'build --rules r.md' })
  expect(newLine(at('port', 'command.run'), 'a b --rules r.md')).toBe('/orchestra:conduct port a b --rules r.md')
  expect(newLine(at('record', 'prompt.submit'), 'task pass')).toBe('/orchestra:conduct record task pass')
  expect(newLine(at('compare', 'prompt.submit'), 'task')).toBe('/orchestra:conduct compare task')
  expect(newLine(at('tune', 'prompt.submit'), '--apply')).toBe('/orchestra:create tune --apply')
  expect(newLine(at('cost', 'prompt.submit'), '')).toBe('/orchestra:info cost')
  expect(newLine(at('status', 'prompt.submit'), '')).toBe('/orchestra:info status')
  expect(newLine(at('why', 'prompt.submit'), '')).toBe('/orchestra:info why')
  expect(newLine(at('routines', 'command.run'), 'show item')).toBe('/orchestra:info routines show item')
  expect(newLine(at('open', 'prompt.submit'), '--open http://127.0.0.1:1/')).toBe('/orchestra:info open --open http://127.0.0.1:1/')
  expect(newLine(at('settings', 'prompt.submit'), '')).toBe('/orchestra:create settings')
})

test('the app and the settings page are answered by the mod', () => {
  expect(oldName('open', 'prompt.submit')?.own).toEqual({ hash: '' })
  expect(oldName('settings', 'prompt.submit')?.own).toEqual({ hash: '#/settings' })
  expect(OLD_NAMES.filter(o => o.own !== undefined).map(o => o.name)).toEqual(['open', 'settings'])
})

test('a typed line is read for a removed name only', () => {
  expect(typedOld('/orchestra:tune --apply')?.args).toBe('--apply')
  expect(typedOld('  /orchestra:cost  ')).toMatchObject({ args: '' })
  expect(typedOld('/orchestra:record my task pass')?.args).toBe('my task pass')
  expect(typedOld('/orchestra:build --rules r.md')).toBeUndefined()
  expect(typedOld('/orchestra:conduct build')).toBeUndefined()
  expect(typedOld('/orchestra:digest')).toBeUndefined()
  expect(typedOld('/orchestra:costly')).toBeUndefined()
  expect(typedOld('run /orchestra:cost')).toBeUndefined()
})

test('one line says the new name', () => {
  expect(notice(oldName('cost', 'prompt.submit')!)).toBe('/orchestra:cost is now /orchestra:info cost.')
  expect(notice(oldName('build', 'command.run')!)).toBe('/orchestra:build is now /orchestra:conduct build.')
})

test('a plugin\'s own call is not a typed command', () => {
  expect(typedByPerson({ kind: 'composer' })).toBe(true)
  expect(typedByPerson(undefined)).toBe(true)
  expect(typedByPerson({ kind: 'plugin' })).toBe(false)
  expect(typedByPerson({ kind: 'mod' })).toBe(false)
})

test('the typed text of a submit event', () => {
  expect(typedLine({ text: '/orchestra:cost' })).toBe('/orchestra:cost')
  expect(typedLine({ prompt: '/orchestra:why' })).toBe('/orchestra:why')
  expect(typedLine({})).toBeUndefined()
  expect(typedLine(null)).toBeUndefined()
})
