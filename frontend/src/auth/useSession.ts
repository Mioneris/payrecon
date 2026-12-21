import { createContext, useContext } from 'react'

import type { AccessToken, Account } from '../api/shop'
import type { Session } from './session'

export type SessionValue = {
  session: Session | null
  // Why the last session ended, shown on the login screen; null after a plain logout.
  notice: string | null
  // Header balance: null until loaded or when loading failed.
  account: Account | null
  login: (accessToken: AccessToken) => void
  logout: (notice?: string) => void
  refreshAccount: () => Promise<void>
}

export const SessionContext = createContext<SessionValue | null>(null)

export function useSession(): SessionValue {
  const value = useContext(SessionContext)
  if (value === null) throw new Error('useSession outside SessionProvider')
  return value
}

// Pages under RequireSession use this to get a non-null session.
export function useRequiredSession(): Session {
  const { session } = useSession()
  if (session === null) throw new Error('useRequiredSession outside RequireSession')
  return session
}
