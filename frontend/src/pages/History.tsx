import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'

import { errorText } from '../api/errors'
import {
  CreditedVia,
  LedgerEntryKind,
  listLedger,
  listTopUps,
  TopUpStatus,
  type LedgerEntry,
  type LedgerEntryPage,
  type TopUp,
  type TopUpPage,
} from '../api/shop'
import { useRequiredSession, useSession } from '../auth/useSession'
import { Pager } from '../components/Pager'
import { formatMoney } from '../money'

const PAGE_LIMIT = 20

// Two lists of one page, switched by ?view; each pages by its own offset, switching starts the other at 0.
const HistoryView = {
  LEDGER: 'ledger',
  TOP_UPS: 'top-ups',
} as const

type HistoryViewValue = (typeof HistoryView)[keyof typeof HistoryView]

type Loaded<T> = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; page: T }

const dateFormat = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' })

export function History() {
  const { account, refreshAccount } = useSession()
  const [searchParams, setSearchParams] = useSearchParams()
  const view = parseView(searchParams.get('view'))
  const offset = parseOffset(searchParams.get('offset'))

  // The header balance may be stale (loaded at login): reread it so the balance and the lists show one moment.
  useEffect(() => {
    void refreshAccount()
  }, [refreshAccount])

  function show(nextView: HistoryViewValue, nextOffset: number) {
    const params: Record<string, string> = {}
    if (nextView !== HistoryView.LEDGER) params.view = nextView
    if (nextOffset !== 0) params.offset = String(nextOffset)
    setSearchParams(params)
  }

  return (
    <section>
      <div className="page-head">
        <h1>История</h1>
        <Link to="/orders" className="muted">
          Статусы заказов →
        </Link>
      </div>

      <div className="card balance">
        <span className="muted">Доступно</span>
        <span className="balance__amount">{account ? formatMoney(account.balance, account.currency) : '—'}</span>
      </div>

      <nav className="tabs" aria-label="Вид истории">
        <button
          type="button"
          className={`tabs__tab ${view === HistoryView.LEDGER ? 'tabs__tab--active' : ''}`}
          onClick={() => show(HistoryView.LEDGER, 0)}
        >
          Движения по счёту
        </button>
        <button
          type="button"
          className={`tabs__tab ${view === HistoryView.TOP_UPS ? 'tabs__tab--active' : ''}`}
          onClick={() => show(HistoryView.TOP_UPS, 0)}
        >
          Пополнения
        </button>
      </nav>

      {/* key: a fresh list (and its "loading") on every view or page switch. */}
      {view === HistoryView.LEDGER ? (
        <LedgerList key={`ledger-${offset}`} offset={offset} onPage={(next) => show(HistoryView.LEDGER, next)} />
      ) : (
        <TopUpList key={`top-ups-${offset}`} offset={offset} onPage={(next) => show(HistoryView.TOP_UPS, next)} />
      )}
    </section>
  )
}

type ListProps = { offset: number; onPage: (offset: number) => void }

// Loads one page of a list; `load` comes from useCallback, so a new page or token reloads it. `retry` after an error.
function usePage<T>(load: () => Promise<T>): [Loaded<T>, () => void] {
  const [state, setState] = useState<Loaded<T>>({ status: 'loading' })
  const [reload, setReload] = useState(0)

  useEffect(() => {
    let ignore = false
    load().then(
      (page) => !ignore && setState({ status: 'ready', page }),
      (error: unknown) => !ignore && setState({ status: 'error', message: errorText(error) }),
    )
    return () => {
      ignore = true
    }
  }, [load, reload])

  function retry() {
    setState({ status: 'loading' })
    setReload((n) => n + 1)
  }

  return [state, retry]
}

function LedgerList({ offset, onPage }: ListProps) {
  const { token } = useRequiredSession()
  const { account } = useSession()
  const load = useCallback(() => listLedger(token, { limit: PAGE_LIMIT, offset }), [token, offset])
  const [ledger, retry] = usePage<LedgerEntryPage>(load)

  return (
    <ListFrame
      state={ledger}
      retry={retry}
      loadingText="Загружаем историю…"
      emptyText={
        offset === 0
          ? 'Движений по счёту пока нет — они появятся после оплаты заказа или пополнения.'
          : 'На этой странице пусто.'
      }
      offset={offset}
      onPage={onPage}
    >
      {(page) => (
        <ul className="ledger">
          {page.items.map((entry) => {
            const debit = entry.amount.startsWith('-')
            return (
              <li key={entry.id} className="card ledger__row">
                <div>
                  <div className="ledger__reason">
                    <Reason entry={entry} />
                  </div>
                  <div className="muted ledger__meta">{dateFormat.format(new Date(entry.created_at))}</div>
                </div>
                <div className={`ledger__amount ${debit ? 'ledger__amount--debit' : 'ledger__amount--credit'}`}>
                  {debit ? '' : '+'}
                  {formatMoney(entry.amount, account?.currency)}
                </div>
                <div className="ledger__after">
                  <span className="muted">остаток</span> {formatMoney(entry.balance_after, account?.currency)}
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </ListFrame>
  )
}

function TopUpList({ offset, onPage }: ListProps) {
  const { token } = useRequiredSession()
  const load = useCallback(() => listTopUps(token, { limit: PAGE_LIMIT, offset }), [token, offset])
  const [topUps, retry] = usePage<TopUpPage>(load)

  return (
    <ListFrame
      state={topUps}
      retry={retry}
      loadingText="Загружаем пополнения…"
      emptyText={offset === 0 ? 'Пополнений пока нет — пополните баланс на странице «Пополнение».' : 'На этой странице пусто.'}
      offset={offset}
      onPage={onPage}
    >
      {(page) => (
        <ul className="ledger">
          {page.items.map((topUp) => (
            <li key={topUp.id} className="card ledger__row">
              <div>
                <div className="ledger__reason">Пополнение</div>
                <div className="muted ledger__meta">{dateFormat.format(new Date(topUp.created_at))}</div>
              </div>
              <div className="ledger__amount">{formatMoney(topUp.amount, topUp.currency)}</div>
              <div className="ledger__after">
                <TopUpState topUp={topUp} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </ListFrame>
  )
}

type ListFrameProps<T extends { items: unknown[]; total: number }> = {
  state: Loaded<T>
  retry: () => void
  loadingText: string
  emptyText: string
  offset: number
  onPage: (offset: number) => void
  children: (page: T) => ReactNode
}

// Loading, error with retry, empty, then the rows and the pager: the same for both lists.
function ListFrame<T extends { items: unknown[]; total: number }>({
  state,
  retry,
  loadingText,
  emptyText,
  offset,
  onPage,
  children,
}: ListFrameProps<T>) {
  if (state.status === 'loading') return <p className="muted">{loadingText}</p>
  if (state.status === 'error') {
    return (
      <div className="alert alert--error">
        {state.message}{' '}
        <button type="button" className="button button--link" onClick={retry}>
          Повторить
        </button>
      </div>
    )
  }
  if (state.page.items.length === 0) return <p className="empty">{emptyText}</p>
  return (
    <>
      {children(state.page)}
      <Pager limit={PAGE_LIMIT} offset={offset} total={state.page.total} onChange={onPage} />
    </>
  )
}

// Status of a top-up in the shop; "restored by reconciliation" when the webhook never came (credited_via).
function TopUpState({ topUp }: { topUp: TopUp }): ReactNode {
  switch (topUp.status) {
    case TopUpStatus.CREATED:
      return <span className="muted">платёж не создан</span>
    case TopUpStatus.PENDING:
      return <span className="muted">ждёт оплаты</span>
    case TopUpStatus.SUCCEEDED:
      return (
        <>
          <span className="tone tone--ok">
            зачислено{topUp.credited_at === null ? '' : ` ${dateFormat.format(new Date(topUp.credited_at))}`}
          </span>
          {topUp.credited_via === CreditedVia.RECONCILIATION && (
            <div>
              <span className="mark mark--recovered">восстановлено сверкой</span>
            </div>
          )}
        </>
      )
    case TopUpStatus.FAILED:
      return <span className="tone tone--error">не прошло</span>
    case TopUpStatus.EXPIRED:
      return <span className="tone tone--warn">срок истёк</span>
  }
}

// What changed the balance, by the entry kind; the backend sets exactly one reference per kind.
// A top-up's credit channel is not on the ledger entry: the "Пополнения" view shows it (no request per row).
function Reason({ entry }: { entry: LedgerEntry }): ReactNode {
  switch (entry.kind) {
    case LedgerEntryKind.ORDER_DEBIT:
      return entry.order_id === null ? (
        'Оплата заказа'
      ) : (
        <>
          Оплата заказа <Link to="/orders">№{entry.order_id.slice(-8)}</Link>
        </>
      )
    case LedgerEntryKind.TOPUP_CREDIT:
      return <Link to={`/history?view=${HistoryView.TOP_UPS}`}>Пополнение</Link>
  }
}

function parseView(raw: string | null): HistoryViewValue {
  return raw === HistoryView.TOP_UPS ? HistoryView.TOP_UPS : HistoryView.LEDGER
}

function parseOffset(raw: string | null): number {
  const value = Number(raw)
  return Number.isInteger(value) && value > 0 ? value : 0
}
