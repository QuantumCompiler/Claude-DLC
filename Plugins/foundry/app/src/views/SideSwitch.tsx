import { Segmented } from '@ink/react'

/** The Store's routines and skills are kept apart by side: the implementations' and the reviews'. */
export function SideSwitch({ side, onChange }: { side: 'build' | 'review'; onChange: (side: string) => void }) {
  return (
    <div>
      <Segmented label="Implement or review" value={side} options={[{ value: 'build', label: 'Implementations' }, { value: 'review', label: 'Review' }]}
        onChange={onChange} />
    </div>
  )
}
