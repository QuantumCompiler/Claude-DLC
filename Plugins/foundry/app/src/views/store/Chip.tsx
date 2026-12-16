import { Badge, type Tone } from '@ink/react'
import type { StoreItem } from './types'
import { STORE_STATE } from './meta'

const TONE: Record<string, Tone> = { available: 'neutral', installed: 'ok', update: 'accent', edited: 'warn', shadowed: 'warn' }

/** An item's state: available, installed, update available, edited by you or shadowed. */
export function StoreChip({ item }: { item: StoreItem }) {
  const title = item.state === 'shadowed' ? 'A skill of yours has this name and is used instead.'
    : item.state === 'edited' ? 'Changed by hand since it was installed.' : undefined
  return <span title={title}><Badge tone={TONE[item.state] || 'neutral'}>{STORE_STATE[item.state] || item.state}</Badge></span>
}
