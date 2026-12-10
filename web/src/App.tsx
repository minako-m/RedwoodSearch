import { useEffect, useRef, useState } from 'react'
import type { SearchFilters } from './api.ts'
import { Assistant } from './Assistant.tsx'
import { useAuth } from './auth.ts'
import { AuthProvider } from './AuthProvider.tsx'
import { Browse } from './Browse.tsx'
import { Calendar } from './Calendar.tsx'
import { Cart, type CartHandle } from './Cart.tsx'
import { Landing } from './Landing.tsx'
import { NavBar, type Tab } from './NavBar.tsx'
import { usePlan } from './plan.ts'
import { PlanProvider } from './PlanProvider.tsx'
import { Profile } from './Profile.tsx'
import { cleaned } from './searchFilters.ts'

// The page lives in the address (#browse, #assistant, #profile; nothing or #home is the landing page), so a
// refresh keeps you where you were and the back button works.
function tabFromHash(): Tab {
  if (window.location.hash === '#browse') return 'browse'
  if (window.location.hash === '#assistant') return 'assistant'
  if (window.location.hash === '#profile') return 'profile'
  return 'home'
}

// The cart beside the calendar needs a third column, so it's offered only on wide screens.
const WIDE = '(min-width: 80rem)'
const SIDE_BY_SIDE_KEY = 'redwoodsearch.cartSideBySide' // this browser's choice, nothing else

function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() => window.matchMedia?.(query).matches ?? false)
  useEffect(() => {
    const list = window.matchMedia?.(query)
    if (!list) return
    const onChange = () => setMatches(list.matches)
    list.addEventListener('change', onChange)
    return () => list.removeEventListener('change', onChange)
  }, [query])
  return matches
}

function savedSideBySide(): boolean {
  try {
    return localStorage.getItem(SIDE_BY_SIDE_KEY) === 'on'
  } catch {
    return false
  }
}

const STICKY = 'lg:sticky lg:top-20 lg:max-h-[calc(100vh-6rem)] lg:self-start lg:overflow-y-auto'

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

  const wide = useMediaQuery(WIDE)
  const [sideBySide, setSideBySide] = useState(savedSideBySide)
  const cartBeside = wide && sideBySide
  const cartRef = useRef<CartHandle>(null) // a cart course dropped on the calendar goes to the cart

  function toggleSideBySide() {
    const next = !sideBySide
    setSideBySide(next)
    try {
      localStorage.setItem(SIDE_BY_SIDE_KEY, next ? 'on' : 'off')
    } catch {
      // Storage unavailable: the choice just isn't remembered.
    }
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

  const cart = (
    <Cart ref={cartRef} sideBySide={cartBeside} onToggleSideBySide={wide ? toggleSideBySide : undefined} />
  )

  return (
    // Keyed by account, so a different student never sees the previous one's calendar.
    <PlanProvider key={user.email}>
      {tab === 'home' && <Landing onStart={setTab} />}
      {/* The app stays mounted while hidden, so going home and back keeps your search, page, and chat. */}
      <div hidden={tab === 'home'}>
        <NavBar tab={tab} onChange={setTab} />
        <div
          className={`mx-auto grid gap-6 px-4 py-6 ${
            cartBeside ? 'max-w-[100rem] grid-cols-[minmax(0,1fr)_26rem_22rem]' : 'max-w-7xl lg:grid-cols-[minmax(0,1fr)_26rem]'
          }`}
        >
          <main className="min-w-0">
            <div hidden={tab !== 'browse'} className="animate-enter">
              <Browse key={browse.version} initialFilters={browse.filters} initialOpen={browse.open} />
            </div>
            <div hidden={tab !== 'assistant'} className="animate-enter">
              <Assistant onOpenInBrowse={openInBrowse} />
            </div>
            {/* Mounted only while open, so it shows the latest saved profile each time. */}
            {tab === 'profile' && (
              <div className="animate-enter">
                <Profile />
              </div>
            )}
          </main>
          <aside className={`animate-enter [animation-delay:120ms] ${STICKY}`}>
            <SyncNotice />
            <Calendar
              onOpenCourse={openCourse}
              onDropCourse={(course) => cartRef.current?.tryOn(course)}
            />
            {!cartBeside && <div className="mt-4">{cart}</div>}
          </aside>
          {cartBeside && <aside className={`animate-enter ${STICKY}`}>{cart}</aside>}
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
