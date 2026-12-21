// Thin fetch transport: the only place that knows HTTP. Pages call API functions, never fetch.

type Extra = Record<string, unknown>

// Codes the client itself produces when there is no ErrorBody to read.
export const TransportErrorCode = {
  NETWORK_ERROR: 'network_error',
  UNEXPECTED_RESPONSE: 'unexpected_response',
} as const

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly extra: Extra
  // Seconds from the Retry-After header (503 busy/overloaded), null when absent.
  readonly retryAfter: number | null

  constructor(status: number, code: string, message: string, extra: Extra = {}, retryAfter: number | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.extra = extra
    this.retryAfter = retryAfter
  }
}

type UnauthorizedHandler = (error: ApiError) => void

let onUnauthorized: UnauthorizedHandler | null = null

// The session layer registers its reset here: any 401 on an authorized request ends the session.
export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  onUnauthorized = handler
}

export type RequestOptions = {
  body?: unknown
  token?: string
  headers?: Record<string, string>
  query?: Record<string, string | number>
}

const HTTP_UNAUTHORIZED = 401
const HTTP_NO_CONTENT = 204

export async function request<T>(method: string, url: string, options: RequestOptions = {}): Promise<T> {
  const { body, token, headers = {}, query } = options
  const finalHeaders: Record<string, string> = { Accept: 'application/json', ...headers }
  if (body !== undefined) finalHeaders['Content-Type'] = 'application/json'
  if (token) finalHeaders.Authorization = `Bearer ${token}`

  let response: Response
  try {
    response = await fetch(withQuery(url, query), {
      method,
      headers: finalHeaders,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, TransportErrorCode.NETWORK_ERROR, 'Сервер недоступен')
  }

  if (response.ok) {
    if (response.status === HTTP_NO_CONTENT) return undefined as T
    return (await response.json()) as T
  }

  const error = await toApiError(response)
  if (error.status === HTTP_UNAUTHORIZED && token) onUnauthorized?.(error)
  throw error
}

function withQuery(url: string, query: RequestOptions['query']): string {
  if (!query) return url
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) params.set(key, String(value))
  return `${url}?${params.toString()}`
}

async function toApiError(response: Response): Promise<ApiError> {
  const retryAfter = parseRetryAfter(response.headers.get('Retry-After'))
  let payload: unknown = null
  try {
    payload = await response.json()
  } catch {
    // Not JSON (proxy error page, backend down): fall through to the generic error below.
  }
  if (isErrorBody(payload)) {
    return new ApiError(response.status, payload.code, payload.message, payload.extra ?? {}, retryAfter)
  }
  return new ApiError(
    response.status,
    TransportErrorCode.UNEXPECTED_RESPONSE,
    `Неожиданный ответ сервера (HTTP ${response.status})`,
    {},
    retryAfter,
  )
}

function isErrorBody(value: unknown): value is { code: string; message: string; extra?: Extra } {
  if (typeof value !== 'object' || value === null) return false
  const candidate = value as Record<string, unknown>
  return typeof candidate.code === 'string' && typeof candidate.message === 'string'
}

function parseRetryAfter(header: string | null): number | null {
  if (header === null) return null
  const seconds = Number(header)
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : null
}
