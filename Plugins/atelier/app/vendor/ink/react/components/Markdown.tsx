import type { ReactNode } from 'react'
import s from './Markdown.module.css'

/** Inline Markdown as React elements: **bold**, `code`, *emphasis* and [links](https://…). Only http(s) links are
 *  matched, so a `javascript:` address stays plain text. A line that is wholly <sub>…</sub> is small print. */
function inline(text: string): ReactNode[] {
  const sub = /^<sub>([\s\S]*)<\/sub>$/.exec(text.trim())
  if (sub) return [<small key="sub" className={s.sub}>{inline(sub[1]!)}</small>]
  const re = /\*\*([^*]+)\*\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)|\*([^*\s][^*]*)\*|\b_([^_\s][^_]*)_\b/g
  const out: ReactNode[] = []
  let at = 0
  let m: RegExpExecArray | null
  while ((m = re.exec(text))) {
    if (m.index > at) out.push(text.slice(at, m.index))
    const key = out.length
    if (m[3] !== undefined) out.push(<a key={key} href={m[4]} target="_blank" rel="noopener noreferrer">{m[3]}</a>)
    else if (m[1] !== undefined) out.push(<strong key={key}>{m[1]}</strong>)
    else if (m[2] !== undefined) out.push(<code key={key}>{m[2]}</code>)
    else out.push(<em key={key}>{m[5] !== undefined ? m[5] : m[6]}</em>)
    at = re.lastIndex
  }
  if (at < text.length) out.push(text.slice(at))
  return out
}

type Block =
  | { t: 'p'; text: string }
  | { t: 'code'; text: string }
  | { t: 'table'; rows: string[][] }
  | { t: 'h'; level: number; text: string }
  | { t: 'ul'; items: Item[] }

type Item = { text: string; items: Item[] }

/** An open list level: the indent of its first bullet, the indent of its latest one, and its items. */
type Level = { indent: number; last: number; items: Item[] }

const ROW = /^\s*\|.*\|\s*$/
const BULLET = /^\s*[-*]\s+/

/** The column a line's text starts at. A tab counts up to the next multiple of 4. */
function indentOf(line: string): number {
  let col = 0
  for (const ch of /^[ \t]*/.exec(line)![0]) col += ch === '\t' ? 4 - (col % 4) : 1
  return col
}

/** Adds a bullet to the open levels. 2 or more past the bullet above it makes a child; less closes levels. */
function addBullet(levels: Level[], line: string) {
  const indent = Math.max(indentOf(line), levels[0]!.indent)  // nothing sits left of the top level
  while (indent < levels[levels.length - 1]!.indent) levels.pop()
  let level = levels[levels.length - 1]!
  const parent = level.items[level.items.length - 1]
  if (parent && indent >= level.last + 2) {
    level = { indent, last: indent, items: parent.items }
    levels.push(level)
  }
  level.last = indent
  level.items.push({ text: line.replace(BULLET, ''), items: [] })
}

/** The blocks of a document: headings, lists, tables, code blocks and paragraphs. A leading frontmatter block is dropped. */
function blocks(text: string): Block[] {
  const lines = text.replace(/^---\n[\s\S]*?\n---\n/, '').split('\n')
  const out: Block[] = []
  let para: string[] = []
  let levels: Level[] | null = null  // the open list, top level first
  const push = () => { if (para.length) { out.push({ t: 'p', text: para.join(' ') }); para = [] } }
  const flush = () => { push(); levels = null }
  let i = 0
  while (i < lines.length) {
    const line = lines[i]!
    if (/^```/.test(line)) {
      flush()
      const code: string[] = []
      for (i++; i < lines.length && !/^```/.test(lines[i]!); i++) code.push(lines[i]!)
      out.push({ t: 'code', text: code.join('\n') })
    } else if (ROW.test(line)) {
      flush()
      const rows: string[][] = []
      for (; i < lines.length && ROW.test(lines[i]!); i++) {
        if (/^\s*\|[\s:|-]+\|\s*$/.test(lines[i]!)) continue
        rows.push(lines[i]!.trim().slice(1, -1).split('|').map(c => c.trim()))
      }
      out.push({ t: 'table', rows })
      continue
    } else if (/^#{1,6}\s/.test(line)) {
      flush()
      const level = Math.min(3, (line.match(/^#+/) as RegExpMatchArray)[0]!.length)
      out.push({ t: 'h', level, text: line.replace(/^#+\s*/, '') })
    } else if (BULLET.test(line)) {
      push()
      if (!levels) {
        const items: Item[] = []
        const indent = indentOf(line)
        levels = [{ indent, last: indent, items }]
        out.push({ t: 'ul', items })
      }
      addBullet(levels, line)
    } else if (!line.trim()) {
      // An indented bullet after the blank keeps the list open.
      let next = i + 1
      while (next < lines.length && !lines[next]!.trim()) next++
      const after = lines[next] ?? ''
      if (levels && BULLET.test(after) && indentOf(after) >= levels[0]!.indent + 2) push()
      else flush()
    } else {
      para.push(line.trim())
    }
    i++
  }
  flush()
  return out
}

/** A list and, inside each item, its child list. */
function bulletList(items: Item[], key?: number): ReactNode {
  return (
    <ul key={key}>
      {items.map((x, j) => <li key={j}>{inline(x.text)}{x.items.length > 0 && bulletList(x.items)}</li>)}
    </ul>
  )
}

/** Skill and routine text as a small Markdown subset, drawn as React elements (never as HTML). Text from a file is
 *  shown, not run: no raw HTML, and a link needs an http(s) address. `skipTitle` leaves out a first `# ` heading. */
export function Markdown({ text, skipTitle }: { text: string; skipTitle?: boolean }) {
  let list = blocks(text)
  if (skipTitle && list[0] && list[0].t === 'h' && list[0].level === 1) list = list.slice(1)  // levels are capped at 3, so 1 is a single #
  return (
    <div className={s.doc}>
      {list.map((b, i) => {
        if (b.t === 'code') return <pre key={i}>{b.text}</pre>
        if (b.t === 'p') return <p key={i}>{inline(b.text)}</p>
        if (b.t === 'ul') return bulletList(b.items, i)
        if (b.t === 'h') {
          const H = (`h${b.level}`) as 'h1' | 'h2' | 'h3'
          return <H key={i}>{b.text}</H>
        }
        return (
          <table key={i} className={s.table}>
            <tbody>
              {b.rows.map((row, r) => (
                <tr key={r}>{row.map((cell, c) => (r === 0 ? <th key={c}>{inline(cell)}</th> : <td key={c}>{inline(cell)}</td>))}</tr>
              ))}
            </tbody>
          </table>
        )
      })}
    </div>
  )
}
