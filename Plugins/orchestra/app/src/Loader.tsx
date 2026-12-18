import type { ReactNode } from 'react'
import { Banner, Button, Progress } from '@ink/react'
import { errorText } from './errorText'
import type { Loaded } from './lib'

/** Shows "Loading…" until the page's data is in, the error in plain words with a Retry when it could not be read, else `children(data)`. */
export function Loader<T>({ state, children }: { state: Loaded<T>; children: (data: T) => ReactNode }) {
  if (state.error && !state.data) {
    return (
      <Banner tone="bad" action={state.reload ? <Button onClick={state.reload}>Retry</Button> : undefined}>
        {errorText(state.error)}
      </Banner>
    )
  }
  if (!state.data) return <Progress label="Loading…" />
  return <>{children(state.data)}</>
}
