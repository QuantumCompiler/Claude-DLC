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
  | { t: 'ul'; items: string[] }

const ROW = /^\s*\|.*\|\s*$/

/** The blocks of a document: headings, lists, tables, code blocks and paragraphs. A leading frontmatter block is dropped. */
function blocks(text: string): Block[] {
  const lines = text.replace(/^---\n[\s\S]*?\n---\n/, '').split('\n')
  const out: Block[] = []
  let para: string[] = []
  let ul: Extract<Block, { t: 'ul' }> | null = null
  const push = () => { if (para.length) { out.push({ t: 'p', text: para.join(' ') }); para = [] } }
  const flush = () => { push(); ul = null }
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
    } else if (/^\s*[-*]\s+/.test(line)) {
      push()
      if (!ul) { ul = { t: 'ul', items: [] }; out.push(ul) }
      ul.items.push(line.replace(/^\s*[-*]\s+/, ''))
    } else if (!line.trim()) {
      flush()
    } else {
      para.push(line.trim())
    }
    i++
  }
  flush()
  return out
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
        if (b.t === 'ul') return <ul key={i}>{b.items.map((x, j) => <li key={j}>{inline(x)}</li>)}</ul>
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
