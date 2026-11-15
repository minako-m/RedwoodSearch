import { TreeIcon } from './TreeIcon.tsx'

export type Tab = 'browse' | 'assistant'

const TABS: { id: Tab; label: string }[] = [
  { id: 'browse', label: 'Browse courses' },
  { id: 'assistant', label: 'AI assistant' },
]

export function NavBar({ tab, onChange }: { tab: Tab; onChange: (tab: Tab) => void }) {
  return (
    <nav className="sticky top-0 z-10 bg-redwood-800 text-cream shadow-md shadow-redwood-900/20">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
        <a href="#browse" onClick={() => onChange('browse')} className="flex items-center gap-2">
          <TreeIcon className="size-8" />
          <span className="text-xl font-extrabold tracking-tight">RedwoodSearch</span>
        </a>
        <div role="tablist" aria-label="Sections" className="flex gap-1 rounded-full bg-redwood-900/40 p-1">
          {TABS.map(({ id, label }) => (
            <a
              key={id}
              href={`#${id}`}
              role="tab"
              aria-selected={tab === id}
              onClick={() => onChange(id)}
              className={`rounded-full px-4 py-1.5 text-sm font-bold transition ${
                tab === id ? 'bg-cream text-redwood-800 shadow-sm' : 'text-redwood-100 hover:bg-redwood-700'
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
