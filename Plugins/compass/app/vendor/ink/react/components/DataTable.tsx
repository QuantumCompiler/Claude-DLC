import { Fragment, useId, useState } from 'react'
import type { CSSProperties, ReactNode } from 'react'
import styles from './DataTable.module.css'

export type DataColumn<T> = {
  key: string
  header: ReactNode
  cell: (row: T) => ReactNode
  sortBy?: (row: T) => string | number | undefined
  firstDir?: 'asc' | 'desc'
  numeric?: boolean
  narrowHide?: boolean
  ellipsis?: boolean
}
export type DataGroup = { key: string; heading: ReactNode; aside?: ReactNode }
export type DataSort = { key: string; dir: 'asc' | 'desc' }

type Props<T> = {
  rows: T[]
  columns: DataColumn<T>[]
  rowKey: (row: T) => string
  defaultSort?: DataSort
  sort?: DataSort
  onSortChange?: (s: DataSort) => void
  groupBy?: (row: T) => DataGroup
  detail?: (row: T) => ReactNode
  detailLabel?: (row: T) => string
  onRowClick?: (row: T) => void
  caption: string
  maxRows?: number
  empty?: ReactNode
}

const cx = (...names: (string | false | undefined)[]) => names.filter(Boolean).join(' ') || undefined

function compare(a: string | number | undefined, b: string | number | undefined, dir: 'asc' | 'desc'): number {
  if (a === undefined && b === undefined) return 0
  if (a === undefined) return 1
  if (b === undefined) return -1
  const sign = dir === 'asc' ? 1 : -1
  if (typeof a === 'string' && typeof b === 'string') return sign * a.localeCompare(b)
  return a < b ? -sign : a > b ? sign : 0
}

export function DataTable<T>({
  rows, columns, rowKey, defaultSort, sort: controlled, onSortChange, groupBy, detail, detailLabel, onRowClick, caption, maxRows = 16, empty,
}: Props<T>) {
  const base = useId()
  const [own, setOwn] = useState<DataSort | undefined>(defaultSort)
  const [opened, setOpened] = useState<Record<string, boolean>>({})
  const sort = controlled ?? own
  const setSort = (s: DataSort) => { if (!controlled) setOwn(s); onSortChange?.(s) }

  const onHeader = (c: DataColumn<T>) => {
    if (sort && sort.key === c.key) setSort({ key: c.key, dir: sort.dir === 'asc' ? 'desc' : 'asc' })
    else setSort({ key: c.key, dir: c.firstDir ?? 'asc' })
  }

  const column = sort ? columns.find(c => c.key === sort.key) : undefined
  const sortBy = column?.sortBy
  const ordered = sort && sortBy
    ? rows.map((r, i) => ({ r, i, v: sortBy(r) })).sort((a, b) => compare(a.v, b.v, sort.dir) || a.i - b.i).map(x => x.r)
    : rows
  const grouped = !!groupBy && (!defaultSort || (!!sort && sort.key === defaultSort.key && sort.dir === defaultSort.dir))
  const span = columns.length + (detail ? 1 : 0)
  const style = { '--ink-table-rows': maxRows } as CSSProperties

  const body: ReactNode[] = []
  let lastGroup: string | undefined
  for (const row of ordered) {
    const key = rowKey(row)
    if (grouped && groupBy) {
      const g = groupBy(row)
      if (g.key !== lastGroup) {
        lastGroup = g.key
        body.push(
          <tr key={`group-${g.key}-${key}`} className={styles.group}>
            <th scope="colgroup" colSpan={span}>
              <span className={styles.groupHead}><span>{g.heading}</span>{g.aside !== undefined ? <span>{g.aside}</span> : null}</span>
            </th>
          </tr>,
        )
      }
    }
    const open = !!opened[key]
    const id = `${base}-${key}`
    body.push(
      <Fragment key={key}>
        <tr className={cx(styles.row, !!onRowClick && styles.clickable)} onClick={onRowClick ? () => onRowClick(row) : undefined}>
          {detail && (
            <td className={styles.chev}>
              <button type="button" className={styles.toggle} aria-expanded={open} aria-controls={id}
                aria-label={detailLabel ? detailLabel(row) : 'Show details'}
                onClick={e => { e.stopPropagation(); setOpened(o => ({ ...o, [key]: !o[key] })) }}>
                <span aria-hidden="true">{open ? '▾' : '▸'}</span>
              </button>
            </td>
          )}
          {columns.map(c => (
            <td key={c.key} className={cx(c.numeric && styles.num, c.narrowHide && styles.narrowHide, c.ellipsis && styles.ellipsis)}>{c.cell(row)}</td>
          ))}
        </tr>
        {detail && open && (
          <tr id={id} className={styles.detail}>
            <td colSpan={span}>{detail(row)}</td>
          </tr>
        )}
      </Fragment>,
    )
  }

  return (
    <div className={styles.wrap} style={style}>
      <table className={styles.table}>
        <caption className={styles.sr}>{caption}</caption>
        <thead>
          <tr>
            {detail && <th scope="col" className={styles.chev}><span className={styles.sr}>Details</span></th>}
            {columns.map(c => {
              const active = !!sort && sort.key === c.key
              return (
                <th key={c.key} scope="col" className={cx(c.numeric && styles.num, c.narrowHide && styles.narrowHide)}
                  aria-sort={c.sortBy ? (active ? (sort!.dir === 'asc' ? 'ascending' : 'descending') : 'none') : undefined}>
                  {c.sortBy ? (
                    <button type="button" className={styles.sort} onClick={() => onHeader(c)}>
                      {c.header}<span className={styles.mark} aria-hidden="true">{active ? (sort!.dir === 'asc' ? '▲' : '▼') : ''}</span>
                    </button>
                  ) : c.header}
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>{body}</tbody>
      </table>
      {rows.length === 0 && empty ? <div className={styles.empty}>{empty}</div> : null}
    </div>
  )
}
