import { type ReactNode, useState } from 'react'

// Slides content open and closed by animating its height. Nothing renders until the first open (so a
// course's details aren't fetched before anyone asks); after that it stays mounted while closed,
// which lets the close animate and keeps what was loaded.
export function Reveal({ open, children }: { open: boolean; children: ReactNode }) {
  const [opened, setOpened] = useState(open)
  if (open && !opened) setOpened(true)
  if (!opened) return null
  return (
    <div
      inert={!open}
      className={`grid transition-[grid-template-rows,opacity] duration-400 ease-(--ease-soft) starting:grid-rows-[0fr] starting:opacity-0 ${
        open ? 'grid-rows-[1fr] opacity-100' : 'grid-rows-[0fr] opacity-0'
      }`}
    >
      <div className="min-h-0 overflow-hidden">{children}</div>
    </div>
  )
}
