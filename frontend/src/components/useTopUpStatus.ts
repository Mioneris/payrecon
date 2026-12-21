import { useEffect, useState } from 'react'

import { errorText } from '../api/errors'
import { getTopUp, TopUpStatus, type TopUp } from '../api/shop'

// The shop pushes nothing: the balance level is read by polling GET /top-ups/{id}.
// After the operator answered, the webhook is due within seconds (dispatcher tick + first attempt): poll often.
// Before the card, only an abandoned payment's expiry can happen (the mock's 30 min): poll rarely.
const FAST_POLL_MS = 2_000
const SLOW_POLL_MS = 15_000

const FINAL_STATUSES: ReadonlySet<TopUp['status']> = new Set([
  TopUpStatus.SUCCEEDED,
  TopUpStatus.FAILED,
  TopUpStatus.EXPIRED,
])

export function isFinalTopUp(status: TopUp['status']): boolean {
  return FINAL_STATUSES.has(status)
}

type Polled = { id: string; topUp: TopUp | null; error: string | null }

export type TopUpStatusView = {
  // The last known state: the polled one, or the created one until the first answer.
  topUp: TopUp | null
  // Why the last poll failed; polling goes on, the next answer clears it.
  error: string | null
}

// Polls one top-up until it is final; stops on a final status, on another top-up and on unmount.
export function useTopUpStatus(token: string, created: TopUp | null, fast: boolean): TopUpStatusView {
  const [polled, setPolled] = useState<Polled | null>(null)

  const id = created?.id ?? null
  const own = polled !== null && polled.id === id ? polled : null
  const topUp = own?.topUp ?? created
  const final = topUp !== null && isFinalTopUp(topUp.status)

  useEffect(() => {
    if (id === null || final) return
    const topUpId = id
    let stopped = false
    let timer: ReturnType<typeof setTimeout> | undefined

    async function tick() {
      try {
        const next = await getTopUp(token, topUpId)
        if (stopped) return
        setPolled({ id: topUpId, topUp: next, error: null })
        if (isFinalTopUp(next.status)) return
      } catch (error) {
        if (stopped) return
        setPolled((current) => ({
          id: topUpId,
          topUp: current?.id === topUpId ? current.topUp : null,
          error: errorText(error),
        }))
      }
      timer = setTimeout(() => void tick(), fast ? FAST_POLL_MS : SLOW_POLL_MS)
    }

    // Switching to fast (the operator just answered) reads at once; the slow start waits a full interval.
    timer = setTimeout(() => void tick(), fast ? 0 : SLOW_POLL_MS)
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [token, id, fast, final])

  return { topUp, error: own?.error ?? null }
}
