import { useCallback, useEffect, useState } from 'react'

import { ApiError } from '../../api/client'
import { ErrorCode, errorText } from '../../api/errors'
import {
  getRun,
  listRunItems,
  listRuns,
  ReconciliationAction,
  ReconciliationFailure,
  ReconciliationStatus,
  ReconciliationTrigger,
  startRun,
  type ReconciliationItem,
  type ReconciliationRun,
} from '../../api/panel'
import { Pager } from '../../components/Pager'
import { usePage } from '../../components/usePage'
import { formatMoney } from '../../money'

const PAGE_LIMIT = 20
// A run someone else started (409) is read again this often until it ends.
const RUN_POLL_MS = 2_000

const timeFormat = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'medium' })

// "Сверить сейчас": our synchronous POST, or waiting for a run that was already going.
type RunNow =
  | { status: 'idle' }
  | { status: 'running' }
  | { status: 'waiting'; runId: string }
  | { status: 'done'; run: ReconciliationRun }
  | { status: 'error'; text: string }

export function Reconciliation() {
  const [offset, setOffset] = useState(0)
  const loadRuns = useCallback(() => listRuns({ limit: PAGE_LIMIT, offset }), [offset])
  const runs = usePage(loadRuns)
  const refreshRuns = runs.refresh
  const [runNow, setRunNow] = useState<RunNow>({ status: 'idle' })
  const [selected, setSelected] = useState<ReconciliationRun | null>(null)

  // The run is over: its line in the list changed, and its operations are what the operator wants to see.
  const finish = useCallback(
    (run: ReconciliationRun) => {
      setRunNow({ status: 'done', run })
      setSelected(run)
      refreshRuns()
    },
    [refreshRuns],
  )

  async function reconcileNow() {
    setRunNow({ status: 'running' })
    try {
      finish(await startRun())
    } catch (error) {
      if (error instanceof ApiError && error.code === ErrorCode.RECONCILIATION_IN_PROGRESS) {
        const runId = error.extra.run_id
        if (typeof runId === 'string') {
          setRunNow({ status: 'waiting', runId })
          refreshRuns()
          return
        }
      }
      setRunNow({ status: 'error', text: runNowErrorText(error) })
    }
  }

  const waitingFor = runNow.status === 'waiting' ? runNow.runId : null
  useEffect(() => {
    if (waitingFor === null) return
    const runId = waitingFor
    let stopped = false
    let timer: ReturnType<typeof setTimeout> | undefined

    async function tick() {
      try {
        const run = await getRun(runId)
        if (stopped) return
        if (run.status !== ReconciliationStatus.RUNNING) {
          finish(run)
          return
        }
      } catch (error) {
        if (stopped) return
        setRunNow({ status: 'error', text: errorText(error) })
        return
      }
      timer = setTimeout(() => void tick(), RUN_POLL_MS)
    }

    timer = setTimeout(() => void tick(), RUN_POLL_MS)
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [waitingFor, finish])

  const busy = runNow.status === 'running' || runNow.status === 'waiting'
  const shownRun =
    selected === null
      ? null
      : ((runs.state.status === 'ready' ? runs.state.page.items.find((run) => run.id === selected.id) : undefined) ??
        selected)

  return (
    <section>
      <div className="page-head">
        <h1>Сверка с оператором</h1>
        <p className="muted">
          Магазин читает ленту событий оператора и зачисляет пополнения, чей вебхук не дошёл. По расписанию — раз в
          минуту (события старше 10 с), вручную — всю ленту сразу.
        </p>
      </div>

      <div className="card panel-action">
        <button type="button" className="button button--primary" onClick={() => void reconcileNow()} disabled={busy}>
          {runNow.status === 'running' ? 'Сверяем…' : 'Сверить сейчас'}
        </button>
        <RunNowView runNow={runNow} />
      </div>

      <div className="panel-head">
        <h2 className="ledger__title">Запуски</h2>
        <button type="button" className="button button--ghost button--small" onClick={refreshRuns}>
          Обновить
        </button>
      </div>
      {runs.state.status === 'loading' && <p className="muted">Загружаем запуски…</p>}
      {runs.state.status === 'error' && (
        <div className="alert alert--error">
          {runs.state.message}{' '}
          <button type="button" className="button button--link" onClick={runs.reload}>
            Повторить
          </button>
        </div>
      )}
      {runs.state.status === 'ready' && (
        <>
          {runs.state.stale !== null && <p className="hint">Не удалось обновить: {runs.state.stale}</p>}
          {runs.state.page.items.length === 0 ? (
            <p className="empty">Запусков ещё не было: расписание сделает первый в течение минуты.</p>
          ) : (
            <div className="card table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Начат</th>
                    <th>Кто</th>
                    <th>Статус</th>
                    <th className="table__num">Прочитано</th>
                    <th className="table__num">Восстановлено</th>
                    <th>Позиция в ленте</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {runs.state.page.items.map((run) => (
                    <tr key={run.id} className={run.id === shownRun?.id ? 'table__row--selected' : undefined}>
                      <td>{timeFormat.format(new Date(run.started_at))}</td>
                      <td>{triggerText(run.trigger)}</td>
                      <td>
                        <RunStatus run={run} />
                      </td>
                      <td className="table__num">{run.fetched}</td>
                      <td className="table__num">
                        {run.recovered > 0 ? <span className="mark mark--recovered">{run.recovered}</span> : 0}
                      </td>
                      <td className="muted">
                        {run.cursor_from} → {run.cursor_to ?? '—'}
                      </td>
                      <td>
                        <button type="button" className="button button--link" onClick={() => setSelected(run)}>
                          Операции
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <Pager limit={PAGE_LIMIT} offset={offset} total={runs.state.page.total} onChange={setOffset} />
        </>
      )}

      {/* key: another run starts its operations from the first page. */}
      {shownRun !== null && <RunItems key={shownRun.id} run={shownRun} />}
    </section>
  )
}

function RunNowView({ runNow }: { runNow: RunNow }) {
  switch (runNow.status) {
    case 'idle':
      return <span className="muted">Запрос синхронный: ответ — итог запуска, может идти десятки секунд.</span>
    case 'running':
      return <span className="muted">Читаем ленту оператора…</span>
    case 'waiting':
      return <span className="tone tone--warn">Сверка уже идёт — ждём её итог…</span>
    case 'error':
      return <span className="tone tone--error">{runNow.text}</span>
    case 'done':
      return <RunOutcome run={runNow.run} />
  }
}

function RunOutcome({ run }: { run: ReconciliationRun }) {
  switch (run.status) {
    case ReconciliationStatus.SUCCEEDED:
      return (
        <span className={`tone ${run.recovered > 0 ? 'tone--ok' : ''}`}>
          Сверка прошла: прочитано событий — {run.fetched}, восстановлено пополнений — {run.recovered}.
        </span>
      )
    case ReconciliationStatus.FAILED:
      return (
        <span className="tone tone--error">
          Сверка сорвалась: {failureText(run.failure)}. Позиция не сдвинулась, повтор безопасен.
        </span>
      )
    case ReconciliationStatus.ABANDONED:
      return <span className="tone tone--warn">Запуск брошен: не завершился за время аренды.</span>
    case ReconciliationStatus.RUNNING:
      return <span className="muted">Идёт…</span>
  }
}

function RunStatus({ run }: { run: ReconciliationRun }) {
  switch (run.status) {
    case ReconciliationStatus.RUNNING:
      return <span className="tone tone--warn">идёт</span>
    case ReconciliationStatus.SUCCEEDED:
      return <span className="tone tone--ok">успешно</span>
    case ReconciliationStatus.FAILED:
      return <span className="tone tone--error">сорвался: {failureText(run.failure)}</span>
    case ReconciliationStatus.ABANDONED:
      return <span className="tone tone--warn">брошен</span>
  }
}

function RunItems({ run }: { run: ReconciliationRun }) {
  const [offset, setOffset] = useState(0)
  const load = useCallback(() => listRunItems(run.id, { limit: PAGE_LIMIT, offset }), [run.id, offset])
  const items = usePage(load)

  return (
    <div className="panel-section">
      <div className="panel-head">
        <h2 className="ledger__title">
          Операции запуска {timeFormat.format(new Date(run.started_at))}
          {run.recovered > 0 && (
            <>
              {' '}
              · <span className="mark mark--recovered">восстановлено: {run.recovered}</span>
            </>
          )}
        </h2>
        <button type="button" className="button button--ghost button--small" onClick={items.refresh}>
          Обновить
        </button>
      </div>
      {items.state.status === 'loading' && <p className="muted">Загружаем операции…</p>}
      {items.state.status === 'error' && (
        <div className="alert alert--error">
          {items.state.message}{' '}
          <button type="button" className="button button--link" onClick={items.reload}>
            Повторить
          </button>
        </div>
      )}
      {items.state.status === 'ready' &&
        (items.state.page.items.length === 0 ? (
          <p className="empty">
            Операций нет: запуск ничего не изменил (события, уже применённые вебхуком, при перекрытии не пишутся).
          </p>
        ) : (
          <>
            <div className="card table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Время</th>
                    <th>Событие</th>
                    <th>Платёж</th>
                    <th>Пополнение</th>
                    <th className="table__num">Сумма</th>
                    <th>Что сделано</th>
                  </tr>
                </thead>
                <tbody>
                  {items.state.page.items.map((item) => (
                    <tr
                      key={item.id}
                      className={item.action === ReconciliationAction.RECOVERED ? 'table__row--recovered' : undefined}
                    >
                      <td>{timeFormat.format(new Date(item.created_at))}</td>
                      <td>{item.event_type}</td>
                      <td>
                        <ShortId id={item.operator_payment_id} />
                      </td>
                      <td>{item.top_up_id === null ? '—' : <ShortId id={item.top_up_id} />}</td>
                      <td className="table__num">{formatMoney(item.amount)}</td>
                      <td>
                        <ActionText item={item} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager limit={PAGE_LIMIT} offset={offset} total={items.state.page.total} onChange={setOffset} />
          </>
        ))}
    </div>
  )
}

function ActionText({ item }: { item: ReconciliationItem }) {
  switch (item.action) {
    case ReconciliationAction.RECOVERED:
      return <span className="mark mark--recovered">восстановлено: зачислено на баланс</span>
    case ReconciliationAction.MARKED_FAILED:
      return <span className="tone tone--error">пополнение — отказ</span>
    case ReconciliationAction.MARKED_EXPIRED:
      return <span className="tone tone--warn">пополнение — срок истёк</span>
    case ReconciliationAction.ALREADY_APPLIED:
      return <span className="muted">уже применено вебхуком</span>
    case ReconciliationAction.UNKNOWN_PAYMENT:
      return <span className="muted">не пополнение магазина</span>
  }
}

// Last 8 characters, the whole id on hover: enough to match a payment with the fault panel and the top-up page.
function ShortId({ id }: { id: string }) {
  return (
    <code className="short-id" title={id}>
      …{id.slice(-8)}
    </code>
  )
}

function triggerText(trigger: ReconciliationRun['trigger']): string {
  return trigger === ReconciliationTrigger.MANUAL ? 'вручную' : 'по расписанию'
}

function failureText(failure: ReconciliationRun['failure']): string {
  switch (failure) {
    case ReconciliationFailure.OPERATOR_UNAVAILABLE:
      return 'оператор не ответил'
    case ReconciliationFailure.OPERATOR_REJECTED:
      return 'оператор отказал'
    case ReconciliationFailure.FEED_BEHIND_CURSOR:
      return 'лента оператора короче сохранённой позиции'
    case ReconciliationFailure.EVENT_FAILED:
      return 'событие не рассчиталось (например, счёт занят)'
    case null:
      return 'причина не указана'
  }
}

function runNowErrorText(error: unknown): string {
  if (error instanceof ApiError && error.code === ErrorCode.BUSY) {
    const later = error.retryAfter === null ? '' : ` через ${error.retryAfter} с`
    return `Хранилище занято, запуск не начат — повторите${later}`
  }
  return errorText(error)
}
