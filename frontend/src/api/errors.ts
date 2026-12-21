import { ApiError, TransportErrorCode } from './client'

// Backend error codes the UI branches on. `as const` objects, not enums: erasableSyntaxOnly.
export const ErrorCode = {
  TOKEN_MISSING: 'token_missing',
  TOKEN_INVALID: 'token_invalid',
  TOKEN_EXPIRED: 'token_expired',
  INSUFFICIENT_FUNDS: 'insufficient_funds',
  BUSY: 'busy',
  OVERLOADED: 'overloaded',
  PAYMENT_NOT_FOUND: 'payment_not_found',
  PAYMENT_STATUS_CONFLICT: 'payment_status_conflict',
  PAYMENT_EXPIRED: 'payment_expired',
  CARD_NOT_SUPPORTED: 'card_not_supported',
  VALIDATION_FAILED: 'validation_failed',
} as const

const TEXT_BY_CODE: Record<string, string> = {
  [ErrorCode.TOKEN_MISSING]: 'Сессия истекла, войдите снова',
  [ErrorCode.TOKEN_INVALID]: 'Сессия истекла, войдите снова',
  [ErrorCode.TOKEN_EXPIRED]: 'Сессия истекла, войдите снова',
  customer_not_found: 'Покупатель не найден',
  product_not_found: 'Товар не найден',
  order_not_found: 'Заказ не найден',
  account_not_found: 'Счёт покупателя не найден',
  [ErrorCode.INSUFFICIENT_FUNDS]: 'Не хватает денег на балансе',
  [ErrorCode.BUSY]: 'Счёт занят другой операцией, повторите',
  [ErrorCode.OVERLOADED]: 'Сервис перегружен, повторите через секунду',
  [ErrorCode.VALIDATION_FAILED]: 'Проверьте введённые данные',
  amount_invalid: 'Некорректная сумма',
  [ErrorCode.PAYMENT_NOT_FOUND]: 'Платёж не найден',
  [ErrorCode.PAYMENT_STATUS_CONFLICT]: 'Платёж уже завершён',
  [ErrorCode.PAYMENT_EXPIRED]: 'Срок оплаты истёк',
  [ErrorCode.CARD_NOT_SUPPORTED]: 'Карта не поддерживается: подходят только тестовые номера',
  idempotency_key_reused: 'Повторный запрос с другими данными',
  api_key_missing: 'Не передан ключ магазина',
  api_key_invalid: 'Неверный ключ магазина',
  [TransportErrorCode.NETWORK_ERROR]: 'Сервер недоступен, проверьте соединение',
}

// Text for any thrown value: by code first, the server message as a fallback.
export function errorText(error: unknown): string {
  if (error instanceof ApiError) return TEXT_BY_CODE[error.code] ?? error.message
  return 'Что-то пошло не так'
}

// Why the operator declined a card (PublicPaymentOut.failure_code).
const TEXT_BY_FAILURE_CODE: Record<string, string> = {
  card_declined: 'банк отклонил карту',
  insufficient_funds: 'на карте недостаточно средств',
}

export function failureCodeText(code: string | null): string {
  if (code === null) return 'причина не указана'
  return TEXT_BY_FAILURE_CODE[code] ?? code
}
