import { useMemo, useState, type ReactNode } from 'react'
import s from './Table.module.css'

export type Column<T> = {
  key: string
  header: ReactNode
  cell: (row: T) => ReactNode
  /** A value to sort by; a column without one does not sort. */
  sortBy?: (row: T) => string | number
  numeric?: boolean
  width?: string
}

/** A table with a sticky header, sortable columns and row hover. Put it in a `Card flush`. */
export function Table<T>({ rows, columns, rowKey, onRowClick, empty }: {
  rows: T[]; columns: Column<T>[]; rowKey: (row: T) => string; onRowClick?: (row: T) => void; empty?: ReactNode
}) {
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(null)
  const sorted = useMemo(() => {
    const col = sort && columns.find(c => c.key === sort.key)
    if (!col?.sortBy || !sort) return rows
    const by = col.sortBy
    return [...rows].sort((a, b) => (by(a) < by(b) ? -sort.dir : by(a) > by(b) ? sort.dir : 0))
  }, [rows, columns, sort])
  if (rows.length === 0 && empty) return <>{empty}</>
  return (
    <div className={s.wrap}>
      <table className={[s.table, onRowClick && s.clickable].filter(Boolean).join(' ')}>
        <thead>
          <tr>
            {columns.map(c => (
              <th key={c.key} className={c.numeric ? s.num : undefined} style={c.width ? { width: c.width } : undefined}
                aria-sort={sort?.key === c.key ? (sort.dir === 1 ? 'ascending' : 'descending') : undefined}>
                {c.sortBy
                  ? <button type="button" className={s.sort} onClick={() => setSort(p => ({ key: c.key, dir: p?.key === c.key && p.dir === 1 ? -1 : 1 }))}>
                      {c.header}<span className={s.arrow}>{sort?.key === c.key ? (sort.dir === 1 ? '▲' : '▼') : '↕'}</span>
                    </button>
                  : c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map(r => (
            <tr key={rowKey(r)} onClick={onRowClick ? () => onRowClick(r) : undefined}>
              {columns.map(c => <td key={c.key} className={c.numeric ? s.num : undefined}>{c.cell(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
