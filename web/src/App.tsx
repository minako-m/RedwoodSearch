import { useEffect, useState } from 'react'
import type { SearchFilters } from './api.ts'
import { Assistant } from './Assistant.tsx'
import { useAuth } from './auth.ts'
import { AuthProvider } from './AuthProvider.tsx'
import { Browse } from './Browse.tsx'
import { Calendar } from './Calendar.tsx'
import { Landing } from './Landing.tsx'
import { NavBar, type Tab } from './NavBar.tsx'
import { usePlan } from './plan.ts'
import { PlanProvider } from './PlanProvider.tsx'
import { cleaned } from './searchFilters.ts'

// The page lives in the address (#browse, #assistant; nothing or #home is the landing page), so a
// refresh keeps you where you were and the back button works.
function tabFromHash(): Tab {
  if (window.location.hash === '#browse') return 'browse'
  if (window.location.hash === '#assistant') return 'assistant'
  return 'home'
}

function App() {
  return (
    <AuthProvider>
      <Site />
    </AuthProvider>
  )
}

function Site() {
  const { user } = useAuth()
  const [tab, setTab] = useState<Tab>(tabFromHash)
  // "See all in Browse" from the AI assistant: restart Browse with the AI's filters filled in.
  // `open` is a course ("CS 106B") whose details start opened.
  const [browse, setBrowse] = useState<{ filters: SearchFilters; open?: string; version: number }>({
    filters: {},
    version: 0,
  })

  function openInBrowse(filters: SearchFilters, open?: string) {
    setBrowse((current) => ({ filters: cleaned(filters), open, version: current.version + 1 }))
    window.location.hash = '#browse'
    setTab('browse')
    window.scrollTo?.({ top: 0 })
  }

  // A class clicked on the calendar: search Browse for its code (exact matches come first) and open it.
  function openCourse(subject: string, code: string) {
    const name = `${subject} ${code}`
    openInBrowse({ query: name }, name)
  }

  useEffect(() => {
    const onHashChange = () => setTab(tabFromHash())
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  // Signing in from the landing page goes straight to Browse; a link to #assistant stays there.
  function enter() {
    if (tabFromHash() === 'home') {
      window.location.hash = '#browse'
      setTab('browse')
    }
  }

  // Signed out, the landing page (with Google sign-in) is the whole site.
  if (!user) return <Landing onStart={setTab} onSignedIn={enter} />

  return (
    // Keyed by account, so a different student never sees the previous one's calendar.
    <PlanProvider key={user.email}>
      {tab === 'home' && <Landing onStart={setTab} />}
      {/* The app stays mounted while hidden, so going home and back keeps your search, page, and chat. */}
      <div hidden={tab === 'home'}>
        <NavBar tab={tab} onChange={setTab} />
        <div className="mx-auto grid max-w-7xl gap-6 px-4 py-6 lg:grid-cols-[minmax(0,1fr)_26rem]">
          <main className="min-w-0">
            <div hidden={tab !== 'browse'} className="animate-enter">
              <Browse key={browse.version} initialFilters={browse.filters} initialOpen={browse.open} />
            </div>
            <div hidden={tab !== 'assistant'} className="animate-enter">
              <Assistant onOpenInBrowse={openInBrowse} />
            </div>
          </main>
          <aside className="animate-enter [animation-delay:120ms] lg:sticky lg:top-20 lg:max-h-[calc(100vh-6rem)] lg:self-start lg:overflow-y-auto">
            <SyncNotice />
            <Calendar onOpenCourse={openCourse} />
          </aside>
        </div>
      </div>
    </PlanProvider>
  )
}

function SyncNotice() {
  const { syncError } = usePlan()
  if (!syncError) return null
  return (
    <p role="status" className="animate-enter mb-3 rounded-xl bg-amber-50 px-4 py-2 text-sm text-amber-900">
      {syncError}
    </p>
  )
}

export default App
