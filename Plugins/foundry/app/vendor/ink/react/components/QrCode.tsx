import s from './QrCode.module.css'

/** A QR code drawn as SVG. `rows` are strings of '0' and '1' (one per row of modules); `label` is its accessible name.
 *  Dark on light in both themes, with the four-module quiet zone a scanner needs. */
export function QrCode({ rows, label }: { rows: string[]; label: string }) {
  const quiet = 4
  const size = rows.length + 2 * quiet
  let d = ''
  rows.forEach((row, y) => {
    for (let x = 0; x < rows.length; x++) if (row.charAt(x) === '1') d += `M${x + quiet} ${y + quiet}h1v1h-1z`
  })
  return (
    <svg className={s.qr} viewBox={`0 0 ${size} ${size}`} shapeRendering="crispEdges" role="img" aria-label={label}>
      <rect width={size} height={size} className={s.paper} />
      <path d={d} className={s.ink} />
    </svg>
  )
}
