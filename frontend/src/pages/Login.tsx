import { useEffect, useState } from 'react'
import { Navigate, useLocation } from 'react-router'

import { errorText } from '../api/errors'
import { demoLogin, listDemoCustomers, type Customer } from '../api/shop'
import { isExpired } from '../auth/session'
import { useSession } from '../auth/useSession'

const DEFAULT_PATH = '/catalog'

type Customers = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; items: Customer[] }

export function Login() {
  const { session, notice, login } = useSession()
  const location = useLocation()
  const from = (location.state as { from?: string } | null)?.from ?? DEFAULT_PATH

  const [customers, setCustomers] = useState<Customers>({ status: 'loading' })
  const [reload, setReload] = useState(0)
  const [pendingId, setPendingId] = useState<string | null>(null)
  const [loginError, setLoginError] = useState<string | null>(null)

  useEffect(() => {
    let ignore = false
    listDemoCustomers().then(
      (items) => !ignore && setCustomers({ status: 'ready', items }),
      (error: unknown) => !ignore && setCustomers({ status: 'error', message: errorText(error) }),
    )
    return () => {
      ignore = true
    }
  }, [reload])

  if (session !== null && !isExpired(session)) return <Navigate to={from} replace />

  async function signIn(customer: Customer) {
    setPendingId(customer.id)
    setLoginError(null)
    try {
      // The new session re-renders this page into <Navigate to={from}>.
      login(await demoLogin(customer.id))
    } catch (error) {
      setLoginError(errorText(error))
    } finally {
      setPendingId(null)
    }
  }

  return (
    <div className="login">
      <div className="card login__card">
        <h1 className="login__title">Вход в магазин</h1>
        <p className="muted">Демо-вход без пароля: выберите покупателя.</p>
        {notice && <p className="alert alert--warn">{notice}</p>}
        {loginError && <p className="alert alert--error">{loginError}</p>}

        {customers.status === 'loading' && <p className="muted">Загружаем покупателей…</p>}
        {customers.status === 'error' && (
          <div className="alert alert--error">
            {customers.message}{' '}
            <button
              type="button"
              className="button button--link"
              onClick={() => {
                setCustomers({ status: 'loading' })
                setReload((n) => n + 1)
              }}
            >
              Повторить
            </button>
          </div>
        )}
        {customers.status === 'ready' && customers.items.length === 0 && (
          <p className="empty">Покупателей нет: стенд без сида?</p>
        )}
        {customers.status === 'ready' && customers.items.length > 0 && (
          <ul className="customer-list">
            {customers.items.map((customer) => (
              <li key={customer.id}>
                <button
                  type="button"
                  className="customer"
                  disabled={pendingId !== null}
                  onClick={() => void signIn(customer)}
                >
                  <span className="customer__avatar" aria-hidden="true">
                    {customer.name.slice(0, 1).toUpperCase()}
                  </span>
                  <span className="customer__name">{customer.name}</span>
                  {pendingId === customer.id && <span className="muted">входим…</span>}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
