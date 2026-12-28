import { Code, Markdown } from '@ink/react'

/** Ink's Markdown joins numbered lines into one paragraph, so each gets a line of its own here. */
function keepNumbers(text: string): string {
  let fenced = false
  return text.split('\n').map(line => {
    if (line.startsWith('```')) fenced = !fenced
    return !fenced && /^\s*\d+[.)]\s/.test(line) ? `\n${line}` : line
  }).join('\n')
}

export function Prose({ text, skipTitle }: { text: string; skipTitle?: boolean }) {
  return <Markdown text={keepNumbers(text)} skipTitle={skipTitle} />
}

/** A file that does not follow its format, as it is written. */
export function Plain({ text }: { text: string }) {
  return <div className="plain"><Code text={text} label="The file as plain text" /></div>
}
