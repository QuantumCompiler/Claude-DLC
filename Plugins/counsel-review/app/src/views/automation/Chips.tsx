import { Badge, Icon, Mono, Stack } from '@ink/react'

/** What has been picked, each with a way to take it out again. */
export function Chips({ items, onRemove }: { items: { id: string; text: string; remove: string }[]; onRemove: (index: number) => void }) {
  if (!items.length) return null
  return (
    <Stack row wrap gap={2}>
      {items.map((c, i) => (
        <Badge key={c.id}>
          <Mono>{c.text}</Mono>
          <button type="button" aria-label={c.remove} onClick={() => onRemove(i)}
            style={{ display: 'inline-flex', border: 0, background: 'transparent', color: 'inherit', cursor: 'pointer', padding: 0 }}>
            <Icon name="close" size={14} />
          </button>
        </Badge>
      ))}
    </Stack>
  )
}
