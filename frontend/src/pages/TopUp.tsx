import { useEffect, useState, type FormEvent } from 'react'

import { ApiError, TransportErrorCode } from '../api/client'
import { ErrorCode, errorText, failureCodeText } from '../api/errors'
import { confirmPayment, PaymentStatus, type Card, type PublicPayment } from '../api/paymock'
import { createTopUp, CreditedVia, TopUpStatus, type TopUp as TopUpModel, type TopUpCreated } from '../api/shop'
import { useRequiredSession, useSession } from '../auth/useSession'
import { CardForm } from '../components/CardForm'
import { useTopUpStatus } from '../components/useTopUpStatus'
import { formatMoney } from '../money'

// shop TopUpIn.amount pattern; the 1.00–10000.00 range is the server's, its text comes from extra.min/max.
const AMOUNT_PATTERN = /^(0|[1-9][0-9]*)(\.[0-9]{1,2})?$/
// How long "paid at the operator, no webhook yet" is normal before the page says the webhook is late.
const WEBHOOK_LATE_MS = 10_000
const PANEL_RECONCILIATION_PATH = '/panel/reconciliation'

// What the operator answered to the last confirmation: the first of the two status levels (D-0010).
type OperatorAnswer =
  | { kind: 'payment'; payment: PublicPayment }
  | { kind: 'error'; text: string; tone: Tone; final: boolean }

type Tone = 'ok' | 'warn' | 'error'

// Why creating the top-up did not give a payment to confirm; `retry` repeats it with the same key and amount.
type CreateFailure = { text: string; retry: boolean }

const timeFormat = new Intl.DateTimeFormat('ru-RU', { timeStyle: 'medium' })

function newAttemptKey(): string {
  return crypto.randomUUID()
}

export function TopUp() {
  const { token } = useRequiredSession()
  const { refreshAccount } = useSession()

  const [amount, setAmount] = useState('')
  const [amountError, setAmountError] = useState<string | null>(null)
  // Idempotency-Key of the current attempt: kept for a retry after a lost answer or 503, renewed for a new attempt.
  const [attemptKey, setAttemptKey] = useState(newAttemptKey)
  const [creating, setCreating] = useState(false)
  const [createFailure, setCreateFailure] = useState<CreateFailure | null>(null)
  const [created, setCreated] = useState<TopUpCreated | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [answer, setAnswer] = useState<OperatorAnswer | null>(null)
  // After a final answer the form folds away; reopening it shows that the operator refuses a second confirmation.
  const [formOpen, setFormOpen] = useState(true)
  const [webhookLate, setWebhookLate] = useState(false)

  const operatorFinal = answer !== null && isFinalAnswer(answer)
  const operatorPaid = answer?.kind === 'payment' && answer.payment.status === PaymentStatus.SUCCEEDED
  const balance = useTopUpStatus(token, created, operatorFinal)
  const balanceStatus = balance.topUp?.status ?? null
  const awaitingWebhook = operatorPaid && balanceStatus === TopUpStatus.PENDING

  useEffect(() => {
    if (balanceStatus === TopUpStatus.SUCCEEDED) void refreshAccount()
  }, [balanceStatus, refreshAccount])

  useEffect(() => {
    if (!awaitingWebhook) return
    const timer = setTimeout(() => setWebhookLate(true), WEBHOOK_LATE_MS)
    return () => clearTimeout(timer)
  }, [awaitingWebhook])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const value = amount.trim()
    if (!AMOUNT_PATTERN.test(value)) {
      setAmountError('Сумма в долларах, не больше двух знаков после точки, например 25.50')
      return
    }
    setCreating(true)
    setAmountError(null)
    setCreateFailure(null)
    try {
      const next = await createTopUp(token, value, attemptKey)
      if (next.payment_id === null || next.status === TopUpStatus.FAILED) {
        // The operator refused the payment: this key will always answer the same, the next attempt needs a new one.
        setAttemptKey(newAttemptKey())
        setCreateFailure({ text: 'Оператор отказал в платеже, деньги не списаны. Попробуйте ещё раз.', retry: false })
        return
      }
      setCreated(next)
      setAnswer(null)
      setFormOpen(true)
    } catch (error) {
      const failure = toCreateFailure(error)
      if (failure.field) setAmountError(failure.text)
      else setCreateFailure(failure)
      if (failure.renewKey) setAttemptKey(newAttemptKey())
    } finally {
      setCreating(false)
    }
  }

  async function confirm(card: Card) {
    if (created?.payment_id == null || created.client_secret === null) return
    setConfirming(true)
    try {
      const answered = await confirmPayment(created.payment_id, created.client_secret, card)
      setAnswer({ kind: 'payment', payment: answered })
      setFormOpen(answered.status === PaymentStatus.REQUIRES_PAYMENT)
    } catch (error) {
      const next = toErrorAnswer(error)
      setAnswer(next)
      setFormOpen(!next.final)
    } finally {
      setConfirming(false)
    }
  }

  function startOver() {
    setCreated(null)
    setAnswer(null)
    setAmount('')
    setAmountError(null)
    setCreateFailure(null)
    setAttemptKey(newAttemptKey())
    setFormOpen(true)
    setWebhookLate(false)
  }

  const payable = created !== null && created.payment_id !== null && created.client_secret !== null

  return (
    <section>
      <div className="page-head">
        <h1>Пополнение баланса</h1>
        <p className="muted">Сумма → платёж у оператора → тестовая карта → статус у оператора и на балансе.</p>
      </div>

      <div className="topup">
        <div className="card">
          <h2 className="card__title">1. Сумма</h2>
          <form className="amount-form" onSubmit={(event) => void submit(event)} noValidate>
            <label className="field">
              <span className="field__label">Сумма, USD</span>
              <input
                className="input"
                inputMode="decimal"
                placeholder="25.00"
                value={amount}
                disabled={creating || created !== null}
                onChange={(e) => {
                  setAmount(e.target.value)
                  setAmountError(null)
                  setCreateFailure(null)
                  // Another amount is another attempt: the old key would answer 409 idempotency_key_reused.
                  setAttemptKey(newAttemptKey())
                }}
                aria-invalid={amountError !== null}
              />
            </label>
            {created === null ? (
              <button type="submit" className="button button--primary" disabled={creating}>
                {creating ? 'Создаём платёж…' : createFailure?.retry ? 'Повторить' : 'Пополнить'}
              </button>
            ) : (
              <button type="button" className="button button--ghost" onClick={startOver} disabled={confirming}>
                Новое пополнение
              </button>
            )}
          </form>
          {amountError && <p className="alert alert--error">{amountError}</p>}
          {createFailure && <p className="alert alert--warn">{createFailure.text}</p>}
          {created === null && <p className="hint">От 1.00 до 10 000.00 USD. Платёж у оператора создаёт магазин.</p>}
        </div>

        {created !== null && (
          <div className="card">
            <h2 className="card__title">2. Карта</h2>
            <p className="muted">
              Платёж на {formatMoney(created.amount, created.currency)}
              {created.payment_id !== null && (
                <>
                  {' '}
                  · <PaymentId id={created.payment_id} />
                </>
              )}
            </p>
            {!payable ? (
              <p className="muted">Подтверждать нечего: пополнение уже завершено.</p>
            ) : formOpen ? (
              <CardForm
                disabled={confirming}
                submitLabel={confirming ? 'Подтверждаем…' : `Оплатить ${formatMoney(created.amount, created.currency)}`}
                onSubmit={confirm}
              />
            ) : (
              <button type="button" className="button button--ghost" onClick={() => setFormOpen(true)}>
                Отправить подтверждение ещё раз
              </button>
            )}
          </div>
        )}

        {created !== null && (
          <div className="card">
            <h2 className="card__title">3. Статус</h2>
            <dl className="status-list">
              <dt>У оператора</dt>
              <dd>{answer === null ? <span className="muted">ждёт оплаты картой</span> : <AnswerView answer={answer} />}</dd>
              <dt>На балансе</dt>
              <dd>
                {balance.topUp !== null && <BalanceView topUp={balance.topUp} operatorFinal={operatorFinal} />}
                {balance.error !== null && <div className="hint">Не удалось обновить: {balance.error}</div>}
              </dd>
            </dl>
            {awaitingWebhook && webhookLate && (
              <p className="alert alert--warn">
                Уведомление оператора задерживается. Деньги не потеряны: сверка с лентой оператора восстановит
                пополнение — по расписанию раз в минуту или вручную в{' '}
                <a href={PANEL_RECONCILIATION_PATH} target="_blank" rel="noopener">
                  панели сверки ↗
                </a>
                .
              </p>
            )}
          </div>
        )}
      </div>
    </section>
  )
}

// The payment id is what a fault rule for one payment needs (fault panel): show it with a copy button.
function PaymentId({ id }: { id: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <span className="payment-id">
      платёж <code>{id}</code>{' '}
      <button
        type="button"
        className="button button--link"
        onClick={() =>
          void navigator.clipboard.writeText(id).then(
            () => setCopied(true),
            () => setCopied(false),
          )
        }
      >
        {copied ? 'скопировано' : 'копировать'}
      </button>
    </span>
  )
}

// The second level (D-0010): what the shop has credited, from the top-up's own status.
function BalanceView({ topUp, operatorFinal }: { topUp: TopUpModel; operatorFinal: boolean }) {
  switch (topUp.status) {
    case TopUpStatus.CREATED:
      return <span className="muted">платёж у оператора не создан</span>
    case TopUpStatus.PENDING:
      return <span className="muted">{operatorFinal ? 'ждём уведомление оператора…' : 'ждём оплату'}</span>
    case TopUpStatus.SUCCEEDED: {
      const at = topUp.credited_at === null ? '' : ` ${timeFormat.format(new Date(topUp.credited_at))}`
      return topUp.credited_via === CreditedVia.RECONCILIATION ? (
        <span className="tone tone--ok">
          Зачислено{at} · <span className="mark mark--recovered">восстановлено сверкой</span>
        </span>
      ) : (
        <span className="tone tone--ok">Зачислено{at}</span>
      )
    }
    case TopUpStatus.FAILED:
      return <span className="tone tone--error">Не прошло, деньги не зачислены</span>
    case TopUpStatus.EXPIRED:
      return <span className="tone tone--warn">Срок оплаты истёк, не зачислено</span>
  }
}

function AnswerView({ answer }: { answer: OperatorAnswer }) {
  if (answer.kind === 'error') return <span className={`tone tone--${answer.tone}`}>{answer.text}</span>
  const { payment } = answer
  const card = payment.card_last4 ? `, карта •••• ${payment.card_last4}` : ''
  switch (payment.status) {
    case PaymentStatus.SUCCEEDED:
      return <span className="tone tone--ok">Оплачено{card}</span>
    case PaymentStatus.FAILED:
      return (
        <span className="tone tone--error">
          Отказ: {failureCodeText(payment.failure_code)}
          {card}
        </span>
      )
    case PaymentStatus.EXPIRED:
      return <span className="tone tone--warn">Срок оплаты истёк</span>
    case PaymentStatus.REQUIRES_PAYMENT:
      return <span className="muted">ждёт оплаты картой</span>
  }
}

// The operator has settled the payment: the webhook is on its way, the balance level polls fast.
function isFinalAnswer(answer: OperatorAnswer): boolean {
  if (answer.kind === 'error') return answer.final
  return answer.payment.status !== PaymentStatus.REQUIRES_PAYMENT
}

type CreateFailureView = CreateFailure & { field: boolean; renewKey: boolean }

function toCreateFailure(error: unknown): CreateFailureView {
  const code = error instanceof ApiError ? error.code : ''
  const extra = error instanceof ApiError ? error.extra : {}
  const retryAfter = error instanceof ApiError ? error.retryAfter : null
  const later = retryAfter === null ? '' : ` через ${retryAfter} с`
  switch (code) {
    case ErrorCode.TOP_UP_AMOUNT_OUT_OF_RANGE:
      return {
        text: `Сумма от ${String(extra.min ?? '1.00')} до ${String(extra.max ?? '10000.00')} USD`,
        retry: false,
        field: true,
        renewKey: false,
      }
    case ErrorCode.VALIDATION_FAILED:
      return { text: errorText(error), retry: false, field: true, renewKey: false }
    // Nothing is lost: the top-up stays `created`, the same key and amount make its payment.
    case ErrorCode.OPERATOR_UNAVAILABLE:
      return {
        text: `Оператор недоступен: платёж не создан, ничего не потеряно. Повторите${later}.`,
        retry: true,
        field: false,
        renewKey: false,
      }
    case ErrorCode.BUSY:
    case ErrorCode.OVERLOADED:
      return { text: `${errorText(error)}${later}`, retry: true, field: false, renewKey: false }
    // The answer was lost: the top-up may exist, the same key finds it instead of making a second one.
    case TransportErrorCode.NETWORK_ERROR:
    case TransportErrorCode.UNEXPECTED_RESPONSE:
      return { text: `${errorText(error)}. Повтор безопасен.`, retry: true, field: false, renewKey: false }
    case ErrorCode.IDEMPOTENCY_KEY_REUSED:
      return { text: 'Попытка с другой суммой: нажмите «Пополнить» ещё раз.', retry: false, field: false, renewKey: true }
    default:
      return { text: errorText(error), retry: false, field: false, renewKey: false }
  }
}

function toErrorAnswer(error: unknown): Extract<OperatorAnswer, { kind: 'error' }> {
  const code = error instanceof ApiError ? error.code : ''
  const extra = error instanceof ApiError ? error.extra : {}
  switch (code) {
    case ErrorCode.PAYMENT_EXPIRED:
      return { kind: 'error', text: 'Срок оплаты истёк', tone: 'warn', final: true }
    case ErrorCode.PAYMENT_STATUS_CONFLICT:
      // The timer may have expired the payment before the confirmation: say so instead of "already settled".
      return extra.status === PaymentStatus.EXPIRED
        ? { kind: 'error', text: 'Срок оплаты истёк', tone: 'warn', final: true }
        : { kind: 'error', text: 'Платёж уже завершён: повторное подтверждение отклонено', tone: 'warn', final: true }
    case ErrorCode.CARD_NOT_SUPPORTED:
      return {
        kind: 'error',
        text: `Не тестовая карта${typeof extra.last4 === 'string' ? ` •••• ${extra.last4}` : ''}: возьмите номер из подсказки`,
        tone: 'error',
        final: false,
      }
    default:
      return { kind: 'error', text: errorText(error), tone: 'error', final: false }
  }
}
