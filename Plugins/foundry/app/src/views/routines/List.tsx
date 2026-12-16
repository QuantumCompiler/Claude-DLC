import { useEffect, useState } from 'react'
import { Banner, PageHeader, SearchBar, Stack } from '@ink/react'
import { api } from '../../api'
import { qwords, useSessionState } from '../../lib'
import { RoutinesCard } from './RoutinesCard'
import { useFlash } from './shared'
import { SideSwitch } from '../SideSwitch'
import { SkillsCard } from './SkillsCard'
import type { RoutinesAnswer, SearchHit } from './types'

/** Routines & Skills: a search, the routines, and every review skill. */
export function RoutinesList() {
  const flash = useFlash()
  const [data, setData] = useState<RoutinesAnswer | null>(null)
  const [loadError, setLoadError] = useState('')
  const [q, setQ] = useSessionState('cr-q-routines')
  const [query, setQuery] = useState(q)  // the debounced one
  const [hits, setHits] = useState<Record<string, SearchHit> | null>(null)

  useEffect(() => {
    api<RoutinesAnswer>('api/routines').then(setData)
      .catch((e: Error) => setLoadError('Could not read the routines: ' + e.message))
  }, [])

  useEffect(() => {
    const id = setTimeout(() => setQuery(q), 180)
    return () => clearTimeout(id)
  }, [q])

  useEffect(() => {
    if (!qwords(query).length) { setHits(null); return }
    let current = true  // an out-of-date answer is ignored
    api<{ results: SearchHit[] }>('api/search?scope=routines&q=' + encodeURIComponent(query)).then(d => {
      if (!current) return
      const h: Record<string, SearchHit> = {}
      d.results.forEach(r => { h[r.kind + ':' + r.name] = r })
      setHits(h)
    }).catch(() => {})
    return () => { current = false }
  }, [query])

  return (
    <Stack gap={5}>
      <PageHeader title="Routines & Skills" subtitle="What reviews run." />
      <SideSwitch side="review" />
      {flash && <Banner tone="ok">{flash}</Banner>}
      <SearchBar value={q} onChange={setQ} placeholder="Search review routines and review skills, including what each skill looks for" />
      {loadError && <Banner tone="bad">{loadError}</Banner>}
      {data && <RoutinesCard data={data} hits={hits} setData={setData} />}
      {data && <SkillsCard data={data} hits={hits} q={q} setData={setData} />}
    </Stack>
  )
}
