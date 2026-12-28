/** The reading desk: the list on the left and the open document beside it. Where the page is narrow they take turns. */
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Button, Card, DataTable, Stack, type DataColumn } from '@ink/react'

/** The page width, in pixels, from which the list and the document sit side by side. */
const SIDE_BY_SIDE = 680

export function Desk<T extends { id: string }>({
  rows, title, below, broken, heading, caption, backLabel, selected, onSelect, document: draw,
}: {
  rows: T[]
  title: (row: T) => string
  /** Under the title, in its row: a choice or a result. */
  below?: (row: T) => ReactNode
  /** Whether the row's file cannot be read. */
  broken?: (row: T) => boolean
  /** The column's header. */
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

  const columns: DataColumn<T>[] = [{
    key: 'title',
    header: heading,
    cell: r => (
      <div className="title-cell">
        <Button variant="quiet" className="row-title" aria-current={r.id === open?.id ? 'true' : undefined}
          title={title(r)} onClick={() => onSelect(r.id)}>
          <span className="two-lines">{title(r)}</span>
        </Button>
        {below?.(r)}
        {broken?.(r) && <div className="cannot">Cannot be read</div>}
      </div>
    ),
  }]

  return (
    <div ref={box} className={wide ? 'desk wide' : 'desk'}>
      {wide !== null && (wide || !open) && (
        <Card flush className="index">
          <DataTable rows={rows} columns={columns} rowKey={r => r.id} caption={caption} maxRows={rows.length * 3 + 2} />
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
