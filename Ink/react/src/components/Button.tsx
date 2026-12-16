import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { Icon, type IconName } from './Icon'
import s from './Button.module.css'

export type ButtonVariant = 'primary' | 'secondary' | 'quiet' | 'danger'

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  /** One primary per view; the rest secondary or quiet. */
  variant?: ButtonVariant
  size?: 'm' | 's'
  icon?: IconName
  busy?: boolean
  children?: ReactNode
}

export function Button({ variant = 'secondary', size = 'm', icon, busy, className, children, ...rest }: ButtonProps) {
  const cls = [s.button, s[variant], size === 's' && s.small, className].filter(Boolean).join(' ')
  return (
    <button type="button" className={cls} aria-busy={busy || undefined} {...rest}>
      {icon && <Icon name={icon} size={size === 's' ? 14 : 16} />}
      {children}
    </button>
  )
}

export type IconButtonProps = Omit<ButtonProps, 'icon' | 'children'> & { icon: IconName; label: string }

/** A button that is only an icon: `label` is what a screen reader says and the tooltip shows. */
export function IconButton({ icon, label, variant = 'quiet', size = 'm', className, ...rest }: IconButtonProps) {
  const cls = [s.button, s[variant], s.icon, size === 's' && s.small, className].filter(Boolean).join(' ')
  return (
    <button type="button" className={cls} aria-label={label} title={label} {...rest}>
      <Icon name={icon} size={size === 's' ? 14 : 16} />
    </button>
  )
}
