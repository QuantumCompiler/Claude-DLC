import { useState, type CSSProperties, type ReactNode } from 'react'
import styles from './Charts.module.css'

export type ChartSeries = { key: string; label: string }

export type StackedColumn = {
  key: string
  /** Short, shown under the column. */
  label: string
  /** Tooltip, readout and screen readers. */
  longLabel?: string
  parts: Record<string, number>
}

export type BarListRow = {
  key: string
  label: string
  value: number
  /** A series position (see `vizColor`); omit for the accent color. */
  color?: number
}

/** A series' color is its position in the `series` array, never its rank. */
export function vizColor(i: number): string {
  return i >= 0 && i < 4 ? `var(--ink-viz-${i + 1})` : 'var(--ink-viz-other)'
}

function Hidden({ children }: { children: ReactNode }) {
  return <div className={styles.srOnly}>{children}</div>
}

export function StackedColumns({ title, columns, series, format, caption }: {
  title: string
  columns: StackedColumn[]
  series: ChartSeries[]
  format: (n: number) => string
  caption?: ReactNode
}) {
  const [active, setActive] = useState<number | null>(null)
  const part = (c: StackedColumn, key: string) => c.parts[key] ?? 0
  const totals = columns.map(c => series.reduce((sum, s) => sum + part(c, s.key), 0))
  const max = Math.max(0, ...totals)
  const grand = totals.reduce((a, b) => a + b, 0)
  const detail = (c: StackedColumn) => series.map(s => `${s.label} ${format(part(c, s.key))}`).join(', ')
  const nameOf = (c: StackedColumn) => c.longLabel ?? c.label

  let readout = `Total ${format(grand)}`
  if (active !== null && columns[active]) {
    const c = columns[active]
    readout = `${nameOf(c)}: ${format(totals[active] ?? 0)} (${detail(c)})`
  }

  return (
    <div className={`${styles.chart} ${columns.length > 7 ? styles.many : ''}`}>
      <h4 className={styles.title}>{title}</h4>
      {series.length >= 2 && (
        <ul className={styles.legend}>
          {series.map((s, i) => (
            <li key={s.key} className={styles.legendItem}>
              <span className={styles.swatch} style={{ background: vizColor(i) }} aria-hidden="true" />
              {s.label}
            </li>
          ))}
        </ul>
      )}
      <div className={styles.body}>
        <div className={styles.axis} aria-hidden="true">
          <span>{format(max)}</span>
          <span>{format(max / 2)}</span>
          <span>{format(0)}</span>
        </div>
        <div className={styles.scroll}>
          <div className={columns.length > 14 ? styles.wide : undefined} style={{ '--n': columns.length } as CSSProperties}>
            <div className={styles.plot}>
              <div className={styles.grid} aria-hidden="true">
                <span /><span /><span />
              </div>
              <div className={styles.cols}>
                {columns.map((c, ci) => {
                  const total = totals[ci] ?? 0
                  const shown = series.map((s, si) => ({ s, si, v: part(c, s.key) })).filter(x => x.v > 0)
                  const top = shown.length ? (shown[shown.length - 1]?.si ?? -1) : -1
                  return (
                    <div
                      key={c.key}
                      className={styles.col}
                      tabIndex={0}
                      role="group"
                      aria-label={`${nameOf(c)}: ${format(total)} (${detail(c)})`}
                      onMouseEnter={() => setActive(ci)}
                      onMouseLeave={() => setActive(null)}
                      onFocus={() => setActive(ci)}
                      onBlur={() => setActive(null)}
                    >
                      {/* each segment is at least 2px with a 2px gap: the bar is never shorter than they are, so the total stays above them */}
                      <div className={styles.bar} style={{ height: max > 0 ? `${(total / max) * 100}%` : '0%', minHeight: shown.length ? shown.length * 4 - 2 : 0 }}>
                        {total > 0 && <span className={styles.total}>{format(total)}</span>}
                        {shown.map(({ s, si, v }) => (
                          <span
                            key={s.key}
                            className={`${styles.segment} ${si === top ? styles.topSegment : ''}`}
                            style={{ flexGrow: v, background: vizColor(si) }}
                            title={`${nameOf(c)}, ${s.label}: ${format(v)}`}
                          />
                        ))}
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
            <div className={styles.labels} aria-hidden="true">
              {columns.map(c => <span key={c.key} className={styles.label}>{c.label}</span>)}
            </div>
          </div>
        </div>
      </div>
      <p className={styles.readout}>{readout}</p>
      {caption && <p className={styles.caption}>{caption}</p>}
      <Hidden>
        <table>
          <caption>{title}</caption>
          <thead>
            <tr>
              <th scope="col">Column</th>
              {series.map(s => <th key={s.key} scope="col">{s.label}</th>)}
              <th scope="col">Total</th>
            </tr>
          </thead>
          <tbody>
            {columns.map((c, ci) => (
              <tr key={c.key}>
                <th scope="row">{nameOf(c)}</th>
                {series.map(s => <td key={s.key}>{format(part(c, s.key))}</td>)}
                <td>{format(totals[ci] ?? 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Hidden>
    </div>
  )
}

export function BarList({ title, rows, format, empty }: {
  title: string
  rows: BarListRow[]
  format: (n: number) => string
  empty?: ReactNode
}) {
  const max = Math.max(0, ...rows.map(r => r.value))
  return (
    <div className={styles.chart}>
      <h4 className={styles.title}>{title}</h4>
      {rows.length === 0 ? (
        <p className={styles.empty}>{empty ?? 'No data'}</p>
      ) : (
        <>
          <ul className={styles.list} aria-hidden="true">
            {rows.map(r => (
              <li key={r.key} className={styles.row}>
                <span className={styles.rowLabel} title={r.label}>{r.label}</span>
                <span className={styles.track}>
                  <span
                    className={styles.fill}
                    style={{
                      width: max > 0 ? `${(r.value / max) * 100}%` : '0%',
                      background: r.color === undefined ? 'var(--ink-accent)' : vizColor(r.color),
                    }}
                  />
                </span>
                <span className={styles.value}>{format(r.value)}</span>
              </li>
            ))}
          </ul>
          <Hidden>
            <table>
              <caption>{title}</caption>
              <thead>
                <tr><th scope="col">Name</th><th scope="col">Value</th></tr>
              </thead>
              <tbody>
                {rows.map(r => (
                  <tr key={r.key}><th scope="row">{r.label}</th><td>{format(r.value)}</td></tr>
                ))}
              </tbody>
            </table>
          </Hidden>
        </>
      )}
    </div>
  )
}
