import { useAuth } from './auth.ts'
import { Logo } from './Logo.tsx'
import { usePlan } from './plan.ts'
import { Grove, Treeline } from './Redwoods.tsx'

export type Tab = 'home' | 'browse' | 'assistant' | 'profile'

const TABS: { id: Exclude<Tab, 'home'>; label: string }[] = [
  { id: 'browse', label: 'Browse courses' },
  { id: 'assistant', label: 'AI assistant' },
  { id: 'profile', label: 'My profile' },
]

export function NavBar({ tab, onChange }: { tab: Tab; onChange: (tab: Tab) => void }) {
  const { user, signOut } = useAuth()
  const plan = usePlan()

  async function leave() {
    await plan.flush() // save the last change first; the session key stops working after this
    await signOut()
    window.location.hash = ''
  }

  return (
    <nav className="animate-fade-down sticky top-0 z-10 overflow-hidden bg-redwood-800 text-cream shadow-md shadow-redwood-900/20">
      {/* A far-off forest edge along the bottom, behind everything. */}
      <Treeline color="var(--color-redwood-700)" className="absolute inset-x-0 bottom-0 opacity-70" />
      <div className="relative mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
        <a href="#home" onClick={() => onChange('home')} className="flex items-center gap-2">
          <Logo variant="white" decorative className="size-9" />
          <span className="font-display text-2xl font-black tracking-tight">RedwoodSearch</span>
        </a>
        <div role="tablist" aria-label="Sections" className="relative grid grid-cols-3 gap-1 rounded-full bg-redwood-900/40 p-1">
          {/* One cream pill slides under whichever tab is selected. */}
          <span
            aria-hidden="true"
            className="absolute inset-y-1 left-1 w-[calc((100%-1rem)/3)] rounded-full bg-cream shadow-sm transition-transform duration-500 ease-(--ease-spring)"
            style={{ transform: `translateX(calc(${Math.max(0, TABS.findIndex((t) => t.id === tab))} * (100% + 0.25rem)))` }}
          />
          {TABS.map(({ id, label }) => (
            <a
              key={id}
              href={`#${id}`}
              role="tab"
              aria-selected={tab === id}
              onClick={() => onChange(id)}
              className={`relative rounded-full px-4 py-1.5 text-center font-label text-sm font-bold transition duration-300 ${
                tab === id ? 'text-redwood-800' : 'text-redwood-100 hover:bg-redwood-700/60'
              }`}
            >
              {id === 'assistant' && <span aria-hidden="true">✨ </span>}
              {label}
            </a>
          ))}
        </div>
        {/* Three little redwoods standing on the bottom edge of the bar. */}
        <Grove
          className="-mb-3 hidden self-end md:inline-flex"
          trees={[
            [32, 'var(--color-redwood-400)'],
            [48, 'var(--color-redwood-300)', true],
            [38, 'var(--color-redwood-500)', true],
          ]}
        />
        {user && (
          <div className="ml-auto flex items-center gap-3">
            {user.picture_url && (
              <img src={user.picture_url} alt="" referrerPolicy="no-referrer" className="size-8 rounded-full" />
            )}
            <span className="hidden text-sm font-semibold text-redwood-50 sm:inline">{user.name.split(' ')[0] || user.email}</span>
            <button
              type="button"
              onClick={leave}
              className="cursor-pointer rounded-full px-3 py-1.5 font-label text-sm font-bold text-redwood-100 transition hover:bg-redwood-700/60"
            >
              Sign out
            </button>
          </div>
        )}
      </div>
    </nav>
  )
}
