import { useEffect, useState } from 'react'
import type { SearchFilters } from './api.ts'
import { Assistant } from './Assistant.tsx'
import { Browse } from './Browse.tsx'
import { Calendar } from './Calendar.tsx'
import { Landing } from './Landing.tsx'
import { NavBar, type Tab } from './NavBar.tsx'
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
  const [tab, setTab] = useState<Tab>(tabFromHash)
  // "See all in Browse" from the AI assistant: restart Browse with the AI's filters filled in.
  const [browse, setBrowse] = useState<{ filters: SearchFilters; version: number }>({ filters: {}, version: 0 })

  function openInBrowse(filters: SearchFilters) {
    setBrowse((current) => ({ filters: cleaned(filters), version: current.version + 1 }))
    window.location.hash = '#browse'
    setTab('browse')
    window.scrollTo?.({ top: 0 })
  }

  useEffect(() => {
    const onHashChange = () => setTab(tabFromHash())
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  return (
    <PlanProvider>
      {tab === 'home' && <Landing onStart={setTab} />}
      {/* The app stays mounted while hidden, so going home and back keeps your search, page, and chat. */}
      <div hidden={tab === 'home'}>
        <NavBar tab={tab} onChange={setTab} />
        <div className="mx-auto grid max-w-7xl gap-6 px-4 py-6 lg:grid-cols-[minmax(0,1fr)_26rem]">
          <main className="min-w-0">
            <div hidden={tab !== 'browse'} className="animate-enter">
              <Browse key={browse.version} initialFilters={browse.filters} />
            </div>
            <div hidden={tab !== 'assistant'} className="animate-enter">
              <Assistant onOpenInBrowse={openInBrowse} />
            </div>
          </main>
          <aside className="animate-enter [animation-delay:120ms] lg:sticky lg:top-20 lg:max-h-[calc(100vh-6rem)] lg:self-start lg:overflow-y-auto">
            <Calendar />
          </aside>
        </div>
      </div>
    </PlanProvider>
  )
}

export default App
