import { Badge, Icon, Stack } from '@ink/react'
import { Text } from './Text'
import type { ChatLine } from './types'

/** One line of the chat: who said it, the text, and the names of what went with it. */
export function Message({ line }: { line: ChatLine }) {
  const you = line.who === 'you'
  return (
    <div style={{
      alignSelf: you ? 'flex-end' : 'flex-start', maxWidth: '100%',
      background: you ? 'var(--ink-accent-soft)' : 'var(--ink-surface-1)',
      border: 'var(--ink-border) solid var(--ink-line)', borderRadius: 'var(--ink-radius-m)',
      padding: 'var(--ink-space-3) var(--ink-space-4)',
    }}>
      <Stack gap={2}>
        {line.who !== 'note' && (
          <span style={{ fontSize: 'var(--ink-text-s)', color: 'var(--ink-text-dim)' }}>{you ? 'You' : 'Creator'}</span>
        )}
        <Text text={line.text} />
        {line.attached && line.attached.length > 0 && (
          <Stack row gap={2} wrap>
            {line.attached.map((n, i) => <Badge key={i}><Icon name="clip" size={12} />{n}</Badge>)}
          </Stack>
        )}
      </Stack>
    </div>
  )
}
