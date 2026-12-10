import type { CSSProperties } from 'react'

// Little decorative redwoods: a tall, narrow tree of three rounded tiers on a reddish trunk, swaying
// gently from its base. `face` adds dot eyes, rosy cheeks, and a smile. Always decorative
// (aria-hidden), and colors are CSS colors so they work on dark green and on light backgrounds.
export function Redwood({
  height,
  leaf = 'var(--color-redwood-500)',
  trunk = 'var(--color-trunk)',
  face = false,
  sway = 4,
  delay = 0,
  className = '',
}: {
  height: number // pixels; width follows at 3:5
  leaf?: string
  trunk?: string
  face?: boolean
  sway?: number // seconds per swing; 0 holds still
  delay?: number // seconds into the swing, so neighbors don't move in step
  className?: string
}) {
  const style: CSSProperties = sway
    ? { animation: `sway ${sway}s ease-in-out ${-delay}s infinite alternate` }
    : {}
  return (
    <svg
      viewBox="0 0 24 40"
      width={(height * 3) / 5}
      height={height}
      aria-hidden="true"
      className={`shrink-0 origin-bottom overflow-visible ${className}`}
      style={style}
    >
      <path d="M10.2 30h3.6l1 9.2a.8.8 0 0 1-.8.8H10a.8.8 0 0 1-.8-.8z" fill={trunk} />
      {/* Tiers drawn with a thick round stroke in the same color, which rounds every corner. */}
      <g fill={leaf} stroke={leaf} strokeWidth={2.2} strokeLinejoin="round">
        <path d="M12 2 17 12H7z" />
        <path d="M12 8 19 20H5z" />
        <path d="M12 15 21 30H3z" />
      </g>
      {face && (
        <g>
          <circle cx="9.6" cy="23.6" r="1.05" fill="#2d1e15" />
          <circle cx="14.4" cy="23.6" r="1.05" fill="#2d1e15" />
          <circle cx="7.6" cy="25.8" r="1.1" fill="#f4a6a0" opacity={0.85} />
          <circle cx="16.4" cy="25.8" r="1.1" fill="#f4a6a0" opacity={0.85} />
          <path d="M10.8 25.6q1.2 1.1 2.4 0" fill="none" stroke="#2d1e15" strokeWidth={0.8} strokeLinecap="round" />
        </g>
      )}
    </svg>
  )
}

// A row of trees standing on one baseline. Each entry is [height, leaf color, face?].
export function Grove({
  trees,
  className = '',
}: {
  trees: [number, string, boolean?][]
  className?: string
}) {
  return (
    <span aria-hidden="true" className={`pointer-events-none inline-flex items-end ${className}`}>
      {trees.map(([height, leaf, face], i) => (
        <Redwood key={i} height={height} leaf={leaf} face={face} sway={3.5 + (i % 3) * 0.7} delay={i * 1.3} />
      ))}
    </span>
  )
}

// A far-off treeline of small, still silhouettes, for along the bottom of the nav bar. Heights repeat
// in an uneven pattern so it reads as a forest edge rather than a fence; enough trees to fill a wide
// screen, with the overflow clipped.
const SKYLINE = [14, 22, 17, 28, 19, 12, 24, 16, 30, 18, 13, 21, 26, 15, 20]

export function Treeline({ count = 170, color, className = '' }: { count?: number; color: string; className?: string }) {
  return (
    <div aria-hidden="true" className={`pointer-events-none flex items-end overflow-hidden ${className}`}>
      {Array.from({ length: count }, (_, i) => (
        <Redwood key={i} height={SKYLINE[i % SKYLINE.length]} leaf={color} trunk={color} sway={0} className="-mx-px" />
      ))}
    </div>
  )
}
