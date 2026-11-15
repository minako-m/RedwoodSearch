import { type ReactNode, useEffect, useState } from 'react'
import type { BusyTime } from './api.ts'
import { type Plan, PlanContext, type PlannedSection, type Quarter } from './plan.ts'

const PLAN_KEY = 'redwoodsearch.plan.v1'
const BUSY_KEY = 'redwoodsearch.busy.v1'

function loadSaved<T>(key: string): T[] {
  try {
    const saved = JSON.parse(localStorage.getItem(key) ?? '[]')
    return Array.isArray(saved) ? saved : []
  } catch {
    return []
  }
}

function save(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    // Storage can be unavailable (private browsing); the plan then lasts until the page closes.
  }
}

// Holds the student's planned sections and busy times. Saved in this browser only (localStorage)
// until the server stores schedules.
export function PlanProvider({ children }: { children: ReactNode }) {
  const [planned, setPlanned] = useState<PlannedSection[]>(() => loadSaved(PLAN_KEY))
  const [busy, setBusy] = useState<BusyTime[]>(() => loadSaved(BUSY_KEY))
  const [quarter, setQuarter] = useState<Quarter>(() => planned[0]?.quarter ?? 'Autumn')

  useEffect(() => save(PLAN_KEY, planned), [planned])
  useEffect(() => save(BUSY_KEY, busy), [busy])

  const plan: Plan = {
    planned,
    busy,
    quarter,
    setQuarter,
    add: (item) => {
      setPlanned((current) => (current.some((p) => p.key === item.key) ? current : [...current, item]))
      setQuarter(item.quarter)
    },
    remove: (key) => setPlanned((current) => current.filter((p) => p.key !== key)),
    has: (key) => planned.some((p) => p.key === key),
    addBusy: (block) => setBusy((current) => [...current, block]),
    removeBusy: (id) => setBusy((current) => current.filter((b) => b.id !== id)),
  }
  return <PlanContext.Provider value={plan}>{children}</PlanContext.Provider>
}
