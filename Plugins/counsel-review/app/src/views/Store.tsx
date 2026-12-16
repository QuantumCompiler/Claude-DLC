import { StoreDetail } from './store/Detail'
import { StoreListView } from './store/List'
import { StoreMissing } from './store/Missing'

/** The Store: the list, the missing skills, and one item (`#/store`, `/missing`, `/<kind>/<name>`). */
export function Store({ rest }: { rest: string[] }) {
  if (rest[0] === 'missing') return <StoreMissing />
  if (rest[0] && rest[1]) return <StoreDetail kind={rest[0]} name={rest[1]} />
  return <StoreListView />
}
