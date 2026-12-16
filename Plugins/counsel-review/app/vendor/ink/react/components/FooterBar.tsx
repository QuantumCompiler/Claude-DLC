import type { HTMLAttributes } from 'react'
import s from './FooterBar.module.css'

/** A bar fixed to the bottom of the window while its page scrolls: for a view's save bar. Put the status first, then the buttons. */
export function FooterBar({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={[s.bar, className].filter(Boolean).join(' ')} {...rest} />
}
