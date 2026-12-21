import { useState, type FormEvent } from 'react'

import { ApiError } from '../api/client'
import { ErrorCode, errorText, failureCodeText } from '../api/errors'
import { confirmPayment, devCreatePayment, PaymentStatus, type Card, type Payment, type PublicPayment } from '../api/paymock'
import { CardForm } from '../components/CardForm'
import { formatMoney } from '../money'

// paymock CreatePaymentIn.amount pattern; "> 0" is checked separately without turning the string into a float.
const AMOUNT_PATTERN = /^(0|[1-9][0-9]{0,15})(\.[0-9]{1,2})?$/
const NON_ZERO_DIGIT = /[1-9]/

// What the operator answered to the last confirmation: the first of the two status levels (D-0010).
type OperatorAnswer =
  | { kind: 'payment'; payment: PublicPayment }
  | { kind: 'error'; text: string; tone: Tone; final: boolean }

type Tone = 'ok' | 'warn' | 'error'

const timeFormat = new Intl.DateTimeFormat('ru-RU', { timeStyle: 'short' })

export function TopUp() {
  const [amount, setAmount] = useState('')
  const [amountError, setAmountError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [payment, setPayment] = useState<Payment | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [answer, setAnswer] = useState<OperatorAnswer | null>(null)
  // After a final answer the form folds away; reopening it shows that the operator refuses a second confirmation.
  const [formOpen, setFormOpen] = useState(true)

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const value = amount.trim()
    if (!AMOUNT_PATTERN.test(value) || !NON_ZERO_DIGIT.test(value)) {
      setAmountError('Сумма больше нуля, не больше двух знаков после точки, например 25.50')
      return
    }
    if (!import.meta.env.DEV) return
    setCreating(true)
    setAmountError(null)
    try {
      setPayment(await devCreatePayment(value))
      setAnswer(null)
      setFormOpen(true)
    } catch (error) {
      setAmountError(errorText(error))
    } finally {
      setCreating(false)
    }
  }

  async function confirm(card: Card) {
    if (payment === null) return
    setConfirming(true)
    try {
      const answered = await confirmPayment(payment.id, payment.client_secret, card)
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
    setPayment(null)
    setAnswer(null)
    setAmount('')
    setFormOpen(true)
  }

  return (
    <section>
      <div className="page-head">
        <h1>Пополнение баланса</h1>
        <p className="muted">Сумма → платёж у оператора → тестовая карта → статус.</p>
      </div>

      <div className="topup">
        <div className="card">
          <h2 className="card__title">1. Сумма</h2>
          <form className="amount-form" onSubmit={(event) => void create(event)} noValidate>
            <label className="field">
              <span className="field__label">Сумма, USD</span>
              <input
                className="input"
                inputMode="decimal"
                placeholder="25.00"
                value={amount}
                disabled={creating || payment !== null}
                onChange={(e) => {
                  setAmount(e.target.value)
                  setAmountError(null)
                }}
                aria-invalid={amountError !== null}
              />
            </label>
            {payment === null &&
              (import.meta.env.DEV ? (
                <button type="submit" className="button button--primary" disabled={creating}>
                  {creating ? 'Создаём платёж…' : 'Создать платёж'}
                </button>
              ) : (
                <button type="button" className="button" disabled title="Пополнение через магазин — подфаза 5.3">
                  Создать платёж — подключается в 5.3
                </button>
              ))}
            {payment !== null && (
              <button type="button" className="button button--ghost" onClick={startOver} disabled={confirming}>
                Новое пополнение
              </button>
            )}
          </form>
          {amountError && <p className="alert alert--error">{amountError}</p>}
          {import.meta.env.DEV && payment === null && (
            <p className="hint">
              Dev-режим: платёж создаёт прокси Vite с ключом мерчанта. В 5.3 его создаёт магазин.
            </p>
          )}
        </div>

        {payment !== null && (
          <div className="card">
            <h2 className="card__title">2. Карта</h2>
            <p className="muted">
              Платёж на {formatMoney(payment.amount, payment.currency)}, оплатить до{' '}
              {timeFormat.format(new Date(payment.expires_at))}.
            </p>
            {formOpen ? (
              <CardForm
                disabled={confirming}
                submitLabel={confirming ? 'Подтверждаем…' : `Оплатить ${formatMoney(payment.amount, payment.currency)}`}
                onSubmit={confirm}
              />
            ) : (
              <button type="button" className="button button--ghost" onClick={() => setFormOpen(true)}>
                Отправить подтверждение ещё раз
              </button>
            )}
          </div>
        )}

        {payment !== null && (
          <div className="card">
            <h2 className="card__title">3. Статус</h2>
            <dl className="status-list">
              <dt>У оператора</dt>
              <dd>{answer === null ? <span className="muted">ждёт оплаты картой</span> : <AnswerView answer={answer} />}</dd>
              <dt>На балансе</dt>
              <dd className="muted">подключается в 5.3: зачисление по уведомлению оператора</dd>
            </dl>
          </div>
        )}
      </div>
    </section>
  )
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
