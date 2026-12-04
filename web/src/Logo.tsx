// The RedwoodSearch logo: a redwood inside a magnifying glass. Pick the version by background:
// - color: the full watercolor (landing page hero)
// - white: on dark green (nav bar, assistant avatar)
// - green: on cream or white (empty states)
// - dark:  black ink, for light backgrounds where green clashes
export type LogoVariant = 'color' | 'green' | 'white' | 'dark'

export function Logo({
  variant,
  className,
  decorative = false,
}: {
  variant: LogoVariant
  className?: string
  decorative?: boolean // true when text next to it already says "RedwoodSearch"
}) {
  return (
    <img
      src={`/brand/logo-${variant}.png`}
      alt={decorative ? '' : 'RedwoodSearch'}
      aria-hidden={decorative || undefined}
      draggable={false}
      className={`object-contain select-none ${className ?? ''}`}
    />
  )
}
