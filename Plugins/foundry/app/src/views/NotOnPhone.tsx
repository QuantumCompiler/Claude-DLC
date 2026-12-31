import { PageHeader, Stack } from '@ink/react'

/** A page that can't work on this phone, in one line: it changes things, or asks what the phone isn't given.
 *  That changes are made on the Mac is said once, above every page (App.tsx). */
export function NotOnPhone({ title }: { title: string }) {
  return (
    <Stack gap={3}>
      <PageHeader title={title} />
      <span style={{ color: 'var(--ink-text-dim)' }}>Not available on your phone.</span>
    </Stack>
  )
}
