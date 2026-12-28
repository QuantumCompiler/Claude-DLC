import { useState, type ReactNode } from 'react'
import { Banner, Button, Code, Stack } from '@ink/react'

/** The words to give in a session, and a button that copies them. They stay selectable if copying fails. */
export function Words({ words, heading, note, after }: {
  words: string
  heading: string
  note?: ReactNode
  /** What to do with the words once copied. */
  after: string
}) {
  // what was said about `words`, so that a new pick starts afresh
  const [said, setSaid] = useState<{ words: string; ok: boolean } | null>(null)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(words)
      setSaid({ words, ok: true })
    } catch {
      setSaid({ words, ok: false })
    }
  }
  const mine = said?.words === words ? said : null
  return (
    <Stack gap={2}>
      <strong>{heading}</strong>
      <div className="words"><Code text={words} label="Words to copy" /></div>
      <Stack row wrap align="center" gap={2}>
        <Button variant="primary" onClick={() => void copy()}>Copy words</Button>
        {note && <span className="dim small">{note}</span>}
      </Stack>
      {mine?.ok && <Banner tone="ok">{after}</Banner>}
      {mine && !mine.ok && <Banner tone="warn">Could not copy. Select the words above and copy them yourself.</Banner>}
    </Stack>
  )
}
