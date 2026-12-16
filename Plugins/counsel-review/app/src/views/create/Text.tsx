import { Markdown, Stack } from '@ink/react'

/** Chat text is data: drawn by Ink's Markdown (elements, never HTML). Ink joins the lines of a paragraph, so each line is its own. */
export function Text({ text }: { text: string }) {
  if (text.includes('```')) return <Markdown text={text} />
  const lines = text.split('\n').filter(l => l.trim())
  return (
    <Stack gap={1}>
      {lines.map((l, i) => <Markdown key={i} text={l} />)}
    </Stack>
  )
}
