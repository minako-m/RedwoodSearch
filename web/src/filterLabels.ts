import type { SearchFilters } from './api.ts'
import { formatTime } from './format.ts'
import { QUARTER_EMOJI } from './plan.ts'

// "Course: CS 106B" when the query is one course code, else "Topic: children, child, ...".
function queryLabel(query: string): string {
  if (/^[A-Za-z&]{1,10}\s?\d{1,3}[A-Za-z]{0,4}$/.test(query.trim())) return `Course: ${query.trim()}`
  const terms = query.split(/\s+OR\s+/).map((t) => t.replace(/"/g, '').trim())
  return `Topic: ${terms.filter(Boolean).join(', ')}`
}

function unitsLabel(min?: number, max?: number): string | null {
  if (min !== undefined && max !== undefined) return min === max ? `${min} units` : `${min}–${max} units`
  if (min !== undefined) return `At least ${min} units`
  if (max !== undefined) return `At most ${max} units`
  return null
}

const CAREERS: Record<string, string> = { UG: 'Undergrad', GR: 'Graduate', MED: 'Medicine', LAW: 'Law', GSB: 'Business' }

// What the AI understood, as short human-readable chip labels, in a stable order.
export function filterLabels(f: SearchFilters): string[] {
  const labels = [
    f.query ? queryLabel(f.query) : null,
    ...(f.subjects ?? []),
    ...(f.quarters ?? []).map((q) => `${QUARTER_EMOJI[q] ?? ''} ${q}`.trim()),
    unitsLabel(f.units_min ?? undefined, f.units_max ?? undefined),
    ...(f.gers ?? []),
    f.no_prerequisites ? 'No prerequisites' : null,
    f.max_course_number === 99 ? 'Intro (under 100)' : null,
    f.min_course_number != null ? `${f.min_course_number}+ level` : null,
    ...(f.careers ?? []).map((c) => CAREERS[c] ?? c),
    ...(f.days_off ?? []).map((d) => `No ${d}`),
    f.start_after != null ? `Starts after ${formatTime(f.start_after)}` : null,
    f.end_before != null ? `Ends by ${formatTime(f.end_before)}` : null,
  ]
  return labels.filter((l): l is string => Boolean(l))
}
