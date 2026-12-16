import { Segmented } from '@ink/react'
import { go } from '../router'

/** Routines and skills are kept apart by side: the builds' and the reviews'. */
export function SideSwitch({ side, onChange }: { side: 'build' | 'review'; onChange?: (side: string) => void }) {
  return (
    <div>
      <Segmented label="Build or review" value={side} options={[{ value: 'build', label: 'Build' }, { value: 'review', label: 'Review' }]}
        onChange={onChange ?? (v => go(v === 'build' ? '#/library' : '#/routines'))} />
    </div>
  )
}
