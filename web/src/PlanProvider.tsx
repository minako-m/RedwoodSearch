import { type ReactNode, useEffect, useState } from 'react'
import { type Plan, PlanContext, type PlannedSection, type Quarter } from './plan.ts'

const STORAGE_KEY = 'redwoodsearch.plan.v1'

function loadSaved(): PlannedSection[] {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '[]')
    return Array.isArray(saved) ? saved : []
  } catch {
    return []
  }
}

// Holds the student's planned sections. Saved in this browser only (localStorage) until the
// server stores schedules.
export function PlanProvider({ children }: { children: ReactNode }) {
  const [planned, setPlanned] = useState<PlannedSection[]>(loadSaved)
  const [quarter, setQuarter] = useState<Quarter>(() => planned[0]?.quarter ?? 'Autumn')

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(planned))
    } catch {
      // Storage can be unavailable (private browsing); the plan then lasts until the page closes.
    }
  }, [planned])

  const plan: Plan = {
    planned,
    quarter,
    setQuarter,
    add: (item) => {
      setPlanned((current) => (current.some((p) => p.key === item.key) ? current : [...current, item]))
      setQuarter(item.quarter)
    },
    remove: (key) => setPlanned((current) => current.filter((p) => p.key !== key)),
    has: (key) => planned.some((p) => p.key === key),
  }
  return <PlanContext.Provider value={plan}>{children}</PlanContext.Provider>
}
