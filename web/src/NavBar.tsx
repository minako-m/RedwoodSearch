import { Logo } from './Logo.tsx'

export type Tab = 'home' | 'browse' | 'assistant'

const TABS: { id: Exclude<Tab, 'home'>; label: string }[] = [
  { id: 'browse', label: 'Browse courses' },
  { id: 'assistant', label: 'AI assistant' },
]

export function NavBar({ tab, onChange }: { tab: Tab; onChange: (tab: Tab) => void }) {
  return (
    <nav className="animate-fade-down sticky top-0 z-10 bg-redwood-800 text-cream shadow-md shadow-redwood-900/20">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
        <a href="#home" onClick={() => onChange('home')} className="flex items-center gap-2">
          <Logo variant="white" decorative className="size-9" />
          <span className="font-display text-2xl font-black tracking-tight">RedwoodSearch</span>
        </a>
        <div role="tablist" aria-label="Sections" className="relative grid grid-cols-2 gap-1 rounded-full bg-redwood-900/40 p-1">
          {/* One cream pill slides under whichever tab is selected. */}
          <span
            aria-hidden="true"
            className="absolute inset-y-1 left-1 w-[calc(50%-0.375rem)] rounded-full bg-cream shadow-sm transition-transform duration-500 ease-(--ease-spring)"
            style={{ transform: tab === 'assistant' ? 'translateX(calc(100% + 0.25rem))' : 'none' }}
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
      </div>
    </nav>
  )
}
