import { useState } from 'react'
import { Button, Card, Stack } from '@ink/react'
import type { FileEntry } from './types'
import { FileRow } from './FileRow'
import { RULE } from './parts'

/** A section of files: a heading with a count and Expand all, then one card of rows. A single file opens at once. */
export function FileSection({ title, plan }: { title: string; plan: FileEntry[] }) {
  const [open, setOpen] = useState<boolean[]>(() => plan.map(() => plan.length === 1))
  const all = open.every(Boolean)
  return (
    <Stack gap={2}>
      <Stack row align="center" gap={3} style={{ justifyContent: 'space-between' }}>
        <h2>{title + (plan.length > 1 ? ' (' + plan.length + ')' : '')}</h2>
        {plan.length > 1 && <Button variant="quiet" size="s" onClick={() => setOpen(plan.map(() => !all))}>{all ? 'Collapse all' : 'Expand all'}</Button>}
      </Stack>
      <Card flush>
        {plan.map((p, i) => (
          <div key={p.kind + '/' + p.name} style={i ? RULE : undefined}>
            <FileRow p={p} open={open[i]} onToggle={o => setOpen(open.map((x, j) => (j === i ? o : x)))} />
          </div>
        ))}
      </Card>
    </Stack>
  )
}
