import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { Card, Mono, Progress, Segmented, Stack, formatTokens, formatUsd } from '@ink/react'
import { get, post } from './api'
import { usePoll } from './lib'
import { NO_PLAN_LIMITS, asOf, asPeriod, asUnit, formatCostWith, limitLines } from './unitLogic'
import type { Period, PlanLimits, Unit } from './unitLogic'

export type { Unit } from './unitLogic'

/** A figure in the shown unit: dollars (API) or compact tokens (Usage). The only place a view formats a cost. */
export const formatCost = (value: unknown, unit: Unit): string => formatCostWith({ usd: formatUsd, tokens: formatTokens }, value, unit)

type Ctx = {
  unit: Unit; setUnit: (u: Unit) => void; adopt: (u: unknown, p?: unknown) => void; saving: boolean; error: string | null
  period: Period; setPeriod: (p: Period) => void
}

const Unit_ = createContext<Ctx>({ unit: 'api', setUnit: () => {}, adopt: () => {}, saving: false, error: null, period: 'day', setPeriod: () => {} })

/** The one app-level unit. It reads `display.unit` from the settings and saves a change through the same API. */
export function UnitProvider({ children }: { children: ReactNode }) {
  const [unit, setLocal] = useState<Unit>('api')
  const [period, setPeriodLocal] = useState<Period>('day')
  const [remote, setRemote] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    get<{ settings: { key: string; value: unknown }[]; remote?: boolean }>('api/settings').then(d => {
      if (!live) return
      setRemote(!!d.remote)
      setLocal(asUnit(d.settings.find(r => r.key === 'display.unit')?.value))
      setPeriodLocal(asPeriod(d.settings.find(r => r.key === 'display.period')?.value))
    }, () => {})
    return () => { live = false }
  }, [])

  const adopt = useCallback((u: unknown, p?: unknown) => {
    setLocal(asUnit(u))
    if (p !== undefined) setPeriodLocal(asPeriod(p))
  }, [])
  const setPeriod = useCallback((next: Period) => {
    setPeriodLocal(next)
    setError(null)
    if (remote) return
    setSaving(true)
    post<{ settings: { key: string; value: unknown }[] }>('api/settings', { scope: 'user', set: { 'display.period': next }, reset: [] })
      .then(d => setPeriodLocal(asPeriod(d.settings.find(r => r.key === 'display.period')?.value ?? next)))
      .catch((e: Error) => setError(e.message))
      .finally(() => setSaving(false))
  }, [remote])
  const setUnit = useCallback((next: Unit) => {
    setLocal(next)
    setError(null)
    if (remote) return // the phone only reads: the choice stays on this page
    setSaving(true)
    post<{ settings: { key: string; value: unknown }[] }>('api/settings', { scope: 'user', set: { 'display.unit': next }, reset: [] })
      .then(d => setLocal(asUnit(d.settings.find(r => r.key === 'display.unit')?.value ?? next)))
      .catch((e: Error) => setError(e.message))
      .finally(() => setSaving(false))
  }, [remote])

  const value = useMemo(() => ({ unit, setUnit, adopt, saving, error, period, setPeriod }), [unit, setUnit, adopt, saving, error, period, setPeriod])
  return <Unit_.Provider value={value}>{children}</Unit_.Provider>
}

export const useUnit = (): Ctx => useContext(Unit_)

/** The chart's time unit (`display.period`) and its setter. */
export function usePeriod(): { period: Period; setPeriod: (p: Period) => void } {
  const { period, setPeriod } = useContext(Unit_)
  return { period, setPeriod }
}

/** The API | Usage switch for a page header. */
export function UnitToggle() {
  const { unit, setUnit, saving, error } = useUnit()
  return (
    <Stack row>
      <Segmented label="Show costs as" value={unit} disabled={saving} onChange={v => setUnit(asUnit(v))}
        options={[{ value: 'api', label: 'API' }, { value: 'usage', label: 'Usage' }]} />
      {error ? <span role="alert">{error}</span> : null}
    </Stack>
  )
}

/** The plan-limits card of Usage mode: each window's share used, or a plain note when Claude Code gave none. */
export function PlanLimitsCard() {
  const { unit } = useUnit()
  const state = usePoll<PlanLimits>(unit === 'usage' ? 'api/plan-limits' : null, 60000)
  if (unit !== 'usage' || !state.data) return null
  const lines = limitLines(state.data)
  const when = asOf(state.data.age_seconds)
  return (
    <Card>
      <Stack gap={3}>
        <h4 style={{ margin: 0 }}>Plan limits</h4>
        {lines.length === 0
          ? <span>{state.data.available ? 'Both limit windows have reset since Claude Code last reported them.' : NO_PLAN_LIMITS}</span>
          : lines.map(l => <Progress key={l.key} label={<Mono>{l.text}</Mono>} value={l.percent / 100} />)}
        {lines.length > 0 && when ? <span style={{ color: 'var(--ink-text-dim)' }}>{when}</span> : null}
      </Stack>
    </Card>
  )
}
