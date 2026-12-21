import type { AccessToken, Customer } from '../api/shop'

// Demo JWT per browser tab: sessionStorage survives a reload, two tabs can hold two customers.
export type Session = {
  token: string
  // Epoch milliseconds; the server rejects the token after it anyway, this only avoids a doomed request.
  expiresAt: number
  customer: Customer
}

const STORAGE_KEY = 'payrecon.session'
const MS_PER_SECOND = 1000

export function sessionFromToken(accessToken: AccessToken, now: number = Date.now()): Session {
  return {
    token: accessToken.access_token,
    expiresAt: now + accessToken.expires_in * MS_PER_SECOND,
    customer: accessToken.customer,
  }
}

export function isExpired(session: Session, now: number = Date.now()): boolean {
  return session.expiresAt <= now
}

export function loadSession(): Session | null {
  const raw = sessionStorage.getItem(STORAGE_KEY)
  if (raw === null) return null
  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch {
    parsed = null
  }
  if (!isSession(parsed) || isExpired(parsed)) {
    sessionStorage.removeItem(STORAGE_KEY)
    return null
  }
  return parsed
}

export function saveSession(session: Session): void {
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify(session))
}

export function clearSession(): void {
  sessionStorage.removeItem(STORAGE_KEY)
}

function isSession(value: unknown): value is Session {
  if (typeof value !== 'object' || value === null) return false
  const candidate = value as Record<string, unknown>
  const customer = candidate.customer as Record<string, unknown> | null | undefined
  return (
    typeof candidate.token === 'string' &&
    typeof candidate.expiresAt === 'number' &&
    typeof customer === 'object' &&
    customer !== null &&
    typeof customer.id === 'string' &&
    typeof customer.name === 'string'
  )
}
