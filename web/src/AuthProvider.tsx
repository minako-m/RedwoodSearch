import { type ReactNode, useCallback, useEffect, useState } from 'react'
import { fetchMe, onSignedOut, signInWithGoogle, signOut as endSession, storedSession, storeSession } from './api.ts'
import { AuthContext } from './auth.ts'

// Who's signed in. A saved session shows the app right away; the server re-checks it in the
// background, and any "not signed in" answer from the server returns the student to the landing page.
export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState(() => storedSession()?.user ?? null)

  useEffect(() => onSignedOut(() => setUser(null)), [])

  useEffect(() => {
    const session = storedSession()
    if (!session) return
    fetchMe()
      .then((me) => {
        if (storedSession()?.token !== session.token) return // signed out while this was loading
        storeSession({ ...session, user: me })
        setUser(me)
      })
      .catch(() => {}) // a 401 already signed out; otherwise keep going and let later requests retry
  }, [])

  const signIn = useCallback(async (googleCredential: string) => {
    setUser((await signInWithGoogle(googleCredential)).user)
  }, [])

  const signOut = useCallback(async () => {
    await endSession()
    setUser(null)
  }, [])

  return <AuthContext.Provider value={{ user, signIn, signOut }}>{children}</AuthContext.Provider>
}
