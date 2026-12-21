import { request } from './client'
import type { components as PaymockComponents } from './generated/paymock.d.ts'
import type { components as ShopComponents } from './generated/shop.d.ts'
import type { Page } from './shop'

type ShopSchemas = ShopComponents['schemas']
type PaymockSchemas = PaymockComponents['schemas']

// The operator panels go through /panel/api: the proxy (Vite, nginx) puts the server key on the request (D-0040).
// No token here: a panel 401 means the proxy has no key and never ends the customer's session (client.ts).
const SHOP_BASE = '/panel/api/shop/v1/reconciliation'
const PAYMOCK_BASE = '/panel/api/paymock/v1'

// --- Reconciliation of shop (web-shop-reconciliation-panel.md) ---

export type ReconciliationRun = ShopSchemas['ReconciliationRunOut']
export type ReconciliationRunPage = ShopSchemas['ReconciliationRunPageOut']
export type ReconciliationItem = ShopSchemas['ReconciliationItemOut']
export type ReconciliationItemPage = ShopSchemas['ReconciliationItemPageOut']

export const ReconciliationStatus = {
  RUNNING: 'running',
  SUCCEEDED: 'succeeded',
  FAILED: 'failed',
  ABANDONED: 'abandoned',
} as const satisfies Record<string, ShopSchemas['ReconciliationStatus']>

export const ReconciliationTrigger = {
  SCHEDULE: 'schedule',
  MANUAL: 'manual',
} as const satisfies Record<string, ShopSchemas['ReconciliationTrigger']>

export const ReconciliationAction = {
  RECOVERED: 'recovered',
  MARKED_FAILED: 'marked_failed',
  MARKED_EXPIRED: 'marked_expired',
  ALREADY_APPLIED: 'already_applied',
  UNKNOWN_PAYMENT: 'unknown_payment',
} as const satisfies Record<string, ShopSchemas['ReconciliationAction']>

export const ReconciliationFailure = {
  OPERATOR_UNAVAILABLE: 'operator_unavailable',
  OPERATOR_REJECTED: 'operator_rejected',
  FEED_BEHIND_CURSOR: 'feed_behind_cursor',
  EVENT_FAILED: 'event_failed',
} as const satisfies Record<string, ShopSchemas['ReconciliationFailure']>

export function listRuns(page: Page): Promise<ReconciliationRunPage> {
  return request<ReconciliationRunPage>('GET', `${SHOP_BASE}/runs`, { query: page })
}

export function getRun(runId: string): Promise<ReconciliationRun> {
  return request<ReconciliationRun>('GET', `${SHOP_BASE}/runs/${encodeURIComponent(runId)}`)
}

// Synchronous: answers with the finished run (succeeded or failed), possibly after tens of seconds.
// 409 reconciliation_in_progress carries extra.run_id of the run already going.
export function startRun(): Promise<ReconciliationRun> {
  return request<ReconciliationRun>('POST', `${SHOP_BASE}/runs`)
}

export function listRunItems(runId: string, page: Page): Promise<ReconciliationItemPage> {
  return request<ReconciliationItemPage>('GET', `${SHOP_BASE}/runs/${encodeURIComponent(runId)}/items`, {
    query: page,
  })
}

// --- Webhook faults of paymock (web-paymock-fault-panel.md) ---

export type FaultRule = PaymockSchemas['FaultRuleOut']
export type FaultRulePage = PaymockSchemas['FaultRulePageOut']
export type FaultRuleInput = PaymockSchemas['FaultRuleIn']
export type Delivery = PaymockSchemas['DeliveryOut']
export type DeliveryPage = PaymockSchemas['DeliveryPageOut']

export const FaultMode = {
  DELIVER: 'deliver',
  DROP: 'drop',
  DELAY: 'delay',
} as const satisfies Record<string, PaymockSchemas['FaultMode']>

export const EventType = {
  PAYMENT_SUCCEEDED: 'payment.succeeded',
  PAYMENT_FAILED: 'payment.failed',
  PAYMENT_EXPIRED: 'payment.expired',
} as const satisfies Record<string, PaymockSchemas['EventType']>

export const DeliveryStatus = {
  SCHEDULED: 'scheduled',
  DELIVERED: 'delivered',
  FAILED: 'failed',
  DROPPED: 'dropped',
} as const satisfies Record<string, PaymockSchemas['DeliveryStatus']>

export const DeliveryTrigger = {
  AUTO: 'auto',
  MANUAL: 'manual',
} as const satisfies Record<string, PaymockSchemas['DeliveryTrigger']>

export const DeliveryFailure = {
  TIMEOUT: 'timeout',
  CONNECTION_ERROR: 'connection_error',
  HTTP_STATUS: 'http_status',
} as const satisfies Record<string, PaymockSchemas['DeliveryFailure']>

export function listFaultRules(page: Page): Promise<FaultRulePage> {
  return request<FaultRulePage>('GET', `${PAYMOCK_BASE}/fault-rules`, { query: page })
}

// Applies only to events recorded after it; one rule per event, a payment_id rule wins over an event_type one.
export function createFaultRule(input: FaultRuleInput): Promise<FaultRule> {
  return request<FaultRule>('POST', `${PAYMOCK_BASE}/fault-rules`, { body: input })
}

export function deleteFaultRule(ruleId: string): Promise<void> {
  return request<void>('DELETE', `${PAYMOCK_BASE}/fault-rules/${encodeURIComponent(ruleId)}`)
}

export function listDeliveries(page: Page): Promise<DeliveryPage> {
  return request<DeliveryPage>('GET', `${PAYMOCK_BASE}/webhook-deliveries`, { query: page })
}

// 202: a new manual delivery of the event past every fault rule; it is sent in the background.
export function redeliver(eventId: string): Promise<Delivery> {
  return request<Delivery>('POST', `${PAYMOCK_BASE}/events/${encodeURIComponent(eventId)}/redeliver`)
}
