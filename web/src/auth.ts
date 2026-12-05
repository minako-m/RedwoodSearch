import { createContext, useContext } from 'react'
import type { Me } from './api.ts'

export type Auth = {
  user: Me | null // null: signed out, so only the landing page shows
  signIn: (googleCredential: string) => Promise<void>
  signOut: () => Promise<void>
}

// Filled in by <AuthProvider>.
export const AuthContext = createContext<Auth | null>(null)

export function useAuth(): Auth {
  const auth = useContext(AuthContext)
  if (auth === null) throw new Error('useAuth must be used inside <AuthProvider>')
  return auth
}
