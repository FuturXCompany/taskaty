import { useCallback, useEffect, useRef, useState } from 'react'
import { toApiError, type ApiError } from '../api/client'

export interface ApiState<T> {
  data: T | null
  loading: boolean
  error: ApiError | null
  /** Refetches and shows the loading state again. */
  reload: () => void
  /** Refetches without disturbing what is already on screen. */
  refresh: () => void
}

/**
 * Runs an API loader and tracks its loading / error / data state. The loader is
 * read through a ref so callers do not have to memoise it; `deps` decides when
 * the request is re-issued.
 */
export function useApi<T>(loader: () => Promise<T>, deps: unknown[]): ApiState<T> {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<ApiError | null>(null)
  const [nonce, setNonce] = useState(0)
  const loaderRef = useRef(loader)
  loaderRef.current = loader

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    loaderRef.current()
      .then((result) => {
        if (cancelled) return
        setData(result)
        setLoading(false)
      })
      .catch((cause: unknown) => {
        if (cancelled) return
        setError(toApiError(cause))
        setLoading(false)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce])

  const reload = useCallback(() => setNonce((value) => value + 1), [])

  const refresh = useCallback(() => {
    loaderRef.current()
      .then((result) => setData(result))
      .catch((cause: unknown) => setError(toApiError(cause)))
  }, [])

  return { data, loading, error, reload, refresh }
}
