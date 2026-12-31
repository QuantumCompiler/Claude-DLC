import { PHONE_RO } from '../api'
import { EMBEDDED } from '../project'
import { NotOnPhone } from './NotOnPhone'
import { StoreDetail } from './store/Detail'
import { StoreListView } from './store/List'
import { StoreMissing } from './store/Missing'

/** The Store: the list, the missing skills, and one item (`#/store`, `/missing`, `/<kind>/<name>`). */
export function Store({ rest }: { rest: string[] }) {
  // Orchestra's phone page is given no Store route; a read-only phone is never given what installing reads.
  if (PHONE_RO && (EMBEDDED || rest[0] === 'missing')) return <NotOnPhone title="Store" />
  if (rest[0] === 'missing') return <StoreMissing />
  if (rest[0] && rest[1]) return <StoreDetail kind={rest[0]} name={rest[1]} />
  return <StoreListView />
}
