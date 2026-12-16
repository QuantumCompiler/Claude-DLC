import { expect, mock, test } from 'claude-code/testing'

// What the engine passes when the person types /<command> <args> at the composer.
function typed(command: string, args: string) {
  return { command, args, origin: { kind: 'composer' as const }, presentation: { isFullscreen: false, columns: 100 } }
}

// Stands in for the engine beneath the mod: the plugin's skills are recorded as they are run.
function engine(on: any, ran: string[]) {
  const clock = mock.clock(on)
  on('ui.log', () => ({ value: undefined }))
  on('ui.status', () => ({ value: undefined }))
  on('ui.toast', (_: unknown, e: any) => {
    ran.push(`toast: ${e.text}`)
    return { value: undefined }
  })
  on('session.start', (_: unknown, e: any) => ({ cwd: e.cwd }))
  on('prompt.submit', (_: unknown, e: any) => ({ text: e.text }))
  for (const command of ['foundry:run', 'foundry:info', 'foundry:create', 'foundry:routines']) {
    on('command.run', { command }, (_: unknown, e: any) => {
      ran.push(`/${command} ${e.args}`.trim())
      return {}
    })
  }
  return clock
}

const start = ($: any) => $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })

test('/foundry:run goes on to its skill with the words as typed', async ($, on) => {
  const ran: string[] = []
  engine(on, ran)
  await start($)
  for (const args of ['self', 'peer !97 --routine pre-release', 'build --routine x', '', 'send 20261212-144747-5e1d report']) {
    await $.command.run(typed('foundry:run', args))
  }
  expect(ran).toEqual(['/foundry:run self', '/foundry:run peer !97 --routine pre-release', '/foundry:run build --routine x',
    '/foundry:run', '/foundry:run send 20261212-144747-5e1d report'])
})

test('peer without a PR asks for one, and a typo is reported, instead of starting', async ($, on) => {
  const ran: string[] = []
  engine(on, ran)
  await start($)
  expect((await $.command.run(typed('foundry:run', 'peer'))).text).toContain('/foundry:run peer 482')
  expect((await $.command.run(typed('foundry:run', 'self --ouput md'))).text).toContain('unknown option --ouput')
  expect(ran).toEqual([])
})

for (const [line, becomes] of [
  ['/counsel-review self', '/foundry:run self'],
  ['/cr peer !97 --routine pre-release', '/foundry:run peer !97 --routine pre-release'],
  ['/counsel-review:review self', '/foundry:run self'],
  ['/counsel-review:send 20261212-144747-5e1d report', '/foundry:run send 20261212-144747-5e1d report'],
  ['/counsel-review:info', '/foundry:info'],
] as const) {
  test(`the old name ${line} is dropped and runs ${becomes}`, async ($, on) => {
    const ran: string[] = []
    const clock = engine(on, ran)
    await start($)
    const out: any = await $.prompt.submit({ text: line, origin: { kind: 'composer' } } as any)
    expect(out.drop).toContain('is now /foundry:')
    await clock.advance(100)
    expect(ran).toEqual([becomes])
  })
}

test('a line that is not an old name is left alone', async ($, on) => {
  const ran: string[] = []
  engine(on, ran)
  await start($)
  const out: any = await $.prompt.submit({ text: 'what does /counsel-review do?', origin: { kind: 'composer' } } as any)
  expect(out.drop).toBeUndefined()
})
