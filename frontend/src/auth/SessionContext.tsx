import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'

import { setUnauthorizedHandler } from '../api/client'
import { getAccount, type AccessToken, type Account } from '../api/shop'
import { clearSession, isExpired, loadSession, saveSession, sessionFromToken, type Session } from './session'
import { SessionContext, useSession, type SessionValue } from './useSession'

const EXPIRED_NOTICE = 'Сессия истекла, войдите снова'
// setTimeout overflows past 2^31-1 ms (~24.8 days); the demo TTL is a day, the clamp is a guard.
const MAX_TIMEOUT_MS = 2_147_483_647

export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(loadSession)
  const [notice, setNotice] = useState<string | null>(null)
  const [account, setAccount] = useState<Account | null>(null)

  const logout = useCallback((reason?: string) => {
    clearSession()
    setSession(null)
    setAccount(null)
    setNotice(reason ?? null)
  }, [])

  const login = useCallback((accessToken: AccessToken) => {
    const next = sessionFromToken(accessToken)
    saveSession(next)
    setSession(next)
    setAccount(null)
    setNotice(null)
  }, [])

  // Any 401 on an authorized request: the signing key is per api process, a restart voids every token.
  useEffect(() => {
    setUnauthorizedHandler(() => logout(EXPIRED_NOTICE))
    return () => setUnauthorizedHandler(null)
  }, [logout])

  useEffect(() => {
    if (session === null) return
    const timer = setTimeout(
      () => logout(EXPIRED_NOTICE),
      Math.min(Math.max(session.expiresAt - Date.now(), 0), MAX_TIMEOUT_MS),
    )
    return () => clearTimeout(timer)
  }, [session, logout])

  const token = session?.token ?? null

  // A failed load leaves "—" in the header; a 401 has already ended the session through the client handler.
  useEffect(() => {
    if (token === null) return
    let ignore = false
    getAccount(token).then(
      (loaded) => !ignore && setAccount(loaded),
      () => !ignore && setAccount(null),
    )
    return () => {
      ignore = true
    }
  }, [token])

  const refreshAccount = useCallback(async () => {
    if (token === null) return
    try {
      setAccount(await getAccount(token))
    } catch {
      setAccount(null)
    }
  }, [token])

  const value = useMemo<SessionValue>(
    () => ({ session, notice, account, login, logout, refreshAccount }),
    [session, notice, account, login, logout, refreshAccount],
  )
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}

// Pages under it can rely on a session: without one (or with an expired one) the user lands on /login.
export function RequireSession({ children }: { children: ReactNode }) {
  const { session } = useSession()
  const location = useLocation()
  if (session === null || isExpired(session)) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  return children
}
