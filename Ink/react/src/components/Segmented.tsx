import type { ReactNode } from 'react'
import s from './Segmented.module.css'

export type SegmentedOption = { value: string; label: ReactNode }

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
          className={s.option} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  )
}
