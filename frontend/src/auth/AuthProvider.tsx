import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { fetchCurrentUser, login as loginRequest, register as registerRequest } from '../api/auth'
import { getStoredToken, setStoredToken, toApiError } from '../api/client'
import type { User } from '../api/types'

export type AuthStatus = 'loading' | 'authenticated' | 'anonymous'

export interface AuthContextValue {
  user: User | null
  status: AuthStatus
  signIn: (email: string, password: string) => Promise<User>
  signUp: (displayName: string, email: string, password: string) => Promise<User>
  signOut: () => void
  refresh: () => Promise<void>
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth must be used inside <AuthProvider>')
  return value
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [status, setStatus] = useState<AuthStatus>(() => (getStoredToken() ? 'loading' : 'anonymous'))

  useEffect(() => {
    const token = getStoredToken()
    if (!token) {
      setStatus('anonymous')
      return
    }
    let cancelled = false
    fetchCurrentUser()
      .then((current) => {
        if (cancelled) return
        setUser(current)
        setStatus('authenticated')
      })
      .catch(() => {
        if (cancelled) return
        setStoredToken(null)
        setUser(null)
        setStatus('anonymous')
      })
    return () => {
      cancelled = true
    }
  }, [])

  const signIn = useCallback(async (email: string, password: string) => {
    const response = await loginRequest({ email, password })
    setStoredToken(response.access_token)
    setUser(response.user)
    setStatus('authenticated')
    return response.user
  }, [])

  const signUp = useCallback(async (displayName: string, email: string, password: string) => {
    const response = await registerRequest({ email, password, display_name: displayName })
    setStoredToken(response.access_token)
    setUser(response.user)
    setStatus('authenticated')
    return response.user
  }, [])

  const signOut = useCallback(() => {
    setStoredToken(null)
    setUser(null)
    setStatus('anonymous')
  }, [])

  const refresh = useCallback(async () => {
    try {
      const current = await fetchCurrentUser()
      setUser(current)
      setStatus('authenticated')
    } catch (error) {
      const apiError = toApiError(error)
      if (apiError.status === 401) {
        setStoredToken(null)
        setUser(null)
        setStatus('anonymous')
      }
    }
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({ user, status, signIn, signUp, signOut, refresh }),
    [user, status, signIn, signUp, signOut, refresh],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
