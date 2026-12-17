import { expect, test } from 'claude-code/testing'

import { pick, probeKey, probeLine, probeToast, rosterText, scrub, surfaceName } from '../../src/probe'

test('surfaceName: a missing surface reads unknown', () => {
  expect(surfaceName('mobile')).toBe('mobile')
  expect(surfaceName(undefined)).toBe('unknown')
  expect(surfaceName('')).toBe('unknown')
})

test('rosterText: sorted and comma-joined; none when empty', () => {
  expect(rosterText(['terminal', 'mobile'])).toBe('mobile,terminal')
  expect(rosterText([])).toBe('none')
})

test('probeKey: the same ask and roster give the same key; another surface or roster another', () => {
  const a = probeKey('AbovePrompt', 'mobile', ['terminal', 'mobile'])
  expect(probeKey('AbovePrompt', 'mobile', ['mobile', 'terminal'])).toBe(a)
  expect(probeKey('AbovePrompt', 'terminal', ['mobile', 'terminal'])).not.toBe(a)
  expect(probeKey('openButton', 'mobile', ['mobile', 'terminal'])).not.toBe(a)
  expect(probeKey('AbovePrompt', 'mobile', ['terminal'])).not.toBe(a)
})

test('probeLine: says who asked, the surface, the roster and what the event had', () => {
  expect(probeLine({ asker: 'attach', surface: 'mobile', roster: ['terminal', 'mobile'] })).toBe(
    'asked by attach surface=mobile surfaces=mobile,terminal',
  )
  expect(
    probeLine({ asker: 'AbovePrompt', surface: 'terminal', roster: ['terminal'], width: 80, isFullscreen: false, isCollapsed: true, hasSurvey: false }),
  ).toBe('asked by AbovePrompt surface=terminal surfaces=terminal width=80 fullscreen=false collapsed=true survey=false')
})

test('scrub: no home folder, token or long code in a record', () => {
  expect(scrub('/Users/taylor/x')).toBe('~/x')
  expect(scrub('http://a/?t=abc123')).toBe('http://a/?t=<hidden>')
  expect(scrub('A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7')).toBe('<hidden>')
  expect(probeLine({ asker: 'detach', surface: '/home/me/s', roster: [] })).not.toContain('/home/me')
})

test('probeToast and pick', () => {
  expect(probeToast(['terminal', 'mobile'])).toBe('Orchestra probe: asked by terminal, mobile')
  expect(pick({ width: 80 }, 'width', 'number')).toBe(80)
  expect(pick({ width: '80' }, 'width', 'number')).toBeUndefined()
  expect(pick(undefined, 'width', 'number')).toBeUndefined()
})
