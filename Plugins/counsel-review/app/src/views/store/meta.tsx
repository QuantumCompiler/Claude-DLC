import { Mono } from '@ink/react'
import { when } from '../../lib'

export const STORE_STATE: Record<string, string> = {
  available: 'available', installed: 'installed', update: 'update available', edited: 'edited by you', shadowed: 'shadowed',
}

/** Index 0 is the section heading, index 1 the singular noun used in text. */
export const STORE_KIND: Record<string, [string, string]> = {
  skill: ['Review skills', 'review skill'],
  routine: ['Routines', 'routine'],
}

export const kindHeading = (k: string): string => (STORE_KIND[k] || [k, k])[0]
export const kindNoun = (k: string): string => (STORE_KIND[k] || [k, k])[1]

/** Where the files come from: a local store folder, or a commit. */
export function StoreAt({ commit }: { commit?: string | null }) {
  const c = commit || ''
  if (/^folder-/.test(c)) return <>a local store folder (<Mono>COUNSEL_REVIEW_STORE</Mono>)</>
  return <>commit <Mono>{c.slice(0, 7)}</Mono></>
}

/** When the store was read: "never", or the time. */
export function storeAge(at?: string | null): string {
  return at ? when(Date.parse(at) / 1000) : 'never'
}
