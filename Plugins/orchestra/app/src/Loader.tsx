import type { ReactNode } from 'react'
import { Banner, Progress } from '@ink/react'
import type { Loaded } from './lib'

/** Shows "Loading…" until the page's data is in, the error when it could not be read, else `children(data)`. */
export function Loader<T>({ state, children }: { state: Loaded<T>; children: (data: T) => ReactNode }) {
  if (state.error && !state.data) return <Banner tone="bad">{`Could not read this page: ${state.error}`}</Banner>
  if (!state.data) return <Progress label="Loading…" />
  return <>{children(state.data)}</>
}
