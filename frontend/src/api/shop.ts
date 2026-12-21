import { request } from './client'
import type { components } from './generated/shop.d.ts'

type Schemas = components['schemas']

export type Customer = Schemas['CustomerOut']
export type AccessToken = Schemas['AccessTokenOut']
export type Product = Schemas['ProductOut']
export type Order = Schemas['OrderOut']
export type OrderPage = Schemas['OrderPageOut']
export type Account = Schemas['AccountOut']
export type LedgerEntry = Schemas['LedgerEntryOut']
export type LedgerEntryPage = Schemas['LedgerEntryPageOut']

export const OrderStatus = {
  UNPAID: 'unpaid',
  PAID: 'paid',
} as const satisfies Record<string, Schemas['OrderStatus']>

export const LedgerEntryKind = {
  ORDER_DEBIT: 'order_debit',
  TOPUP_CREDIT: 'topup_credit',
} as const satisfies Record<string, Schemas['LedgerEntryKind']>

export type Page = { limit: number; offset: number }

const BASE = '/api/shop/v1'
// The backend caps every list at 100; the demo lists are far shorter.
const MAX_PAGE_LIMIT = 100

export async function listDemoCustomers(): Promise<Customer[]> {
  const page = await request<Schemas['CustomerPageOut']>('GET', `${BASE}/demo/customers`, {
    query: { limit: MAX_PAGE_LIMIT, offset: 0 },
  })
  return page.items
}

export function demoLogin(customerId: string): Promise<AccessToken> {
  const body: Schemas['DemoLoginIn'] = { customer_id: customerId }
  return request<AccessToken>('POST', `${BASE}/demo/login`, { body })
}

export async function listProducts(): Promise<Product[]> {
  const page = await request<Schemas['ProductPageOut']>('GET', `${BASE}/products`, {
    query: { limit: MAX_PAGE_LIMIT, offset: 0 },
  })
  return page.items
}

export function placeOrder(token: string, productId: string): Promise<Order> {
  const body: Schemas['PlaceOrderIn'] = { product_id: productId }
  return request<Order>('POST', `${BASE}/orders`, { token, body })
}

export function listOrders(token: string, page: Page): Promise<OrderPage> {
  return request<OrderPage>('GET', `${BASE}/orders`, { token, query: page })
}

// Idempotent on the backend: a retry after busy or a lost response is safe.
export function payOrder(token: string, orderId: string): Promise<Order> {
  return request<Order>('POST', `${BASE}/orders/${encodeURIComponent(orderId)}/pay`, { token })
}

export function getAccount(token: string): Promise<Account> {
  return request<Account>('GET', `${BASE}/account`, { token })
}

// Newest first; amounts are signed decimal strings ("-80.00" debit, "100.00" credit).
export function listLedger(token: string, page: Page): Promise<LedgerEntryPage> {
  return request<LedgerEntryPage>('GET', `${BASE}/account/ledger`, { token, query: page })
}
