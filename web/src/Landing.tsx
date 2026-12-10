import { useAuth } from './auth.ts'
import { GoogleSignInButton } from './GoogleSignInButton.tsx'
import { Logo } from './Logo.tsx'
import type { Tab } from './NavBar.tsx'

// Signed out, the landing page is the whole site: it offers Google sign-in (stanford.edu only).
export function Landing({ onStart, onSignedIn }: { onStart: (tab: Tab) => void; onSignedIn?: () => void }) {
  const { user } = useAuth()
  return (
    <section
      aria-label="Welcome"
      className="relative isolate flex min-h-screen items-center justify-center overflow-hidden px-4 py-16 text-center"
    >
      {/* Looking up into a redwood grove, tinted green so the text stays readable. */}
      <img
        src="/brand/redwoods.jpg"
        alt=""
        aria-hidden="true"
        className="animate-drift absolute inset-0 -z-20 h-full w-full object-cover"
      />
      <div
        aria-hidden="true"
        className="absolute inset-0 -z-10 bg-gradient-to-b from-redwood-900/90 via-redwood-700/70 to-redwood-900/90"
      />
      {/* Warm redwood-bark light rising from the bottom. */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 -z-10 bg-[radial-gradient(ellipse_70%_50%_at_50%_100%,rgb(200_164_124/0.22)_0%,transparent_70%)]"
      />

      <div className="flex w-full max-w-2xl min-w-0 flex-col items-center">
        {/* No background shape: a glow along the logo's outline makes it stand out on the photo. */}
        <Logo variant="color" decorative className="logo-glow animate-fade-down size-40 sm:size-56" />

        <h1
          aria-label="RedwoodSearch"
          className="font-display animate-enter mt-8 text-5xl font-black tracking-tight whitespace-nowrap text-cream drop-shadow-lg [animation-delay:200ms] sm:text-7xl md:text-8xl"
        >
          {/* The second "o" is a magnifying glass that drops in, spins, and rocks to a stop; the label
              keeps the name "RedwoodSearch" for screen readers. */}
          Redwo
          <MagnifyingO />
          dSearch
        </h1>
        <p className="animate-enter mt-4 max-w-xl text-base [animation-delay:350ms] text-redwood-50 drop-shadow sm:text-xl">
          Plan your Stanford quarter in plain English. Real classes from the 2026–27 catalog, on a calendar that
          fits your week.
        </p>

        {!user && (
          <div className="animate-enter mt-10 flex flex-col items-center gap-3 [animation-delay:500ms]">
            <GoogleSignInButton onSignedIn={() => onSignedIn?.()} />
            <p className="text-sm text-redwood-50 drop-shadow">For Stanford students: sign in with your stanford.edu account.</p>
          </div>
        )}
        {user && (
        <div className="animate-enter mt-10 flex flex-wrap justify-center gap-3 [animation-delay:500ms]">
          <a
            href="#browse"
            onClick={() => onStart('browse')}
            className="rounded-full border-2 border-cream bg-cream px-6 py-3 font-bold text-redwood-800 shadow-lg transition hover:-translate-y-0.5 hover:bg-white"
          >
            Browse courses
          </a>
          <a
            href="#assistant"
            onClick={() => onStart('assistant')}
            className="rounded-full border-2 border-cream/80 px-6 py-3 font-bold text-cream backdrop-blur-sm transition hover:-translate-y-0.5 hover:bg-cream/10"
          >
            <span aria-hidden="true">✨ </span>
            Ask the AI assistant
          </a>
        </div>
        )}
      </div>
    </section>
  )
}

// A magnifying glass the size of a lowercase "o" in the title font, measured from Archivo Black at
// 100 units per em: the lens has the o's outline (59.5 wide, 55 tall, sitting on the baseline at
// y=56) and the svg takes the o's full width, so neighboring letters keep their usual spacing. The
// handle hangs below like a descender. Drawn in currentColor so it matches the title.
function MagnifyingO() {
  return (
    <svg
      viewBox="0 0 66.7 82"
      aria-hidden="true"
      className="animate-drop-swing mr-[-0.025em] inline-block h-[0.82em] w-[0.667em] overflow-visible align-[-0.26em]"
    >
      <ellipse cx="33.35" cy="29.6" rx="20.75" ry="18.6" fill="currentColor" fillOpacity={0.12} stroke="currentColor" strokeWidth={18} />
      {/* A glint on the glass. */}
      <path d="M26.5 29.5a7 6 0 0 1 6-6" fill="none" stroke="currentColor" strokeWidth={3} strokeLinecap="round" opacity={0.6} />
      <path d="M46.5 50.5 60 74" stroke="currentColor" strokeWidth={15} strokeLinecap="round" />
    </svg>
  )
}
