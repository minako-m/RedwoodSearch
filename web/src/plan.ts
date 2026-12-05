import { createContext, useContext } from 'react'
import type { BusyTime, Section } from './api.ts'

export const QUARTERS = ['Autumn', 'Winter', 'Spring', 'Summer'] as const
export type Quarter = (typeof QUARTERS)[number]
export const QUARTER_EMOJI: Record<string, string> = { Autumn: '🍂', Winter: '❄️', Spring: '🌱', Summer: '☀️' }

// A section the student added to their plan, with enough course info to draw it on the calendar.
export type PlannedSection = {
  key: string // `${term}:${class_id}`, the same key the conflict checker reports
  subject: string
  code: string
  title: string
  term: string // "2026-2027 Autumn"
  quarter: Quarter
  section: Section
}

export type Plan = {
  planned: PlannedSection[]
  busy: BusyTime[] // weekly, so they apply to every quarter
  quarter: Quarter // the quarter the calendar is showing
  setQuarter: (quarter: Quarter) => void
  add: (item: PlannedSection) => void
  remove: (key: string) => void
  has: (key: string) => boolean
  addBusy: (busy: BusyTime) => void
  removeBusy: (id: string) => void
  flush: () => Promise<void> // save any pending change now
  syncError: string | null // the saved calendar couldn't be loaded or saved
}

// Filled in by <PlanProvider>.
export const PlanContext = createContext<Plan | null>(null)

export function planKey(term: string, section: Section): string {
  return `${term}:${section.class_id}`
}

export function usePlan(): Plan {
  const plan = useContext(PlanContext)
  if (plan === null) throw new Error('usePlan must be used inside <PlanProvider>')
  return plan
}
