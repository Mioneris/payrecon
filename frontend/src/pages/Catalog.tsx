import { useEffect, useState } from 'react'

import { errorText } from '../api/errors'
import { listProducts, placeOrder, type Product } from '../api/shop'
import { useRequiredSession } from '../auth/useSession'
import { PayOutcome } from '../components/PayOutcome'
import { usePayOrder } from '../components/usePayOrder'
import { formatMoney } from '../money'

type Products = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; items: Product[] }

// "Buy" = create the order, then pay it from the balance right away.
export function Catalog() {
  const { token } = useRequiredSession()
  const [products, setProducts] = useState<Products>({ status: 'loading' })
  const [reload, setReload] = useState(0)
  // Product whose purchase is in flight or whose outcome is shown.
  const [activeProductId, setActiveProductId] = useState<string | null>(null)
  const [placing, setPlacing] = useState(false)
  const [orderError, setOrderError] = useState<string | null>(null)
  const { state: payState, pay, reset } = usePayOrder()

  useEffect(() => {
    let ignore = false
    listProducts().then(
      (items) => !ignore && setProducts({ status: 'ready', items }),
      (error: unknown) => !ignore && setProducts({ status: 'error', message: errorText(error) }),
    )
    return () => {
      ignore = true
    }
  }, [reload])

  const busy = placing || payState.status === 'pending'

  async function buy(product: Product) {
    setActiveProductId(product.id)
    setOrderError(null)
    reset()
    setPlacing(true)
    let orderId: string
    try {
      orderId = (await placeOrder(token, product.id)).id
    } catch (error) {
      setOrderError(errorText(error))
      return
    } finally {
      setPlacing(false)
    }
    await pay(orderId)
  }

  function close() {
    setActiveProductId(null)
    setOrderError(null)
    reset()
  }

  return (
    <section>
      <div className="page-head">
        <h1>Каталог</h1>
        <p className="muted">«Купить» создаёт заказ и сразу оплачивает его с баланса.</p>
      </div>

      {products.status === 'loading' && <p className="muted">Загружаем товары…</p>}
      {products.status === 'error' && (
        <div className="alert alert--error">
          {products.message}{' '}
          <button
            type="button"
            className="button button--link"
            onClick={() => {
              setProducts({ status: 'loading' })
              setReload((n) => n + 1)
            }}
          >
            Повторить
          </button>
        </div>
      )}
      {products.status === 'ready' && products.items.length === 0 && <p className="empty">Товаров пока нет.</p>}
      {products.status === 'ready' && products.items.length > 0 && (
        <ul className="grid">
          {products.items.map((product) => {
            const active = activeProductId === product.id
            const pending = active && busy
            return (
              <li key={product.id} className="card product">
                <div className="product__title">{product.title}</div>
                <div className="product__sku muted">{product.sku}</div>
                <div className="product__price">{formatMoney(product.price)}</div>
                <button
                  type="button"
                  className="button button--primary"
                  disabled={busy}
                  onClick={() => void buy(product)}
                >
                  {pending ? (placing ? 'Создаём заказ…' : 'Оплачиваем…') : 'Купить'}
                </button>
                {active && orderError && <p className="alert alert--error">{orderError}</p>}
                {active && payState.status === 'done' && (
                  <PayOutcome
                    result={payState.result}
                    onRetry={() => void pay(payState.orderId)}
                    onClose={close}
                  />
                )}
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
