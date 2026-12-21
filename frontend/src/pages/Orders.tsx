import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router'

import { errorText } from '../api/errors'
import { listOrders, listProducts, OrderStatus, type Order, type OrderPage } from '../api/shop'
import { useRequiredSession } from '../auth/useSession'
import { Pager } from '../components/Pager'
import { PayOutcome } from '../components/PayOutcome'
import { usePayOrder } from '../components/usePayOrder'
import { formatMoney } from '../money'

const PAGE_LIMIT = 20

type Orders = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; page: OrderPage }

const dateFormat = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' })

export function Orders() {
  const { token } = useRequiredSession()
  const [searchParams, setSearchParams] = useSearchParams()
  const offset = parseOffset(searchParams.get('offset'))

  const [orders, setOrders] = useState<Orders>({ status: 'loading' })
  const [reload, setReload] = useState(0)
  // Product titles for the order rows: one request for the whole (short) catalog, not one per order.
  const [titles, setTitles] = useState<Map<string, string>>(new Map())

  useEffect(() => {
    let ignore = false
    listOrders(token, { limit: PAGE_LIMIT, offset }).then(
      (page) => !ignore && setOrders({ status: 'ready', page }),
      (error: unknown) => !ignore && setOrders({ status: 'error', message: errorText(error) }),
    )
    return () => {
      ignore = true
    }
  }, [token, offset, reload])

  useEffect(() => {
    let ignore = false
    listProducts().then(
      (items) => !ignore && setTitles(new Map(items.map((product) => [product.id, product.title]))),
      // Titles are cosmetic: without them the row shows the product id.
      () => undefined,
    )
    return () => {
      ignore = true
    }
  }, [])

  const replaceOrder = useCallback((paid: Order) => {
    setOrders((current) =>
      current.status === 'ready'
        ? {
            status: 'ready',
            page: { ...current.page, items: current.page.items.map((o) => (o.id === paid.id ? paid : o)) },
          }
        : current,
    )
  }, [])
  const { state: payState, pay, reset } = usePayOrder(replaceOrder)

  function goTo(nextOffset: number) {
    reset()
    setOrders({ status: 'loading' })
    setSearchParams(nextOffset === 0 ? {} : { offset: String(nextOffset) })
  }

  return (
    <section>
      <div className="page-head">
        <h1>Заказы</h1>
        {orders.status === 'ready' && <span className="muted">Всего: {orders.page.total}</span>}
      </div>

      {orders.status === 'loading' && <p className="muted">Загружаем заказы…</p>}
      {orders.status === 'error' && (
        <div className="alert alert--error">
          {orders.message}{' '}
          <button
            type="button"
            className="button button--link"
            onClick={() => {
              setOrders({ status: 'loading' })
              setReload((n) => n + 1)
            }}
          >
            Повторить
          </button>
        </div>
      )}
      {orders.status === 'ready' && orders.page.items.length === 0 && (
        <p className="empty">{offset === 0 ? 'Заказов пока нет — купите что-нибудь в каталоге.' : 'На этой странице пусто.'}</p>
      )}
      {orders.status === 'ready' && orders.page.items.length > 0 && (
        <>
          <ul className="order-list">
            {orders.page.items.map((order) => {
              const pending = payState.status === 'pending' && payState.orderId === order.id
              const outcome = payState.status === 'done' && payState.orderId === order.id ? payState : null
              return (
                <li key={order.id} className="card order">
                  <div className="order__row">
                    <div>
                      <div className="order__title">{titles.get(order.product_id) ?? order.product_id}</div>
                      <div className="muted order__meta">
                        {dateFormat.format(new Date(order.created_at))} · №{order.id.slice(-8)}
                      </div>
                    </div>
                    <div className="order__amount">{formatMoney(order.amount)}</div>
                    <span className={`chip chip--${order.status}`}>
                      {order.status === OrderStatus.PAID ? 'оплачен' : 'не оплачен'}
                    </span>
                    <div className="order__action">
                      {order.status === OrderStatus.UNPAID && (
                        <button
                          type="button"
                          className="button button--primary"
                          disabled={payState.status === 'pending'}
                          onClick={() => void pay(order.id)}
                        >
                          {pending ? 'Оплачиваем…' : 'Оплатить'}
                        </button>
                      )}
                    </div>
                  </div>
                  {outcome && (
                    <PayOutcome result={outcome.result} onRetry={() => void pay(order.id)} onClose={reset} />
                  )}
                </li>
              )
            })}
          </ul>
          <Pager
            limit={PAGE_LIMIT}
            offset={offset}
            total={orders.page.total}
            disabled={payState.status === 'pending'}
            onChange={goTo}
          />
        </>
      )}
    </section>
  )
}

function parseOffset(raw: string | null): number {
  const value = Number(raw)
  return Number.isInteger(value) && value > 0 ? value : 0
}
