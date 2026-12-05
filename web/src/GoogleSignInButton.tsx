import { useEffect, useRef, useState } from 'react'
import { fetchAuthConfig } from './api.ts'
import { useAuth } from './auth.ts'

// The parts of Google's sign-in script (accounts.google.com/gsi/client) used here.
type GoogleIdentity = {
  initialize: (config: {
    client_id: string
    callback: (response: { credential: string }) => void
    hd?: string
  }) => void
  renderButton: (parent: HTMLElement, options: Record<string, string | number>) => void
}

declare global {
  interface Window {
    google?: { accounts: { id: GoogleIdentity } }
  }
}

let loading: Promise<GoogleIdentity> | null = null

function loadGoogle(): Promise<GoogleIdentity> {
  if (window.google) return Promise.resolve(window.google.accounts.id)
  loading ??= new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = 'https://accounts.google.com/gsi/client'
    script.async = true
    script.onload = () => (window.google ? resolve(window.google.accounts.id) : reject(new Error()))
    script.onerror = () => {
      loading = null
      reject(new Error("Couldn't load Google sign-in. Check your connection and reload."))
    }
    document.head.append(script)
  })
  return loading
}

// Width of our sign-in pill; Google's button is rendered at the same width so it covers it exactly.
const BUTTON_WIDTH = 280

// "Sign in with Google" in our own cream pill. Google's button can't be restyled, so the real one sits
// on top of ours, almost fully transparent: clicks and keyboard focus go to Google's button, and we
// still get Google's ID token, which the server checks before letting in verified stanford.edu
// accounts. Our pill keeps Google's branding rules: the "G" logo and the words "Sign in with Google".
export function GoogleSignInButton({ onSignedIn }: { onSignedIn: () => void }) {
  const { signIn } = useAuth()
  const slot = useRef<HTMLDivElement>(null)
  const [error, setError] = useState<string | null>(null)
  const [signingIn, setSigningIn] = useState(false)
  const [ready, setReady] = useState(false)
  const latestOnSignedIn = useRef(onSignedIn)
  useEffect(() => {
    latestOnSignedIn.current = onSignedIn
  }, [onSignedIn])

  useEffect(() => {
    let cancelled = false
    Promise.all([fetchAuthConfig(), loadGoogle()])
      .then(([config, google]) => {
        if (cancelled || !slot.current) return
        if (!config.google_client_id) {
          setError("Sign-in isn't set up on this server yet.")
          return
        }
        google.initialize({
          client_id: config.google_client_id,
          hd: 'stanford.edu', // only a hint for Google's account picker; the server enforces it
          callback: ({ credential }) => {
            setError(null)
            setSigningIn(true)
            signIn(credential)
              .then(() => latestOnSignedIn.current())
              .catch((e: Error) => setError(e.message))
              .finally(() => setSigningIn(false))
          },
        })
        google.renderButton(slot.current, {
          theme: 'outline',
          size: 'large',
          shape: 'pill',
          text: 'signin_with',
          width: BUTTON_WIDTH,
        })
        setReady(true)
      })
      .catch((e: Error) => !cancelled && setError(e.message || "Couldn't load Google sign-in."))
    return () => {
      cancelled = true
    }
  }, [signIn])

  return (
    <div className="flex flex-col items-center gap-3">
      <div
        className={`group relative h-13 transition-opacity duration-500 ${error ? 'hidden' : ready ? '' : 'opacity-60'}`}
        style={{ width: BUTTON_WIDTH }}
      >
        <span
          aria-hidden="true"
          className="pointer-events-none flex h-full items-center justify-center gap-3 rounded-full border-2 border-cream bg-cream font-label text-lg font-bold text-redwood-800 shadow-[0_0_12px_rgb(255_255_255/0.5),0_0_36px_rgb(255_255_255/0.45),0_8px_20px_rgb(0_0_0/0.2)] transition duration-300 ease-(--ease-soft) group-hover:-translate-y-0.5 group-hover:bg-white group-hover:shadow-[0_0_16px_rgb(255_255_255/0.7),0_0_56px_rgb(255_255_255/0.6),0_10px_24px_rgb(0_0_0/0.25)] group-focus-within:ring-4 group-focus-within:ring-redwood-300 group-active:scale-95"
        >
          <GoogleLogo />
          Sign in with Google
          <ArrowIcon />
        </span>
        {/* Google's real button, stretched over ours. Opacity 0.01, not 0, keeps it clickable everywhere. */}
        <div ref={slot} className="absolute inset-0 flex scale-y-[1.3] items-center justify-center opacity-[0.01]" />
      </div>
      {signingIn && <p className="animate-pulse text-sm text-redwood-50">Signing you in…</p>}
      {error && (
        <p role="alert" className="max-w-sm rounded-xl bg-redwood-900/70 px-4 py-2 text-sm text-cream">
          {error}
        </p>
      )}
    </div>
  )
}

// Trailing arrow; it nudges right when the button is hovered.
function ArrowIcon() {
  return (
    <svg
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={2.25}
      strokeLinecap="round"
      strokeLinejoin="round"
      className="size-5 transition-transform duration-300 ease-(--ease-spring) group-hover:translate-x-1"
      aria-hidden="true"
    >
      <path d="M4 10h12M11 5l5 5-5 5" />
    </svg>
  )
}

// Google's four-color "G", as their branding guidelines require on custom sign-in buttons.
function GoogleLogo() {
  return (
    <svg viewBox="0 0 48 48" className="size-6" aria-hidden="true">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  )
}
