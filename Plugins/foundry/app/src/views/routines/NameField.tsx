import type { ReactNode } from 'react'
import { Mono, TextField } from '@ink/react'
import { cleanName } from './shared'
import type { Managed } from './types'

/** The Name field of an editor: letters, digits and dashes only, 48 at most. */
export function NameField({ value, onChange, hint, placeholder, autoFocus }: {
  value: string
  onChange: (v: string) => void
  hint: ReactNode
  placeholder?: string
  autoFocus?: boolean
}) {
  return (
    <TextField label="Name" mono value={value} maxLength={48} spellCheck={false} autoComplete="off" placeholder={placeholder}
      autoFocus={autoFocus} hint={hint} onChange={e => onChange(cleanName(e.target.value))} />
  )
}

/** What renaming does, for an existing skill or routine. */
export function renameHint(kind: 'skill' | 'routine', m: Managed) {
  return 'Letters, digits and dashes. Renaming updates everything that uses the name: '
    + (kind === 'skill' ? 'the routines that run it' : 'the default routine')
    + ', and past reviews still find it under the new name.'
    + (m.source === 'store' ? ' Renamed, it becomes yours: the Store no longer updates it.' : '')
}

export const NEW_NAME_HINT = <>Letters, digits and dashes. It’s what <Mono>--routine</Mono> takes.</>

/** The new name to save with: null when it is empty or unchanged. */
export const renamed = (value: string, name: string): string | null => {
  const v = value.trim()
  return v && v !== name ? v : null
}
