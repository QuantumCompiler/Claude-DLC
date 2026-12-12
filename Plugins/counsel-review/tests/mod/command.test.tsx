import { expect, mock, test } from 'claude-code/testing'

// What the engine passes when the person types /counsel-review <args> at the composer.
function typed(args: string) {
  return { command: 'counsel-review', args, origin: { kind: 'composer' as const }, presentation: { isFullscreen: false, columns: 100 } }
}

// Stands in for the engine beneath the mod: commands register, prompts are recorded.
function engine(on: any, submitted: string[]) {
  const clock = mock.clock(on)
  on('ui.log', () => ({ value: undefined }))
  on('ui.status', () => ({ value: undefined }))
  on('ui.toast', (_: unknown, e: any) => {
    submitted.push(`toast: ${e.text}`)
    return { value: undefined }
  })
  on('command.register', () => ({ value: { command: 'counsel-review' } }))
  on('session.start', (_: unknown, e: any) => ({ cwd: e.cwd }))
  // The plugin's skills, as the engine would run them: recorded, answered with a prompt for the model.
  for (const command of ['counsel-review:review', 'counsel-review:routines']) {
    on('command.run', { command }, (_: unknown, e: any) => {
      submitted.push(`/${command} ${e.args}`.trim())
      return {}
    })
  }
  return clock
}

test('/counsel-review self starts the review at once, on the defaults', async ($, on) => {
  const submitted: string[] = []
  const clock = engine(on, submitted)
  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
  const ran = await $.command.run(typed('self'))
  expect(ran.text).toBe('counsel-review: starting self')
  await clock.advance(1)
  expect(submitted).toEqual(['/counsel-review:review self'])
})

test('flags pass through to the review skill', async ($, on) => {
  const submitted: string[] = []
  const clock = engine(on, submitted)
  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
  await $.command.run(typed('peer !97 --routine pre-release --output mr'))
  await clock.advance(1)
  expect(submitted).toEqual(['/counsel-review:review peer !97 --routine pre-release --output pr'])
})

test('peer without a PR asks for one instead of starting', async ($, on) => {
  const submitted: string[] = []
  const clock = engine(on, submitted)
  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
  const ran = await $.command.run(typed('peer'))
  await clock.advance(1)
  expect(submitted).toEqual([])
  expect(ran.text).toContain('/counsel-review peer 482')
})

test('/counsel-review routines hands the rest to the routines skill', async ($, on) => {
  const submitted: string[] = []
  const clock = engine(on, submitted)
  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
  await $.command.run(typed('routines new pre-release'))
  await clock.advance(1)
  expect(submitted).toEqual(['/counsel-review:routines new pre-release'])
})

test('a typo is reported and nothing starts', async ($, on) => {
  const submitted: string[] = []
  const clock = engine(on, submitted)
  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
  const ran = await $.command.run(typed('self --ouput md'))
  await clock.advance(1)
  expect(submitted).toEqual([])
  expect(ran.text).toContain('unknown option --ouput')
})

test('the pane before any review says how to start one', async ($, on) => {
  engine(on, [])
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({
      plugin: 'counsel-review', surface, component: 'Pane', requestId: 'counsel-review',
      props: { title: 'counsel-review', isFocused: false, bodyColumns: 60, placement: 'dock', scroll: { offset: 0, bodyRows: 20 }, view: {} },
    } as any)
    const row = await ui.find({ type: 'Text', text: /No review yet/ })
    expect(row?.text).toContain('/counsel-review self')
    await ui.unmount()
  }
})

test('the setup pane before /counsel-review setup says how to open it', async ($, on) => {
  engine(on, [])
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({
      plugin: 'counsel-review', surface, component: 'Pane', requestId: 'counsel-review-setup',
      props: { title: 'counsel-review setup', isFocused: false, bodyColumns: 60, placement: 'dock', scroll: { offset: 0, bodyRows: 20 }, view: {} },
    } as any)
    const row = await ui.find({ type: 'Text', text: /setup/ })
    expect(row?.text).toContain('/counsel-review setup')
    await ui.unmount()
  }
})
