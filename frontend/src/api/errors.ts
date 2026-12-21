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
  TOP_UP_AMOUNT_OUT_OF_RANGE: 'top_up_amount_out_of_range',
  IDEMPOTENCY_KEY_REUSED: 'idempotency_key_reused',
  OPERATOR_UNAVAILABLE: 'operator_unavailable',
  RECONCILIATION_IN_PROGRESS: 'reconciliation_in_progress',
  FAULT_RULE_INVALID: 'fault_rule_invalid',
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
  [ErrorCode.IDEMPOTENCY_KEY_REUSED]: 'Повторный запрос с другими данными',
  [ErrorCode.TOP_UP_AMOUNT_OUT_OF_RANGE]: 'Сумма вне допустимых пределов',
  [ErrorCode.OPERATOR_UNAVAILABLE]: 'Оператор недоступен: платёж не создан, ничего не потеряно — повторите',
  top_up_not_found: 'Пополнение не найдено',
  [ErrorCode.RECONCILIATION_IN_PROGRESS]: 'Сверка уже идёт',
  reconciliation_run_not_found: 'Запуск сверки не найден',
  [ErrorCode.FAULT_RULE_INVALID]: 'Задержка задаётся только в режиме «задержка», и там она обязательна',
  fault_rule_not_found: 'Правило уже снято',
  event_not_found: 'Событие оператора не найдено',
  // Panel keys live on the proxy (D-0040): the browser never sends one, so a 401 here is the proxy's setup.
  api_key_missing: 'Прокси не подставил ключ панели: проверьте SHOP_PANEL_KEY и PAYMOCK_MERCHANT_API_KEY',
  api_key_invalid: 'Ключ панели на прокси не совпадает с ключом сервиса',
  timeout: 'Сервер не ответил вовремя, повторите',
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
