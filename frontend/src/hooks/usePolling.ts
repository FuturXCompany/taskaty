import { useEffect, useRef } from 'react'

const DEFAULT_POLL_INTERVAL_MS = 20000

function configuredInterval(): number {
  const raw = import.meta.env?.VITE_POLL_INTERVAL_MS
  const parsed = Number(raw)
  if (!Number.isFinite(parsed) || parsed <= 0) return DEFAULT_POLL_INTERVAL_MS
  return parsed
}

/**
 * Calls `callback` on an interval while the tab is visible, and once more when
 * the window regains focus. Used to keep the board, list and timeline fresh
 * without a push channel.
 */
export function usePolling(callback: () => void, enabled = true): void {
  const callbackRef = useRef(callback)
  callbackRef.current = callback

  useEffect(() => {
    if (!enabled) return
    const interval = configuredInterval()
    const tick = () => {
      if (document.visibilityState === 'visible') callbackRef.current()
    }
    const handleFocus = () => callbackRef.current()
    const id = window.setInterval(tick, interval)
    window.addEventListener('focus', handleFocus)
    return () => {
      window.clearInterval(id)
      window.removeEventListener('focus', handleFocus)
    }
  }, [enabled])
}
