import { useEffect, useId, useRef, type ReactNode } from 'react'
import { IconButton } from './Button'
import s from './Dialog.module.css'

/** A modal window on the native `<dialog>` element: the page behind is inert, Escape closes it, focus stays inside and
 *  goes back to what opened it, and a press on the backdrop closes it. `title` is its accessible name. Its content is
 *  drawn only while it is open, so each opening starts afresh. `onClose` is called for every way of closing. */
export function Dialog({ open, onClose, title, children }: {
  open: boolean
  onClose: () => void
  title: ReactNode
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()

  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal()
    else if (!open && d.open) d.close()
  }, [open])

  return (
    <dialog ref={ref} className={s.dialog} aria-labelledby={titleId}
      onCancel={e => { e.preventDefault(); onClose() }}
      onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}>
      {open && (
        <div className={s.box}>
          <div className={s.head}>
            <h2 id={titleId} className={s.title}>{title}</h2>
            <IconButton icon="close" label="Close" size="s" onClick={onClose} />
          </div>
          {children}
        </div>
      )}
    </dialog>
  )
}
