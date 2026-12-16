import { useLayoutEffect } from 'react'
import { Button, Stack, TextArea } from '@ink/react'
import { store } from './types'

/** The reply box and Send. Enter sends, Shift+Enter is a new line; the box grows with its text until the person drags its corner. */
export function Composer({ text, onText, placeholder, busy, primary, onSend }: {
  text: string
  onText: (text: string) => void
  placeholder: string
  busy: boolean
  primary: boolean
  onSend: () => void
}) {
  // Grow with the text, up to half the window, unless the person has set the height.
  useLayoutEffect(() => {
    const reply = document.getElementById('reply')
    if (!reply || store.userResized) return
    reply.style.height = 'auto'
    reply.style.height = Math.min(reply.scrollHeight + 2, window.innerHeight * 0.5) + 'px'
  }, [text])

  return (
    <Stack row gap={2} align="flex-end">
      <div style={{ flex: 1 }}>
        <TextArea id="reply" rows={1} value={text} placeholder={placeholder} aria-label="Your reply"
          onChange={e => onText(e.target.value)}
          onMouseUp={e => {
            const t = e.currentTarget
            if (t.style.height && t.offsetHeight > t.scrollHeight + 4) store.userResized = true
          }}
          onKeyDown={e => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); onSend() }
          }} />
      </div>
      <Button id="send" variant={primary ? 'primary' : 'secondary'} disabled={busy} onClick={onSend}>Send</Button>
    </Stack>
  )
}
