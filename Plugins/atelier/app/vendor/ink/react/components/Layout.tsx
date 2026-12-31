import type { CSSProperties, HTMLAttributes, ReactNode } from 'react'

type Gap = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8
const gap = (n: Gap) => `var(--ink-space-${n})`

/** Children in a column (or a row), spaced by one of the token steps. */
export function Stack({ gap: g = 3, row, align, wrap, style, ...rest }: HTMLAttributes<HTMLDivElement> & { gap?: Gap; row?: boolean; align?: CSSProperties['alignItems']; wrap?: boolean }) {
  return <div style={{ display: 'flex', flexDirection: row ? 'row' : 'column', gap: gap(g), alignItems: align, flexWrap: wrap ? 'wrap' : undefined, ...style }} {...rest} />
}

/** A responsive grid: as many columns of at least `min` as fit. */
export function Grid({ min = '200px', gap: g = 3, style, ...rest }: HTMLAttributes<HTMLDivElement> & { min?: string; gap?: Gap }) {
  return <div style={{ display: 'grid', gridTemplateColumns: `repeat(auto-fill, minmax(min(${min}, 100%), 1fr))`, gap: gap(g), ...style }} {...rest} />
}

export function Section({ id, title, aside, children }: { id?: string; title: ReactNode; aside?: ReactNode; children: ReactNode }) {
  return (
    <section id={id} style={{ scrollMarginTop: 'var(--ink-space-5)',  display: 'flex', flexDirection: 'column', gap: 'var(--ink-space-3)', marginBottom: 'var(--ink-space-7)' }}>
      {/* The aside goes under the title when the two do not fit side by side. */}
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 'var(--ink-space-2) var(--ink-space-3)' }}><h2>{title}</h2>{aside}</div>
      {children}
    </section>
  )
}

/** Code, a path, an id or a figure, in the mono font. */
export function Mono({ children }: { children: ReactNode }) {
  return <code style={{ fontFamily: 'var(--ink-font-mono)', fontSize: 'var(--ink-text-s)' }}>{children}</code>
}
