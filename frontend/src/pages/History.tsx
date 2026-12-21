import { useEffect, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'

import { errorText } from '../api/errors'
import { LedgerEntryKind, listLedger, type LedgerEntry, type LedgerEntryPage } from '../api/shop'
import { useRequiredSession, useSession } from '../auth/useSession'
import { Pager } from '../components/Pager'
import { formatMoney } from '../money'

const PAGE_LIMIT = 20

type Ledger = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; page: LedgerEntryPage }

const dateFormat = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' })

export function History() {
  const { token } = useRequiredSession()
  const { account, refreshAccount } = useSession()
  const [searchParams, setSearchParams] = useSearchParams()
  const offset = parseOffset(searchParams.get('offset'))

  const [ledger, setLedger] = useState<Ledger>({ status: 'loading' })
  const [reload, setReload] = useState(0)

  // The header balance may be stale (loaded at login): reread it so the balance and the ledger show one moment.
  useEffect(() => {
    void refreshAccount()
  }, [refreshAccount])

  useEffect(() => {
    let ignore = false
    listLedger(token, { limit: PAGE_LIMIT, offset }).then(
      (page) => !ignore && setLedger({ status: 'ready', page }),
      (error: unknown) => !ignore && setLedger({ status: 'error', message: errorText(error) }),
    )
    return () => {
      ignore = true
    }
  }, [token, offset, reload])

  function goTo(nextOffset: number) {
    setLedger({ status: 'loading' })
    setSearchParams(nextOffset === 0 ? {} : { offset: String(nextOffset) })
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

      <h2 className="ledger__title">Движения по счёту</h2>
      {ledger.status === 'loading' && <p className="muted">Загружаем историю…</p>}
      {ledger.status === 'error' && (
        <div className="alert alert--error">
          {ledger.message}{' '}
          <button
            type="button"
            className="button button--link"
            onClick={() => {
              setLedger({ status: 'loading' })
              setReload((n) => n + 1)
            }}
          >
            Повторить
          </button>
        </div>
      )}
      {ledger.status === 'ready' && ledger.page.items.length === 0 && (
        <p className="empty">
          {offset === 0
            ? 'Движений по счёту пока нет — они появятся после оплаты заказа или пополнения.'
            : 'На этой странице пусто.'}
        </p>
      )}
      {ledger.status === 'ready' && ledger.page.items.length > 0 && (
        <>
          <ul className="ledger">
            {ledger.page.items.map((entry) => {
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
          <Pager limit={PAGE_LIMIT} offset={offset} total={ledger.page.total} onChange={goTo} />
        </>
      )}
    </section>
  )
}

// What changed the balance, by the entry kind; the backend sets exactly one reference per kind.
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
      return 'Пополнение'
  }
}

function parseOffset(raw: string | null): number {
  const value = Number(raw)
  return Number.isInteger(value) && value > 0 ? value : 0
}
