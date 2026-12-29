// Checks Ink's text and background pairs against WCAG 2 contrast in light and dark: 4.5:1 for text, 3:1 for
// large or non-text marks (borders of controls, focus). Checks tokens.json alone, then each ../brands/*.json over it.
// Exits 1 on a failure. Node standard library only.
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const read = path => JSON.parse(readFileSync(path, 'utf8'))
const t = read(join(here, 'tokens.json'))

const brands = join(here, '..', 'brands')
const flavors = [['', t]]
for (const file of existsSync(brands) ? readdirSync(brands).filter(f => f.endsWith('.json')).sort() : []) {
  const over = read(join(brands, file))
  const merged = Object.fromEntries(['base', 'light', 'dark'].map(g => [g, { ...t[g], ...over[g] }]))
  flavors.push([`${file.slice(0, -5)} `, merged])
}

const lum = hex => {
  const n = hex.replace('#', '')
  const [r, g, b] = [0, 2, 4].map(i => parseInt(n.slice(i, i + 2), 16) / 255)
    .map(c => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05) }

const text = 4.5, mark = 3
const pairs = [
  ['text', 'surface-0', text], ['text', 'surface-1', text], ['text', 'surface-2', text],
  ['text-dim', 'surface-0', text], ['text-dim', 'surface-1', text], ['text-dim', 'surface-2', text],
  ['text-faint', 'surface-1', mark],
  ['accent-text', 'accent', text], ['accent-ink', 'accent-soft', text], ['accent', 'surface-1', mark],
  ['accent-ink', 'surface-0', text], ['accent-ink', 'surface-1', text], ['accent-ink', 'surface-2', text], // links
  ['focus', 'surface-1', mark], ['line-strong', 'surface-1', 1.5],
  ['ok', 'ok-soft', text], ['warn', 'warn-soft', text], ['bad', 'bad-soft', text], ['info', 'info-soft', text],
  ['ok', 'surface-1', text], ['bad', 'surface-1', text], ['warn', 'surface-1', text],
  ['level-critical', 'level-critical-soft', text], ['level-medium', 'level-medium-soft', text], ['level-low', 'level-low-soft', text],
]
let failed = 0
for (const [brand, tokens] of flavors) {
  for (const mode of ['light', 'dark']) {
    for (const [fg, bg, need] of pairs) {
      const r = ratio(tokens[mode][fg], tokens[mode][bg])
      const ok = r >= need
      failed += !ok
      if (!ok || process.argv.includes('--all')) console.log(`${ok ? 'ok  ' : 'FAIL'} ${brand}${mode.padEnd(5)} ${fg} on ${bg}: ${r.toFixed(2)} (needs ${need})`)
    }
  }
}
console.log(failed ? `Ink contrast: ${failed} pair(s) below their minimum` : `Ink contrast: all ${pairs.length * 2 * flavors.length} pairs pass`)
process.exit(failed ? 1 : 0)
