import { request } from './client'
import type { components } from './generated/paymock.d.ts'

type Schemas = components['schemas']

export type Payment = Schemas['PaymentOut']
export type PublicPayment = Schemas['PublicPaymentOut']
export type Card = Schemas['CardIn']

export const PaymentStatus = {
  REQUIRES_PAYMENT: 'requires_payment',
  SUCCEEDED: 'succeeded',
  FAILED: 'failed',
  EXPIRED: 'expired',
} as const satisfies Record<string, Schemas['PaymentStatus']>

const CURRENCY: Schemas['CreatePaymentIn']['currency'] = 'USD'

// Dev-only: the Vite proxy route adds the merchant key (vite.config.ts). In 5.3 the shop creates the payment.
// Callers gate it with import.meta.env.DEV so a production build has no path to it.
export function devCreatePayment(amount: string): Promise<Payment> {
  const body: Schemas['CreatePaymentIn'] = {
    amount,
    currency: CURRENCY,
    merchant_reference: `spa-dev-${crypto.randomUUID()}`,
  }
  return request<Payment>('POST', '/dev/paymock/payments', {
    body,
    headers: { 'Idempotency-Key': crypto.randomUUID() },
  })
}

// Public endpoint: the client secret authorizes it, no key and no session.
export function confirmPayment(paymentId: string, clientSecret: string, card: Card): Promise<PublicPayment> {
  const body: Schemas['ConfirmPaymentIn'] = { client_secret: clientSecret, card }
  return request<PublicPayment>('POST', `/api/paymock/v1/payments/${encodeURIComponent(paymentId)}/confirm`, { body })
}
