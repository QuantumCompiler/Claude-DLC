import { Button, Card } from '@ink/react'
import { PHONE_RO } from '../../api'
import { go } from '../../router'
import type { StarterAnswer } from './types'

/** Offered while no review skill can run: installs the missing ones, or the default routine, from the Store. */
export function Starter({ starter, primary = true }: { starter: StarterAnswer; primary?: boolean }) {
  if (PHONE_RO) return null  // installing is done on the Mac
  const missing = starter.missing || []
  const note = starter.why
    + (missing.length ? ' They install in one step' : ' The default routine brings the ten general review skills (bugs, security, missing tests and seven more) in one install')
    + '; you read every file before anything is installed.'
  const target = missing.length ? '#/store/missing' : '#/store/routine/default'
  const label = missing.length === 1 ? 'Install ' + missing[0]
    : missing.length > 1 ? 'Install the ' + missing.length + ' missing skills'
    : 'Install the default routine'
  return (
    <Card title="Install review skills to start">
      <p style={{ color: 'var(--ink-text-dim)' }}>{note}</p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--ink-space-2)', marginTop: 'var(--ink-space-3)' }}>
        <Button variant={primary ? 'primary' : 'secondary'} onClick={() => go(target)}>{label}</Button>
        <Button onClick={() => go('#/store')}>Browse the Store</Button>
      </div>
    </Card>
  )
}
