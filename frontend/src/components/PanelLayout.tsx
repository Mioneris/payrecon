import { Link, NavLink, Outlet } from 'react-router'

// The operator's side: no customer session here, the proxy holds the panel keys (D-0040).
// The demo runs it in a second tab next to the customer's one.
export function PanelLayout() {
  return (
    <div className="app">
      <header className="header header--panel">
        <div className="header__inner">
          <span className="brand">payrecon · панель оператора</span>
          <nav className="nav">
            <NavLink to="/panel/reconciliation">Сверка</NavLink>
            <NavLink to="/panel/faults">Сбои вебхуков</NavLink>
          </nav>
          <div className="who">
            <Link to="/" className="button button--ghost">
              К магазину
            </Link>
          </div>
        </div>
      </header>
      <main className="main">
        <Outlet />
      </main>
    </div>
  )
}
