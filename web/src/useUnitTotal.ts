import { useEffect, useState } from 'react'
import { checkSchedule, type ScheduleCheck } from './api.ts'
import type { PlannedSection } from './plan.ts'

type Response = { request: string; result?: ScheduleCheck; error?: string }

// The quarter's unit total, from the server's checker (it counts each course once, since
// discussion sections repeat the lecture's units). Null while there's nothing to total.
export function useUnitTotal(planned: PlannedSection[]): { min: number; max: number } | null {
  const [response, setResponse] = useState<Response | null>(null)
  // Serialized so the effect re-runs only when the set of sections changes.
  const request = JSON.stringify(planned.map((p) => ({ term: p.term, class_id: p.section.class_id })))

  useEffect(() => {
    const sections = JSON.parse(request) as { term: string; class_id: number }[]
    if (sections.length === 0) return
    const controller = new AbortController()
    checkSchedule(sections, [], controller.signal)
      .then((result) => setResponse({ request, result }))
      .catch((error: Error) => {
        if (!controller.signal.aborted) setResponse({ request, error: error.message })
      })
    return () => controller.abort()
  }, [request])

  if (planned.length === 0 || !response?.result) return null
  // While a newer request is in flight, keep showing the previous total rather than flickering.
  return { min: response.result.units_min, max: response.result.units_max }
}
