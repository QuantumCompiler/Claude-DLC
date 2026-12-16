import type { ReactNode } from 'react'
import { Button, Segmented, Stack } from '@ink/react'

const LABEL = { fontSize: 'var(--ink-text-s)', fontWeight: 'var(--ink-weight-strong)' } as const
const DIM = { fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' } as const

/** A name, the control and, under it, a line of explanation. */
export function FormRow({ label, hint, children }: { label: ReactNode; hint?: ReactNode; children: ReactNode }) {
  return (
    <Stack gap={1}>
      <span style={LABEL}>{label}</span>
      {children}
      {hint && <span style={DIM}>{hint}</span>}
    </Stack>
  )
}

/** A line of explanation under a control. */
export function Note({ children }: { children: ReactNode }) {
  return <span style={DIM}>{children}</span>
}

/** A yes or no, as two options side by side. */
export function YesNo({ label, value, yes, no, onChange }: {
  label: string; value: boolean; yes: string; no: string; onChange: (v: boolean) => void
}) {
  return (
    <div>
      <Segmented label={label} value={value ? 'yes' : 'no'} onChange={v => onChange(v === 'yes')}
        options={[{ value: 'yes', label: yes }, { value: 'no', label: no }]} />
    </div>
  )
}

/** Any number of the options on, in option order: each one a checkbox button. */
export function MultiChoice({ label, values, options, onChange }: {
  label: string
  values: string[]
  options: { value: string; label: string }[]
  onChange: (values: string[]) => void
}) {
  return (
    <Stack row wrap gap={2} role="group" aria-label={label}>
      {options.map(o => {
        const on = values.includes(o.value)
        return (
          <Button key={o.value} size="s" variant={on ? 'secondary' : 'quiet'} icon={on ? 'check' : undefined}
            role="checkbox" aria-checked={on}
            onClick={() => onChange(options.filter(x => (x.value === o.value ? !on : values.includes(x.value))).map(x => x.value))}>
            {o.label}
          </Button>
        )
      })}
    </Stack>
  )
}

/** A few lines of text. */
export function TextArea({ value, rows = 3, maxLength, placeholder, onChange }: {
  value: string; rows?: number; maxLength?: number; placeholder?: string; onChange: (v: string) => void
}) {
  return (
    <textarea value={value} rows={rows} maxLength={maxLength} placeholder={placeholder}
      onChange={e => onChange(e.target.value)}
      style={{
        width: '100%', boxSizing: 'border-box', font: 'inherit', color: 'var(--ink-text)', background: 'var(--ink-surface-1)',
        border: 'var(--ink-border) solid var(--ink-line-strong)', borderRadius: 'var(--ink-radius-s)', padding: 'var(--ink-space-3)',
        resize: 'vertical',
      }} />
  )
}
