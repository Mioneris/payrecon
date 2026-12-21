import { request } from './client'
import type { components } from './generated/paymock.d.ts'

type Schemas = components['schemas']

export type PublicPayment = Schemas['PublicPaymentOut']
export type Card = Schemas['CardIn']

export const PaymentStatus = {
  REQUIRES_PAYMENT: 'requires_payment',
  SUCCEEDED: 'succeeded',
  FAILED: 'failed',
  EXPIRED: 'expired',
} as const satisfies Record<string, Schemas['PaymentStatus']>

// Public endpoint: the client secret authorizes it, no key and no session.
export function confirmPayment(paymentId: string, clientSecret: string, card: Card): Promise<PublicPayment> {
  const body: Schemas['ConfirmPaymentIn'] = { client_secret: clientSecret, card }
  return request<PublicPayment>('POST', `/api/paymock/v1/payments/${encodeURIComponent(paymentId)}/confirm`, { body })
}
