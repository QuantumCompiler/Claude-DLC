import { useEffect, useId, useRef, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react'
import { Icon } from './Icon'
import s from './Field.module.css'

type FieldFrame = { label?: ReactNode; hint?: ReactNode; error?: ReactNode }

function Frame({ id, label, hint, error, children }: FieldFrame & { id: string; children: ReactNode }) {
  return (
    <div className={s.field}>
      {label && <label className={s.label} htmlFor={id}>{label}</label>}
      {children}
      {error ? <span className={s.error} id={`${id}-msg`}>{error}</span> : hint && <span className={s.hint} id={`${id}-msg`}>{hint}</span>}
    </div>
  )
}

export type TextFieldProps = InputHTMLAttributes<HTMLInputElement> & FieldFrame & { mono?: boolean }

export function TextField({ label, hint, error, mono, id, className, ...rest }: TextFieldProps) {
  const auto = useId()
  const fid = id ?? auto
  return (
    <Frame id={fid} label={label} hint={hint} error={error}>
      <div className={[s.box, error && s.invalid].filter(Boolean).join(' ')}>
        <input id={fid} className={[s.input, mono && s.mono, className].filter(Boolean).join(' ')}
          aria-invalid={error ? true : undefined} aria-describedby={error || hint ? `${fid}-msg` : undefined} {...rest} />
      </div>
    </Frame>
  )
}

export type TextAreaProps = TextareaHTMLAttributes<HTMLTextAreaElement> & FieldFrame & { mono?: boolean }

/** Several lines of text, with a label, a hint and an error like TextField. `rows` sets its height; it can be resized taller. */
export function TextArea({ label, hint, error, mono, id, className, rows = 4, ...rest }: TextAreaProps) {
  const auto = useId()
  const fid = id ?? auto
  return (
    <Frame id={fid} label={label} hint={hint} error={error}>
      <textarea id={fid} rows={rows} className={[s.area, error && s.invalid, mono && s.mono, className].filter(Boolean).join(' ')}
        aria-invalid={error ? true : undefined} aria-describedby={error || hint ? `${fid}-msg` : undefined} {...rest} />
    </Frame>
  )
}

export type SearchBarProps =Omit<InputHTMLAttributes<HTMLInputElement>, 'onChange' | 'value'> & {
  value: string
  onChange: (value: string) => void
  /** Focus it with "/" from anywhere on the page (default on). */
  slashToFocus?: boolean
}

/** Ink's search bar: an icon, the field, a clear button, and "/" to focus it. */
export function SearchBar({ value, onChange, slashToFocus = true, placeholder = 'Search', ...rest }: SearchBarProps) {
  const ref = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (!slashToFocus) return
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      if (e.key === '/' && !(t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)))) {
        e.preventDefault()
        ref.current?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [slashToFocus])
  return (
    <div className={s.box} role="search">
      <Icon name="search" />
      <input ref={ref} type="search" className={s.input} value={value} placeholder={placeholder}
        aria-label={typeof placeholder === 'string' ? placeholder : 'Search'}
        onChange={e => onChange(e.target.value)}
        onKeyDown={e => { if (e.key === 'Escape' && value) { e.preventDefault(); onChange('') } }} {...rest} />
      {value
        ? <button type="button" className={s.clear} aria-label="Clear search" onClick={() => { onChange(''); ref.current?.focus() }}><Icon name="close" size={14} /></button>
        : slashToFocus && <span className={s.kbd} aria-hidden>/</span>}
    </div>
  )
}

/** `disabled` options are shown but can't be picked. */
export type SelectProps = SelectHTMLAttributes<HTMLSelectElement> & FieldFrame & { options: { value: string; label: string; disabled?: boolean }[] }

export function Select({ label, hint, error, options, id, ...rest }: SelectProps) {
  const auto = useId()
  const fid = id ?? auto
  return (
    <Frame id={fid} label={label} hint={hint} error={error}>
      <div className={s.box}>
        <select id={fid} className={[s.input, s.select].join(' ')} {...rest}>
          {options.map(o => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}
        </select>
        <Icon name="chevron" size={14} />
      </div>
    </Frame>
  )
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (on: boolean) => void; label: ReactNode }) {
  return (
    <button type="button" role="switch" aria-checked={checked} className={s.toggle} onClick={() => onChange(!checked)}>
      <span className={s.track}><span className={s.thumb} /></span>
      {label}
    </button>
  )
}
