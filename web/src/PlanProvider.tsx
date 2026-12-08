import { type ReactNode, useCallback, useEffect, useRef, useState } from 'react'
import { type BusyTime, type CourseSummary, fetchPlan, type SavedPlanIn, savePlan } from './api.ts'
import { type Plan, PlanContext, type PlannedSection, type Quarter } from './plan.ts'

// Calendars from before sign-in existed lived in this browser only. They're merged into the
// student's account once, then forgotten here.
const PLAN_KEY = 'redwoodsearch.plan.v1'
const BUSY_KEY = 'redwoodsearch.busy.v1'
const SAVE_DELAY_MS = 800 // wait for a pause in changes before saving

function loadSaved<T>(key: string): T[] {
  try {
    const saved = JSON.parse(localStorage.getItem(key) ?? '[]')
    return Array.isArray(saved) ? saved : []
  } catch {
    return []
  }
}

function forgetBrowserCopy() {
  try {
    localStorage.removeItem(PLAN_KEY)
    localStorage.removeItem(BUSY_KEY)
  } catch {
    // Storage unavailable: nothing was saved there either.
  }
}

// Only section and course identities go to the server; it looks up every detail from the catalog.
function toSaved(planned: PlannedSection[], busy: BusyTime[], cart: CourseSummary[], quarter: string): SavedPlanIn {
  return {
    quarter,
    sections: planned.map((p) => ({ term: p.term, class_id: p.section.class_id })),
    busy_times: busy,
    cart: cart.map((c) => ({ subject: c.subject, code: c.code })),
  }
}

const courseName = (c: { subject: string; code: string }) => `${c.subject} ${c.code}`

function union<T>(first: T[], second: T[], id: (item: T) => string): T[] {
  const seen = new Set(first.map(id))
  return [...first, ...second.filter((item) => !seen.has(id(item)))]
}

// Holds the signed-in student's planned sections, busy times, and cart, saved to their account.
export function PlanProvider({ children }: { children: ReactNode }) {
  const [planned, setPlanned] = useState<PlannedSection[]>(() => loadSaved(PLAN_KEY))
  const [busy, setBusy] = useState<BusyTime[]>(() => loadSaved(BUSY_KEY))
  const [cart, setCart] = useState<CourseSummary[]>([])
  const [quarter, setQuarter] = useState<Quarter>(() => planned[0]?.quarter ?? 'Autumn')
  const [loaded, setLoaded] = useState(false)
  const [syncError, setSyncError] = useState<string | null>(null)
  const onServer = useRef<string | null>(null) // JSON of what the server has, to skip no-op saves
  const pending = useRef<SavedPlanIn | null>(null)
  const browserCopy = useRef(planned.length > 0 || busy.length > 0)

  useEffect(() => {
    let cancelled = false
    fetchPlan()
      .then((server) => {
        if (cancelled) return
        const sections = server.sections as PlannedSection[]
        onServer.current = JSON.stringify(toSaved(sections, server.busy_times, server.cart, server.quarter))
        // Anything already here (the browser copy, or a quick click) is added, never dropped.
        setPlanned((current) => union(sections, current, (p) => p.key))
        setBusy((current) => union(server.busy_times, current, (b) => b.id))
        setCart((current) => union(server.cart, current, courseName))
        if (sections.length > 0 || server.busy_times.length > 0) setQuarter(server.quarter as Quarter)
        setLoaded(true)
      })
      .catch(() => {
        if (!cancelled) setSyncError("Your saved calendar didn't load, so changes won't be saved. Reload to try again.")
      })
    return () => {
      cancelled = true
    }
  }, [])

  const save = useCallback(async (body: SavedPlanIn, keepalive = false) => {
    const json = JSON.stringify(body)
    pending.current = null
    if (json === onServer.current) return
    try {
      await savePlan(body, keepalive)
      onServer.current = json
      setSyncError(null)
      if (browserCopy.current) {
        forgetBrowserCopy()
        browserCopy.current = false
      }
    } catch {
      setSyncError("Your latest change wasn't saved. It'll try again on your next change.")
    }
  }, [])

  useEffect(() => {
    if (!loaded) return
    const body = toSaved(planned, busy, cart, quarter)
    if (JSON.stringify(body) === onServer.current) return
    pending.current = body
    const timer = setTimeout(() => void save(body), SAVE_DELAY_MS)
    return () => clearTimeout(timer)
  }, [loaded, planned, busy, cart, quarter, save])

  // Closing the tab right after a change still saves it.
  useEffect(() => {
    const onHide = () => {
      if (pending.current) void save(pending.current, true)
    }
    window.addEventListener('pagehide', onHide)
    return () => window.removeEventListener('pagehide', onHide)
  }, [save])

  const flush = useCallback(async () => {
    if (pending.current) await save(pending.current)
  }, [save])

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
    cart,
    addToCart: (course) =>
      setCart((current) => (current.some((c) => courseName(c) === courseName(course)) ? current : [...current, course])),
    removeFromCart: (subject, code) =>
      setCart((current) => current.filter((c) => courseName(c) !== courseName({ subject, code }))),
    inCart: (subject, code) => cart.some((c) => c.subject === subject && c.code === code),
    flush,
    syncError,
  }
  return <PlanContext.Provider value={plan}>{children}</PlanContext.Provider>
}
