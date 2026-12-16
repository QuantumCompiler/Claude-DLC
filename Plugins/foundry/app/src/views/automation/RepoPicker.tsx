import { useState } from 'react'
import { Stack, TextField } from '@ink/react'
import { Chips } from './Chips'

/** A link to the repository or one of its PRs/MRs becomes host/owner/name. */
function tidy(v: string): string {
  return v.trim().replace(/^[a-z]+:\/\//i, '').replace(/^git@([^:]+):/, '$1/').split(/[?#]/)[0]
    .replace(/\/-\/.*$/, '').replace(/\/(pull|pulls|merge_requests)(\/.*)?$/, '').replace(/\.git$/, '').replace(/\/+$/, '')
}

/** Repositories as chips: type host/owner/name or paste a link (several at once too), then Enter. */
export function RepoPicker({ repos, onChange }: { repos: string[]; onChange: (repos: string[]) => void }) {
  const [text, setText] = useState('')

  const add = (value: string) => {
    const next = repos.slice()
    value.split(/[\s,]+/).map(tidy).filter(Boolean).forEach(r => {
      if (!next.some(x => x.toLowerCase() === r.toLowerCase())) next.push(r)
    })
    onChange(next)
    setText('')
  }

  return (
    <Stack gap={2}>
      <Chips items={repos.map(r => ({ id: r, text: r, remove: 'Remove ' + r }))}
        onRemove={i => onChange(repos.filter((_, j) => j !== i))} />
      <TextField mono type="text" value={text} placeholder="host/owner/name or a link, then Enter" aria-label="Add a repository"
        onChange={e => setText(e.target.value)}
        onKeyDown={e => {
          if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); add(text) }
          if (e.key === 'Backspace' && !text && repos.length) onChange(repos.slice(0, -1))
        }}
        onPaste={e => {
          const t = e.clipboardData.getData('text')
          if (/[\s,]/.test(t.trim())) { e.preventDefault(); add(t) }  // a list: every repository at once
        }}
        onBlur={() => { if (text.trim()) add(text) }} />
    </Stack>
  )
}
