import { Link } from 'react-router'

import { formatMoney } from '../money'
import { PayOutcomeKind, type PayResult } from './usePayOrder'

type Props = {
  result: PayResult
  // A retry hides the outcome: the caller shows its own pending state until the new outcome.
  onRetry: () => void
  onClose?: () => void
}

export function PayOutcome({ result, onRetry, onClose }: Props) {
  return (
    <div className={`outcome outcome--${result.kind}`} role="status">
      <div className="outcome__body">{body(result, onRetry)}</div>
      {onClose && (
        <button type="button" className="outcome__close" aria-label="Скрыть" onClick={onClose}>
          ×
        </button>
      )}
    </div>
  )
}

function body(result: PayResult, onRetry: () => void) {
  switch (result.kind) {
    case PayOutcomeKind.PAID:
      return (
        <>
          <strong>Оплачено.</strong> Списано {formatMoney(result.order.amount)}, баланс в шапке обновлён.
        </>
      )
    case PayOutcomeKind.INSUFFICIENT_FUNDS:
      return (
        <>
          <strong>Не хватает денег.</strong> Нужно {formatMoney(result.amount)}, на балансе{' '}
          {formatMoney(result.balance)}. <Link to="/top-up">Пополнить баланс</Link>
        </>
      )
    case PayOutcomeKind.BUSY:
      return (
        <>
          <strong>Счёт занят другой операцией.</strong>{' '}
          {result.retryAfter !== null && `Повторите через ${result.retryAfter} с. `}
          <button type="button" className="button button--small" onClick={onRetry}>
            Повторить
          </button>
        </>
      )
    case PayOutcomeKind.ERROR:
      return (
        <>
          <strong>Оплата не прошла.</strong> {result.message}
        </>
      )
  }
}
