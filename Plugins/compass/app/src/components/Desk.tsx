/** The reading desk: the list on the left and the open document beside it. Where the page is narrow they take turns. */
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Button, Card, DataTable, Stack, type DataColumn } from '@ink/react'
import type { FileRow } from '../types'

/** The page width, in pixels, from which the list and the document sit side by side. */
const SIDE_BY_SIDE = 680

/** A row's title, the button that opens it, and whether its file cannot be read. */
function Title({ row, current, onOpen }: { row: FileRow; current: boolean; onOpen: () => void }) {
  return (
    <div className="title-cell">
      <Button variant="quiet" className="row-title" aria-current={current ? 'true' : undefined} title={row.title} onClick={onOpen}>
        <span className="two-lines">{row.title}</span>
      </Button>
      {row.error && <div className="cannot">Cannot be read</div>}
    </div>
  )
}

export function Desk<T extends FileRow>({ rows, columns, heading, caption, backLabel, selected, onSelect, document: draw }: {
  rows: T[]
  /** The columns after the title. */
  columns: DataColumn<T>[]
  /** The title column's header. */
  heading: string
  caption: string
  backLabel: string
  /** The id in the address, '' for none. */
  selected: string
  onSelect: (id: string) => void
  document: (row: T) => ReactNode
}) {
  const box = useRef<HTMLDivElement>(null)
  const [wide, setWide] = useState<boolean | null>(null)
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const measure = () => setWide(el.clientWidth >= SIDE_BY_SIDE)
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(el)
    return () => watch.disconnect()
  }, [])

  const asked = rows.find(r => r.id === selected)
  const open = asked ?? (wide ? rows[0] : undefined)
  const askedId = asked?.id
  useEffect(() => {
    // the document replaced the list: start at its top
    if (askedId !== undefined && wide === false) window.scrollTo(0, 0)
  }, [askedId, wide])

  const all: DataColumn<T>[] = [
    { key: 'title', header: heading, cell: r => <Title row={r} current={r.id === open?.id} onOpen={() => onSelect(r.id)} /> },
    ...columns,
  ]

  return (
    <div ref={box} className={wide ? 'desk wide' : 'desk'}>
      {wide !== null && (wide || !open) && (
        <Card flush className="index">
          <DataTable rows={rows} columns={all} rowKey={r => r.id} caption={caption} />
        </Card>
      )}
      {open && (
        <Stack gap={4} className="reader">
          {!wide && <div><Button onClick={() => onSelect('')}>← {backLabel}</Button></div>}
          <Stack gap={4} key={open.id}>{draw(open)}</Stack>
        </Stack>
      )}
    </div>
  )
}
