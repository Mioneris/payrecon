import { NavLink, Outlet } from 'react-router'

import { useRequiredSession, useSession } from '../auth/useSession'
import { formatMoney } from '../money'

export function Layout() {
  const session = useRequiredSession()
  const { account, logout } = useSession()

  return (
    <div className="app">
      <header className="header">
        <div className="header__inner">
          <span className="brand">payrecon</span>
          <nav className="nav">
            <NavLink to="/catalog">Каталог</NavLink>
            <NavLink to="/orders">Заказы</NavLink>
            <NavLink to="/history">История</NavLink>
            <NavLink to="/top-up">Пополнение</NavLink>
            {/* A second tab: the customer's page keeps its state while the operator works the panels. */}
            <a href="/panel/reconciliation" target="_blank" rel="noopener">
              Панели ↗
            </a>
          </nav>
          <div className="who">
            <span className="who__name">{session.customer.name}</span>
            <span className="who__balance" title="Баланс счёта в магазине">
              {account ? formatMoney(account.balance, account.currency) : '—'}
            </span>
            <button type="button" className="button button--ghost" onClick={() => logout()}>
              Выход
            </button>
          </div>
        </div>
      </header>
      <main className="main">
        <Outlet />
      </main>
    </div>
  )
}
