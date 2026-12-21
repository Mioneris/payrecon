import { useState, type FormEvent } from 'react'

import type { Card } from '../api/paymock'

// Test numbers of paymock (services/paymock/src/paymock/domain/card.py); anything else is refused with 422.
const TEST_CARDS = [
  { number: '4242424242424242', outcome: 'оплачено' },
  { number: '4000000000000002', outcome: 'отказ: карта отклонена' },
  { number: '4000000000009995', outcome: 'отказ: недостаточно средств' },
] as const

// Same bounds as paymock CardIn: the server would answer validation_failed anyway, the form says it first.
const NUMBER_PATTERN = /^[0-9]{12,19}$/
const CVC_PATTERN = /^[0-9]{3,4}$/
const MIN_YEAR = 2000
const MAX_YEAR = 2100

type Fields = { number: string; month: string; year: string; cvc: string }
type FieldErrors = Partial<Record<keyof Fields, string>>

type Props = {
  disabled: boolean
  submitLabel: string
  // Resolves when the operator answered; the form then wipes the number and the CVC.
  onSubmit: (card: Card) => Promise<void>
}

// The card lives only in this component's state: never logged, never stored, wiped after every answer.
// In production the card field is the operator's iframe (D-0010); here the mock accepts test numbers only.
export function CardForm({ disabled, submitLabel, onSubmit }: Props) {
  const [fields, setFields] = useState<Fields>({ number: '', month: '', year: '', cvc: '' })
  const [errors, setErrors] = useState<FieldErrors>({})

  function set<K extends keyof Fields>(key: K, value: string) {
    setFields((current) => ({ ...current, [key]: value }))
    setErrors((current) => ({ ...current, [key]: undefined }))
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const number = fields.number.replace(/\s+/g, '')
    const month = Number(fields.month)
    const year = Number(fields.year)
    const found: FieldErrors = {}
    if (!NUMBER_PATTERN.test(number)) found.number = 'От 12 до 19 цифр'
    if (!Number.isInteger(month) || month < 1 || month > 12) found.month = 'Месяц 1–12'
    if (!Number.isInteger(year) || year < MIN_YEAR || year > MAX_YEAR) found.year = 'Год, четыре цифры'
    if (!CVC_PATTERN.test(fields.cvc)) found.cvc = '3–4 цифры'
    if (Object.keys(found).length > 0) {
      setErrors(found)
      return
    }
    try {
      await onSubmit({ number, exp_month: month, exp_year: year, cvc: fields.cvc })
    } finally {
      setFields((current) => ({ ...current, number: '', cvc: '' }))
    }
  }

  return (
    <form className="card-form" onSubmit={(event) => void submit(event)} noValidate autoComplete="on">
      <label className="field field--wide">
        <span className="field__label">Номер карты</span>
        <input
          className="input input--mono"
          name="cc-number"
          autoComplete="cc-number"
          inputMode="numeric"
          placeholder="4242 4242 4242 4242"
          value={fields.number}
          disabled={disabled}
          onChange={(e) => set('number', e.target.value)}
          aria-invalid={errors.number !== undefined}
        />
        {errors.number && <span className="field__error">{errors.number}</span>}
      </label>
      <label className="field">
        <span className="field__label">Месяц</span>
        <input
          className="input"
          name="cc-exp-month"
          autoComplete="cc-exp-month"
          inputMode="numeric"
          placeholder="ММ"
          maxLength={2}
          value={fields.month}
          disabled={disabled}
          onChange={(e) => set('month', e.target.value)}
          aria-invalid={errors.month !== undefined}
        />
        {errors.month && <span className="field__error">{errors.month}</span>}
      </label>
      <label className="field">
        <span className="field__label">Год</span>
        <input
          className="input"
          name="cc-exp-year"
          autoComplete="cc-exp-year"
          inputMode="numeric"
          placeholder="ГГГГ"
          maxLength={4}
          value={fields.year}
          disabled={disabled}
          onChange={(e) => set('year', e.target.value)}
          aria-invalid={errors.year !== undefined}
        />
        {errors.year && <span className="field__error">{errors.year}</span>}
      </label>
      <label className="field">
        <span className="field__label">CVC</span>
        <input
          className="input"
          name="cc-csc"
          autoComplete="cc-csc"
          inputMode="numeric"
          placeholder="123"
          maxLength={4}
          value={fields.cvc}
          disabled={disabled}
          onChange={(e) => set('cvc', e.target.value)}
          aria-invalid={errors.cvc !== undefined}
        />
        {errors.cvc && <span className="field__error">{errors.cvc}</span>}
      </label>
      <button type="submit" className="button button--primary field--wide" disabled={disabled}>
        {submitLabel}
      </button>

      <div className="test-cards field--wide">
        <span className="muted">Тестовые карты (срок — любой, CVC — любые 3 цифры):</span>
        <ul>
          {TEST_CARDS.map((card) => (
            <li key={card.number}>
              <button
                type="button"
                className="button button--link input--mono"
                disabled={disabled}
                onClick={() => set('number', card.number)}
              >
                {card.number.replace(/(\d{4})(?=\d)/g, '$1 ')}
              </button>{' '}
              — {card.outcome}
            </li>
          ))}
        </ul>
      </div>
    </form>
  )
}
