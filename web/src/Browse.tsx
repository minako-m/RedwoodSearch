import { useEffect, useRef, useState } from 'react'
import { type SearchFilters, type SearchResults, searchCourses } from './api.ts'
import { CourseList } from './CourseList.tsx'
import { Filters } from './Filters.tsx'
import { Logo } from './Logo.tsx'
import { Grove, Redwood } from './Redwoods.tsx'
import { cleaned, isEmpty } from './searchFilters.ts'

const PAGE_SIZE = 20
const TYPING_DELAY_MS = 300 // while typing a keyword, wait for a pause before searching

type State =
  | { status: 'loading'; last: SearchResults | null }
  | { status: 'error'; message: string }
  | { status: 'ready'; results: SearchResults }

export function Browse({ initialFilters = {}, initialOpen }: { initialFilters?: SearchFilters; initialOpen?: string }) {
  const [filters, setFilters] = useState<SearchFilters>(initialFilters)
  const [page, setPage] = useState(1)
  const [state, setState] = useState<State>({ status: 'loading', last: null })
  const top = useRef<HTMLDivElement>(null)
  const lastQuery = useRef<string | undefined>(undefined)

  // Serialized so the effect re-runs only when what we'd send actually changes.
  const request = JSON.stringify({ filters: cleaned(filters), page })

  useEffect(() => {
    const { filters, page } = JSON.parse(request) as { filters: SearchFilters; page: number }
    const typing = filters.query !== lastQuery.current
    lastQuery.current = filters.query
    const controller = new AbortController()
    const timer = setTimeout(() => {
      setState((current) => ({ status: 'loading', last: current.status === 'ready' ? current.results : null }))
      searchCourses(filters, page, PAGE_SIZE, controller.signal)
        .then((results) => setState({ status: 'ready', results }))
        .catch((error: Error) => {
          if (!controller.signal.aborted) setState({ status: 'error', message: error.message })
        })
    }, typing ? TYPING_DELAY_MS : 0)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [request])

  function changeFilters(next: SearchFilters) {
    setFilters(next)
    setPage(1)
  }

  function goTo(next: number) {
    setPage(next)
    top.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  }

  const results = state.status === 'ready' ? state.results : state.status === 'loading' ? state.last : null
  const pages = results ? Math.max(1, Math.ceil(results.total / PAGE_SIZE)) : 1

  return (
    <>
      <div ref={top} className="mb-4 flex scroll-mt-24 flex-wrap items-baseline justify-between gap-2">
        <div className="flex items-end gap-3">
          <h1 className="font-display text-4xl font-black tracking-tight text-redwood-800">Browse courses</h1>
          <Grove
            className="mb-1"
            trees={[
              [28, 'var(--color-redwood-600)'],
              [42, 'var(--color-redwood-500)', true],
              [24, 'var(--color-redwood-400)'],
            ]}
          />
        </div>
        {results && (
          <span className="animate-pop rounded-full bg-redwood-50 px-3 py-1 font-label text-sm font-semibold text-redwood-700">
            {isEmpty(cleaned(filters))
              ? `${results.total.toLocaleString()} courses offered in 2026–27`
              : `${results.total.toLocaleString()} ${results.total === 1 ? 'course matches' : 'courses match'}`}
          </span>
        )}
      </div>

      <Filters filters={filters} onChange={changeFilters} />

      {state.status === 'error' && <p className="rounded-2xl bg-bark-100 px-4 py-3 text-bark-800">{state.message}</p>}
      {!results && state.status === 'loading' && (
        <div className="flex flex-col items-center gap-3 py-6 text-bark-500">
          <span aria-hidden="true" className="flex items-end gap-1">
            {[0, 1, 2].map((i) => (
              <span key={i} style={{ animation: `hop 1.1s ease-in-out ${i * 0.15}s infinite` }}>
                <Redwood height={i === 1 ? 48 : 34} face sway={0} />
              </span>
            ))}
          </span>
          <p>Gathering courses…</p>
        </div>
      )}
      {results && (
        <div className={`transition-opacity duration-300 ${state.status === 'loading' ? 'opacity-60' : ''}`}>
          {results.courses.length > 0 ? (
            <CourseList courses={results.courses} initialOpen={initialOpen} />
          ) : (
            <div className="animate-enter flex flex-col items-center gap-3 rounded-3xl bg-white px-4 py-10 text-center text-bark-500">
              <Logo variant="green" decorative className="size-16 opacity-80" />
              <p>No courses match these filters. Try removing one.</p>
            </div>
          )}
          {pages > 1 && <Pagination page={results.page} pages={pages} onGo={goTo} />}
        </div>
      )}
    </>
  )
}

function Pagination({ page, pages, onGo }: { page: number; pages: number; onGo: (page: number) => void }) {
  const button =
    'cursor-pointer rounded-full border border-bark-200 bg-white px-4 py-1.5 text-sm font-bold text-redwood-700 hover:bg-redwood-50 disabled:cursor-default disabled:opacity-40'
  return (
    <nav aria-label="Pages" className="mt-6 flex items-center justify-center gap-3">
      <button type="button" className={button} disabled={page <= 1} onClick={() => onGo(page - 1)}>
        ← Previous
      </button>
      <span className="text-sm text-bark-600">
        Page {page.toLocaleString()} of {pages.toLocaleString()}
      </span>
      <button type="button" className={button} disabled={page >= pages} onClick={() => onGo(page + 1)}>
        Next →
      </button>
    </nav>
  )
}
