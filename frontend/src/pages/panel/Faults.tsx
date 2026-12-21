import { useCallback, useEffect, useState, type FormEvent } from 'react'

import { ApiError } from '../../api/client'
import { errorText } from '../../api/errors'
import {
  createFaultRule,
  deleteFaultRule,
  DeliveryFailure,
  DeliveryStatus,
  DeliveryTrigger,
  EventType,
  FaultMode,
  listDeliveries,
  listFaultRules,
  redeliver,
  type Delivery,
  type FaultRule,
  type FaultRuleInput,
} from '../../api/panel'
import { Pager } from '../../components/Pager'
import { usePage } from '../../components/usePage'

const PAGE_LIMIT = 20
// The delivery log is reread this often while a delivery on the page waits for its attempt.
const DELIVERY_POLL_MS = 3_000
const HTTP_NOT_FOUND = 404
// Bounds of paymock FaultRuleIn: the server checks them too, the form says it first.
const MAX_DELAY_S = 3600
const MAX_REMAINING = 1000
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const ANY_EVENT = ''

const timeFormat = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'medium' })
// The log is wide: its rows show the time, the full date is on hover.
const clockFormat = new Intl.DateTimeFormat('ru-RU', { timeStyle: 'medium' })

type FaultModeValue = (typeof FaultMode)[keyof typeof FaultMode]
type EventTypeValue = (typeof EventType)[keyof typeof EventType]

const MODE_TEXT: Record<FaultModeValue, string> = {
  [FaultMode.DELIVER]: 'deliver — как обычно',
  [FaultMode.DROP]: 'drop — потерять',
  [FaultMode.DELAY]: 'delay — задержать',
}

const EVENT_TYPES: readonly EventTypeValue[] = [
  EventType.PAYMENT_SUCCEEDED,
  EventType.PAYMENT_FAILED,
  EventType.PAYMENT_EXPIRED,
]

export function Faults() {
  return (
    <section>
      <div className="page-head">
        <h1>Сбои вебхуков</h1>
        <p className="muted">
          Правила оператора для вебхуков магазину: потерять, задержать или доставить как обычно. Правило действует на
          события после его создания; ручная повторная доставка идёт мимо правил.
        </p>
      </div>

      <Rules />
      <DeliveryLog />
    </section>
  )
}

type Fields = {
  mode: FaultModeValue
  delayS: string
  eventType: EventTypeValue | typeof ANY_EVENT
  paymentId: string
  remaining: string
}

const INITIAL_FIELDS: Fields = {
  mode: FaultMode.DROP,
  delayS: '30',
  eventType: EventType.PAYMENT_SUCCEEDED,
  paymentId: '',
  remaining: '1',
}

// The rule form and the list of live rules (spent ones stay with remaining 0).
function Rules() {
  const [fields, setFields] = useState<Fields>(INITIAL_FIELDS)
  const [formError, setFormError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [offset, setOffset] = useState(0)
  const loadRules = useCallback(() => listFaultRules({ limit: PAGE_LIMIT, offset }), [offset])
  const rules = usePage(loadRules)
  const [removing, setRemoving] = useState<string | null>(null)
  const [listError, setListError] = useState<string | null>(null)

  function set<K extends keyof Fields>(key: K, value: Fields[K]) {
    setFields((current) => ({ ...current, [key]: value }))
    setFormError(null)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const input = toRuleInput(fields)
    if (typeof input === 'string') {
      setFormError(input)
      return
    }
    setSaving(true)
    try {
      await createFaultRule(input)
      setFields((current) => ({ ...current, paymentId: '' }))
      setOffset(0)
      rules.refresh()
    } catch (error) {
      setFormError(errorText(error))
    } finally {
      setSaving(false)
    }
  }

  async function remove(rule: FaultRule) {
    setRemoving(rule.id)
    setListError(null)
    try {
      await deleteFaultRule(rule.id)
    } catch (error) {
      // Already removed elsewhere: the list just has to catch up.
      if (!(error instanceof ApiError && error.status === HTTP_NOT_FOUND)) setListError(errorText(error))
    } finally {
      setRemoving(null)
      rules.refresh()
    }
  }

  return (
    <>
      <div className="card">
        <h2 className="card__title">Новое правило</h2>
        <form className="rule-form" onSubmit={(event) => void submit(event)} noValidate>
          <label className="field">
            <span className="field__label">Режим</span>
            <select className="input" value={fields.mode} onChange={(e) => set('mode', e.target.value as FaultModeValue)}>
              {Object.values(FaultMode).map((mode) => (
                <option key={mode} value={mode}>
                  {MODE_TEXT[mode]}
                </option>
              ))}
            </select>
          </label>
          {fields.mode === FaultMode.DELAY && (
            <label className="field">
              <span className="field__label">Задержка, с (1–{MAX_DELAY_S})</span>
              <input
                className="input"
                inputMode="numeric"
                value={fields.delayS}
                onChange={(e) => set('delayS', e.target.value)}
              />
            </label>
          )}
          <label className="field">
            <span className="field__label">Событие</span>
            <select
              className="input"
              value={fields.eventType}
              onChange={(e) => set('eventType', e.target.value as Fields['eventType'])}
            >
              <option value={ANY_EVENT}>любое</option>
              {EVENT_TYPES.map((type) => (
                <option key={type} value={type}>
                  {type}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field__label">Сколько раз (пусто — бессрочно)</span>
            <input
              className="input"
              inputMode="numeric"
              value={fields.remaining}
              onChange={(e) => set('remaining', e.target.value)}
            />
          </label>
          <label className="field field--wide">
            <span className="field__label">Платёж (id со страницы пополнения; пусто — любой)</span>
            <input
              className="input input--mono"
              placeholder="0192f4a0-7c40-7b20-9c3e-6f7a8b9c0d1e"
              value={fields.paymentId}
              onChange={(e) => set('paymentId', e.target.value)}
            />
          </label>
          <div className="rule-form__submit">
            <button type="submit" className="button button--primary" disabled={saving}>
              {saving ? 'Создаём…' : 'Создать правило'}
            </button>
          </div>
        </form>
        {formError && <p className="alert alert--error">{formError}</p>}
      </div>

      <div className="panel-section">
        <div className="panel-head">
          <h2 className="ledger__title">Правила</h2>
          <button type="button" className="button button--ghost button--small" onClick={rules.refresh}>
            Обновить
          </button>
        </div>
        {listError && <p className="alert alert--error">{listError}</p>}
        {rules.state.status === 'loading' && <p className="muted">Загружаем правила…</p>}
        {rules.state.status === 'error' && (
          <div className="alert alert--error">
            {rules.state.message}{' '}
            <button type="button" className="button button--link" onClick={rules.reload}>
              Повторить
            </button>
          </div>
        )}
        {rules.state.status === 'ready' && (
          <>
            {rules.state.stale !== null && <p className="hint">Не удалось обновить: {rules.state.stale}</p>}
            {rules.state.page.items.length === 0 ? (
              <p className="empty">Правил нет: вебхуки доставляются как обычно.</p>
            ) : (
              <div className="card table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Создано</th>
                      <th>Режим</th>
                      <th>Событие</th>
                      <th>Платёж</th>
                      <th>Осталось</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {rules.state.page.items.map((rule) => (
                      <tr key={rule.id} className={rule.remaining === 0 ? 'table__row--spent' : undefined}>
                        <td>{timeFormat.format(new Date(rule.created_at))}</td>
                        <td>
                          <span className={`chip chip--fault-${rule.mode}`}>{rule.mode}</span>
                          {rule.delay_s !== null && <span className="muted"> {rule.delay_s} с</span>}
                        </td>
                        <td>{rule.event_type ?? <span className="muted">любое</span>}</td>
                        <td>{rule.payment_id === null ? <span className="muted">любой</span> : <ShortId id={rule.payment_id} />}</td>
                        <td>{remainingText(rule.remaining)}</td>
                        <td>
                          <button
                            type="button"
                            className="button button--link"
                            disabled={removing === rule.id}
                            onClick={() => void remove(rule)}
                          >
                            Снять
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <Pager limit={PAGE_LIMIT} offset={offset} total={rules.state.page.total} onChange={setOffset} />
          </>
        )}
      </div>
    </>
  )
}

function DeliveryLog() {
  const [offset, setOffset] = useState(0)
  const load = useCallback(() => listDeliveries({ limit: PAGE_LIMIT, offset }), [offset])
  const { state, refresh, reload } = usePage(load)
  const [redelivering, setRedelivering] = useState<string | null>(null)
  const [notice, setNotice] = useState<{ text: string; tone: 'ok' | 'error' } | null>(null)

  // The server pushes nothing: reread while a delivery on this page still waits for its attempt.
  // Every answer is a new state, so the timer re-arms until nothing is scheduled.
  const hasScheduled = state.status === 'ready' && state.page.items.some((d) => d.status === DeliveryStatus.SCHEDULED)
  useEffect(() => {
    if (!hasScheduled) return
    const timer = setTimeout(refresh, DELIVERY_POLL_MS)
    return () => clearTimeout(timer)
  }, [hasScheduled, state, refresh])

  async function sendAgain(delivery: Delivery) {
    setRedelivering(delivery.id)
    setNotice(null)
    try {
      await redeliver(delivery.event_id)
      setNotice({ text: `Событие ${delivery.event_type} поставлено в доставку заново, мимо правил.`, tone: 'ok' })
      setOffset(0)
      refresh()
    } catch (error) {
      setNotice({ text: errorText(error), tone: 'error' })
    } finally {
      setRedelivering(null)
    }
  }

  return (
    <div className="panel-section">
      <div className="panel-head">
        <h2 className="ledger__title">Журнал доставок</h2>
        <button type="button" className="button button--ghost button--small" onClick={refresh}>
          Обновить
        </button>
      </div>
      {notice && <p className={`alert ${notice.tone === 'ok' ? 'alert--ok' : 'alert--error'}`}>{notice.text}</p>}
      {state.status === 'loading' && <p className="muted">Загружаем журнал…</p>}
      {state.status === 'error' && (
        <div className="alert alert--error">
          {state.message}{' '}
          <button type="button" className="button button--link" onClick={reload}>
            Повторить
          </button>
        </div>
      )}
      {state.status === 'ready' && (
        <>
          {state.stale !== null && <p className="hint">Не удалось обновить: {state.stale}</p>}
          {state.page.items.length === 0 ? (
            <p className="empty">Доставок ещё нет: они появятся после первого платежа.</p>
          ) : (
            <div className="card table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Время</th>
                    <th>Событие</th>
                    <th>Платёж</th>
                    <th>Как</th>
                    <th>Статус</th>
                    <th className="table__num">Попытки</th>
                    <th>Ответ</th>
                    <th>Правило</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {state.page.items.map((delivery) => (
                    <tr key={delivery.id}>
                      <td title={timeFormat.format(new Date(delivery.created_at))}>
                        {clockFormat.format(new Date(delivery.created_at))}
                      </td>
                      <td>{delivery.event_type}</td>
                      <td>
                        <ShortId id={delivery.payment_id} />
                      </td>
                      <td>{delivery.trigger === DeliveryTrigger.MANUAL ? 'вручную' : 'авто'}</td>
                      <td>
                        <DeliveryState delivery={delivery} />
                      </td>
                      <td className="table__num">
                        {delivery.attempt}/{delivery.max_attempts}
                      </td>
                      <td>{answerText(delivery)}</td>
                      <td>
                        {delivery.fault === null ? (
                          <span className="muted">—</span>
                        ) : (
                          <span className={`chip chip--fault-${delivery.fault}`}>{delivery.fault}</span>
                        )}
                      </td>
                      <td>
                        {delivery.status !== DeliveryStatus.SCHEDULED && (
                          <button
                            type="button"
                            className="button button--link"
                            disabled={redelivering === delivery.id}
                            title="Доставить событие ещё раз, мимо правил сбоя"
                            onClick={() => void sendAgain(delivery)}
                          >
                            Повторить
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <Pager limit={PAGE_LIMIT} offset={offset} total={state.page.total} onChange={setOffset} />
        </>
      )}
    </div>
  )
}

function DeliveryState({ delivery }: { delivery: Delivery }) {
  switch (delivery.status) {
    case DeliveryStatus.SCHEDULED:
      return (
        <span className="tone tone--warn">
          ждёт попытки
          {delivery.next_attempt_at !== null && (
            <span className="muted"> ~{clockFormat.format(new Date(delivery.next_attempt_at))}</span>
          )}
        </span>
      )
    case DeliveryStatus.DELIVERED:
      return <span className="tone tone--ok">доставлено</span>
    case DeliveryStatus.FAILED:
      return <span className="tone tone--error">попытки кончились</span>
    case DeliveryStatus.DROPPED:
      return <span className="tone tone--error">потеряно правилом</span>
  }
}

// What the last attempt got: the shop's HTTP code, or why there was none.
function answerText(delivery: Delivery): string {
  switch (delivery.last_failure) {
    case DeliveryFailure.TIMEOUT:
      return 'таймаут'
    case DeliveryFailure.CONNECTION_ERROR:
      return 'нет соединения'
    case DeliveryFailure.HTTP_STATUS:
      return `HTTP ${delivery.response_code ?? '—'}`
    case null:
      return delivery.response_code === null ? '—' : `HTTP ${delivery.response_code}`
  }
}

function remainingText(remaining: number | null): string {
  if (remaining === null) return 'бессрочно'
  if (remaining === 0) return 'исчерпано'
  return String(remaining)
}

function ShortId({ id }: { id: string }) {
  return (
    <code className="short-id" title={id}>
      …{id.slice(-8)}
    </code>
  )
}

// The form's fields as FaultRuleIn, or the text of the first field the server would refuse.
function toRuleInput(fields: Fields): FaultRuleInput | string {
  let delayS: number | null = null
  if (fields.mode === FaultMode.DELAY) {
    delayS = parseBoundedInt(fields.delayS, MAX_DELAY_S)
    if (delayS === null) return `Задержка — целое число секунд от 1 до ${MAX_DELAY_S}`
  }
  let remaining: number | null = null
  if (fields.remaining.trim() !== '') {
    remaining = parseBoundedInt(fields.remaining, MAX_REMAINING)
    if (remaining === null) return `«Сколько раз» — целое от 1 до ${MAX_REMAINING} или пусто`
  }
  const paymentId = fields.paymentId.trim()
  if (paymentId !== '' && !UUID_PATTERN.test(paymentId)) return 'Платёж — id вида 0192f4a0-7c40-7b20-9c3e-6f7a8b9c0d1e'
  return {
    mode: fields.mode,
    delay_s: delayS,
    remaining,
    event_type: fields.eventType === ANY_EVENT ? null : fields.eventType,
    payment_id: paymentId === '' ? null : paymentId,
  }
}

function parseBoundedInt(raw: string, max: number): number | null {
  const value = Number(raw.trim())
  return Number.isInteger(value) && value >= 1 && value <= max ? value : null
}
