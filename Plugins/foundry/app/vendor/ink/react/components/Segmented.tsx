import type { ReactNode } from 'react'
import s from './Segmented.module.css'

/** `tone` colors the option while it is on: for a choice whose values differ in how strict or risky they are. */
export type SegmentedOption = { value: string; label: ReactNode; tone?: 'warn' | 'accent' | 'bad' }

/** A choice of a few options side by side: a `radiogroup`, one option on. `label` is its accessible name. */
export function Segmented({ value, onChange, options, disabled, label }: {
  value: string
  onChange: (value: string) => void
  options: SegmentedOption[]
  disabled?: boolean
  label?: string
}) {
  return (
    <div className={s.group} role="radiogroup" aria-label={label}>
      {options.map(o => (
        <button key={o.value} type="button" role="radio" aria-checked={o.value === value} disabled={disabled}
          className={o.tone ? `${s.option} ${s[o.tone]}` : s.option} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  )
}
