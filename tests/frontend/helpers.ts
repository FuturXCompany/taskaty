import { vi } from 'vitest'

export interface ApiFieldError {
  field: string
  message: string
}

/** A minimal Response stand-in so tests never depend on a real HTTP stack. */
function makeResponse(
  status: number,
  headers: Record<string, string>,
  body: unknown,
  blobBody: Blob,
): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers(headers),
    json: async () => body,
    text: async () => (typeof body === 'string' ? body : JSON.stringify(body)),
    blob: async () => blobBody,
  } as unknown as Response
}

export function jsonResponse(body: unknown, status = 200): Response {
  return makeResponse(
    status,
    { 'content-type': 'application/json' },
    body,
    new Blob([JSON.stringify(body)], { type: 'application/json' }),
  )
}

export function errorResponse(
  status: number,
  code: string,
  message: string,
  fields: ApiFieldError[] = [],
): Response {
  return jsonResponse({ error: { code, message, fields } }, status)
}

export function csvResponse(text: string, filename: string): Response {
  return makeResponse(
    200,
    {
      'content-type': 'text/csv; charset=utf-8',
      'content-disposition': `attachment; filename="${filename}"`,
    },
    text,
    new Blob([text], { type: 'text/csv' }),
  )
}

export interface RecordedCall {
  url: string
  method: string
  body: unknown
}

export type FetchHandler = (call: RecordedCall) => Response | Promise<Response>

/**
 * Installs a fetch stub that routes by URL and method, and records every call
 * so a test can assert on the request the UI actually made.
 */
export function mockFetch(handler: FetchHandler): RecordedCall[] {
  const calls: RecordedCall[] = []
  const stub = vi.fn(async (input: unknown, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : String((input as { url?: string })?.url ?? input)
    const method = (init?.method ?? 'GET').toUpperCase()
    let body: unknown = undefined
    if (typeof init?.body === 'string') {
      try {
        body = JSON.parse(init.body)
      } catch {
        body = init.body
      }
    }
    const call: RecordedCall = { url, method, body }
    calls.push(call)
    return handler(call)
  })
  vi.stubGlobal('fetch', stub)
  return calls
}
