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

// Google's own "Sign in with Google" button. Google gives us an ID token; the server checks it and
// lets in only verified stanford.edu accounts.
export function GoogleSignInButton({ onSignedIn }: { onSignedIn: () => void }) {
  const { signIn } = useAuth()
  const slot = useRef<HTMLDivElement>(null)
  const [error, setError] = useState<string | null>(null)
  const [signingIn, setSigningIn] = useState(false)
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
        google.renderButton(slot.current, { theme: 'outline', size: 'large', shape: 'pill', text: 'signin_with' })
      })
      .catch((e: Error) => !cancelled && setError(e.message || "Couldn't load Google sign-in."))
    return () => {
      cancelled = true
    }
  }, [signIn])

  return (
    <div className="flex flex-col items-center gap-3">
      <div ref={slot} className="min-h-11" />
      {signingIn && <p className="animate-pulse text-sm text-redwood-50">Signing you in…</p>}
      {error && (
        <p role="alert" className="max-w-sm rounded-xl bg-redwood-900/70 px-4 py-2 text-sm text-cream">
          {error}
        </p>
      )}
    </div>
  )
}
