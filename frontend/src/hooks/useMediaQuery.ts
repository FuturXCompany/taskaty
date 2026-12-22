import { useEffect, useState } from 'react'

/** True when the viewport currently matches the media query. */
export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false
    return window.matchMedia(query).matches
  })

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
    const list = window.matchMedia(query)
    setMatches(list.matches)
    const handler = (event: MediaQueryListEvent) => setMatches(event.matches)
    list.addEventListener('change', handler)
    return () => list.removeEventListener('change', handler)
  }, [query])

  return matches
}

/** Below this width the board disables drag and uses the card status menu. */
export const NARROW_VIEWPORT_QUERY = '(max-width: 639px)'
