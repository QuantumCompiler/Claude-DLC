import type { ReactNode } from 'react'
import { Banner, Button, Card, Spinner, Stack } from '@ink/react'
import type { Load } from '../api'

export function Reading({ label }: { label: string }) {
  return (
    <Card>
      <Stack row align="center" gap={2}><Spinner label={label} /><span>{label}</span></Stack>
    </Card>
  )
}

export function Failed({ children, onRetry }: { children: ReactNode; onRetry: () => void }) {
  return (
    <Banner tone="bad" action={<Button onClick={onRetry}>Retry</Button>}>
      <span className="wrap">{children}</span>
    </Banner>
  )
}

/** The loading and error states of one read, and `children` once it has answered. */
export function Loaded<T>({ load, what, children }: { load: Load<T>; what: string; children: (data: T) => ReactNode }) {
  if (load.error !== undefined) return <Failed onRetry={load.retry}>Could not read {what}: {load.error}</Failed>
  if (load.data === undefined) return <Reading label={`Reading ${what}…`} />
  return <>{children(load.data)}</>
}
