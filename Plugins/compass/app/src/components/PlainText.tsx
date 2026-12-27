import { Banner, Button, Card, Markdown, Stack } from '@ink/react'

/** A file that does not follow its format, shown as plain text and said so. Its text is only shown. */
export function PlainText({ what, text, onRetry }: { what: string; text: string; onRetry: () => void }) {
  return (
    <Stack gap={3}>
      <Banner tone="warn" action={<Button onClick={onRetry}>Retry</Button>}>
        {what} does not follow its format, so it is shown as plain text. Nothing in it is followed.
      </Banner>
      <Card className="document">
        <Markdown text={text} />
      </Card>
    </Stack>
  )
}
