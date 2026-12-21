import { useCallback, useState } from 'react'

import { ApiError } from '../api/client'
import { ErrorCode, errorText } from '../api/errors'
import { payOrder, type Order } from '../api/shop'
import { useRequiredSession, useSession } from '../auth/useSession'

export const PayOutcomeKind = {
  PAID: 'paid',
  INSUFFICIENT_FUNDS: 'insufficient_funds',
  BUSY: 'busy',
  ERROR: 'error',
} as const

export type PayResult =
  | { kind: typeof PayOutcomeKind.PAID; order: Order }
  | { kind: typeof PayOutcomeKind.INSUFFICIENT_FUNDS; amount: string; balance: string }
  | { kind: typeof PayOutcomeKind.BUSY; retryAfter: number | null }
  | { kind: typeof PayOutcomeKind.ERROR; message: string }

export type PayState =
  | { status: 'idle' }
  | { status: 'pending'; orderId: string }
  | { status: 'done'; orderId: string; result: PayResult }

// Pay one order at a time; the outcome drives PayOutcome. Paying is idempotent, so retry is just pay again.
export function usePayOrder(onPaid?: (order: Order) => void) {
  const { token } = useRequiredSession()
  const { refreshAccount } = useSession()
  const [state, setState] = useState<PayState>({ status: 'idle' })

  const pay = useCallback(
    async (orderId: string) => {
      setState({ status: 'pending', orderId })
      let result: PayResult
      try {
        const order = await payOrder(token, orderId)
        result = { kind: PayOutcomeKind.PAID, order }
        onPaid?.(order)
      } catch (error) {
        result = toPayResult(error)
      }
      setState({ status: 'done', orderId, result })
      if (result.kind === PayOutcomeKind.PAID || result.kind === PayOutcomeKind.INSUFFICIENT_FUNDS) {
        await refreshAccount()
      }
    },
    [token, onPaid, refreshAccount],
  )

  const reset = useCallback(() => setState({ status: 'idle' }), [])

  return { state, pay, reset }
}

function toPayResult(error: unknown): PayResult {
  if (error instanceof ApiError) {
    if (error.code === ErrorCode.INSUFFICIENT_FUNDS) {
      return {
        kind: PayOutcomeKind.INSUFFICIENT_FUNDS,
        amount: String(error.extra.amount ?? ''),
        balance: String(error.extra.balance ?? ''),
      }
    }
    if (error.code === ErrorCode.BUSY || error.code === ErrorCode.OVERLOADED) {
      return { kind: PayOutcomeKind.BUSY, retryAfter: error.retryAfter }
    }
  }
  return { kind: PayOutcomeKind.ERROR, message: errorText(error) }
}
