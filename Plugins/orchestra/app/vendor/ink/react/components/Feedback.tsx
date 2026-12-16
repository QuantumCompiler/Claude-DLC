import type { ReactNode } from 'react'
import { Icon } from './Icon'
import s from './Feedback.module.css'

type BannerTone = 'info' | 'ok' | 'warn' | 'bad'
const BANNER_ICON = { info: 'info', ok: 'check', warn: 'alert', bad: 'alert' } as const

export function Banner({ tone = 'info', title, children, action }: { tone?: BannerTone; title?: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className={[s.banner, s[tone]].join(' ')} role={tone === 'bad' ? 'alert' : 'status'}>
      <Icon name={BANNER_ICON[tone]} />
      <div className={s.text}>
        {title && <div className={s.title}>{title}</div>}
        {children}
      </div>
      {action}
    </div>
  )
}

/** An invitation, not an apology: what the space is for, and the action that fills it. */
export function EmptyState({ title, children, action }: { title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className={s.empty}>
      <div className={s.title}>{title}</div>
      {children && <p>{children}</p>}
      {action}
    </div>
  )
}

/** A bar: `value` from 0 to 1, or none while the end is unknown. */
export function Progress({ label, value }: { label: ReactNode; value?: number }) {
  const pct = value === undefined ? undefined : Math.round(Math.min(1, Math.max(0, value)) * 100)
  return (
    <div className={[s.progress, pct === undefined && s.indeterminate].filter(Boolean).join(' ')}>
      <div className={s.progressHead}><span>{label}</span>{pct !== undefined && <span>{pct}%</span>}</div>
      <div className={s.bar} role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className={s.fill} style={pct === undefined ? undefined : { width: `${pct}%` }} />
      </div>
    </div>
  )
}

export function Spinner({ label = 'Loading' }: { label?: string }) {
  return <span className={s.spinner} role="status" aria-label={label} />
}

export function Toast({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return <div className={s.toast} role="status"><span style={{ flex: 1 }}>{children}</span>{action}</div>
}
