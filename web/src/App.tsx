import { useEffect, useState } from 'react'
import { type CourseSummary, fetchCourses } from './api.ts'
import { Assistant } from './Assistant.tsx'
import { Calendar } from './Calendar.tsx'
import { CourseList } from './CourseList.tsx'
import { NavBar, type Tab } from './NavBar.tsx'
import { PlanProvider } from './PlanProvider.tsx'

type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; courses: CourseSummary[] }

// The tab lives in the address (#assistant), so a refresh keeps you where you were.
const tabFromHash = (): Tab => (window.location.hash === '#assistant' ? 'assistant' : 'browse')

function App() {
  const [tab, setTab] = useState<Tab>(tabFromHash)
  const [state, setState] = useState<State>({ status: 'loading' })

  useEffect(() => {
    const onHashChange = () => setTab(tabFromHash())
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  useEffect(() => {
    fetchCourses()
      .then((courses) => setState({ status: 'ready', courses }))
      .catch((error: Error) => setState({ status: 'error', message: error.message }))
  }, [])

  return (
    <PlanProvider>
      <NavBar tab={tab} onChange={setTab} />
      <div className="mx-auto grid max-w-7xl gap-6 px-4 py-6 lg:grid-cols-[minmax(0,1fr)_26rem]">
        <main className="min-w-0">
          {tab === 'browse' ? <Browse state={state} /> : <Assistant />}
        </main>
        <aside className="lg:sticky lg:top-20 lg:max-h-[calc(100vh-6rem)] lg:self-start lg:overflow-y-auto">
          <Calendar />
        </aside>
      </div>
    </PlanProvider>
  )
}

function Browse({ state }: { state: State }) {
  return (
    <>
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="text-2xl font-extrabold text-redwood-800">Browse courses</h1>
        {state.status === 'ready' && (
          <span className="rounded-full bg-redwood-50 px-3 py-1 text-sm font-semibold text-redwood-700">
            {state.courses.length.toLocaleString()} courses offered in 2026–27
          </span>
        )}
      </div>
      {state.status === 'loading' && <p className="animate-pulse text-center text-bark-500">Gathering courses…</p>}
      {state.status === 'error' && <p className="rounded-2xl bg-bark-100 px-4 py-3 text-bark-800">{state.message}</p>}
      {state.status === 'ready' && <CourseList courses={state.courses} />}
    </>
  )
}

export default App
