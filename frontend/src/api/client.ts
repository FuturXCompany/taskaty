// The single place that talks to the Taskaty HTTP API. Every resource module
// goes through `apiFetch`, so bearer-token handling and error mapping live here
// and nowhere else.

export interface ApiFieldError {
  field: string
  message: string
}

interface ApiErrorEnvelope {
  error?: {
    code?: string
    message?: string
    fields?: ApiFieldError[]
  }
}

const TOKEN_STORAGE_KEY = 'taskaty.access_token'

/** Human-readable fallbacks used when the API sends no message of its own. */
const STATUS_FALLBACKS: Record<number, string> = {
  400: 'Some of the information you entered is not valid.',
  401: 'Your session has expired. Please sign in again.',
  403: 'You do not have permission to do that.',
  404: 'We could not find what you were looking for.',
  409: 'That conflicts with something that already exists.',
  413: 'That file is too large to upload.',
  500: 'Something went wrong on our side. Please try again.',
}

/**
 * A failed API call. `message` is always safe to show to a person: it is the
 * server's own message when there is one, otherwise a readable fallback keyed
 * by status code (so a bare 403 never surfaces as "Request failed").
 */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly fields: ApiFieldError[]

  constructor(status: number, code: string, message: string, fields: ApiFieldError[] = []) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.fields = fields
  }

  /** The message for one request field, for inline form errors. */
  fieldError(field: string): string | undefined {
    return this.fields.find((entry) => entry.field === field)?.message
  }
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error
  if (error instanceof Error) return new ApiError(0, 'unknown_error', error.message)
  return new ApiError(0, 'unknown_error', 'Something went wrong. Please try again.')
}

export function getStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) window.localStorage.setItem(TOKEN_STORAGE_KEY, token)
    else window.localStorage.removeItem(TOKEN_STORAGE_KEY)
  } catch {
    // Storage can be unavailable (private mode, quota); the session then simply
    // does not survive a reload.
  }
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  body?: unknown
  formData?: FormData
  signal?: AbortSignal
  /** Set to false for the two endpoints that are called before sign-in. */
  auth?: boolean
}

function describeError(status: number, serverMessage?: string): string {
  const trimmed = serverMessage?.trim()
  if (trimmed) return trimmed
  return STATUS_FALLBACKS[status] ?? `The request failed with status ${status}.`
}

async function readErrorEnvelope(response: Response): Promise<ApiErrorEnvelope | null> {
  const contentType = response.headers?.get?.('content-type') ?? ''
  if (!contentType.includes('application/json')) return null
  try {
    return (await response.json()) as ApiErrorEnvelope
  } catch {
    return null
  }
}

function authHeaders(auth: boolean): Record<string, string> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (!auth) return headers
  const token = getStoredToken()
  if (token) headers.Authorization = `Bearer ${token}`
  return headers
}

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, formData, signal, auth = true } = options
  const headers = authHeaders(auth)

  let payload: BodyInit | undefined
  if (formData) {
    payload = formData
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }

  let response: Response
  try {
    response = await fetch(`/api${path}`, { method, headers, body: payload, signal })
  } catch (error) {
    if ((error as Error | undefined)?.name === 'AbortError') throw error
    throw new ApiError(
      0,
      'network_error',
      'We could not reach the Taskaty service. Check your connection and try again.',
    )
  }

  if (response.status === 204) return undefined as T

  if (!response.ok) {
    const envelope = await readErrorEnvelope(response)
    const code = envelope?.error?.code ?? 'unknown_error'
    const message = describeError(response.status, envelope?.error?.message)
    throw new ApiError(response.status, code, message, envelope?.error?.fields ?? [])
  }

  const contentType = response.headers?.get?.('content-type') ?? ''
  if (contentType.includes('application/json')) return (await response.json()) as T
  return (await response.text()) as unknown as T
}

/** Fetches a non-JSON response (the CSV status report) as a blob. */
export async function apiDownload(
  path: string,
  fallbackFilename: string,
): Promise<{ blob: Blob; filename: string }> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, { headers: authHeaders(true) })
  } catch {
    throw new ApiError(
      0,
      'network_error',
      'We could not reach the Taskaty service. Check your connection and try again.',
    )
  }

  if (!response.ok) {
    const envelope = await readErrorEnvelope(response)
    throw new ApiError(
      response.status,
      envelope?.error?.code ?? 'unknown_error',
      describeError(response.status, envelope?.error?.message),
      envelope?.error?.fields ?? [],
    )
  }

  const blob = await response.blob()
  const disposition = response.headers?.get?.('content-disposition') ?? ''
  const match = /filename="?([^";]+)"?/i.exec(disposition)
  return { blob, filename: match?.[1] ?? fallbackFilename }
}

export type QueryValue = string | number | boolean | undefined | null

export function buildQuery(params: Record<string, QueryValue>): string {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return
    search.set(key, String(value))
  })
  const query = search.toString()
  return query ? `?${query}` : ''
}
