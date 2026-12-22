import { describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { ApiError } from '../../frontend/src/api/client'
import type { User } from '../../frontend/src/api/types'
import { AuthContext, AuthProvider, useAuth, type AuthContextValue } from '../../frontend/src/auth/AuthProvider'
import { SignInPage } from '../../frontend/src/pages/SignInPage'
import { jsonResponse, mockFetch } from './helpers'

const ada: User = {
  id: 'user-1',
  email: 'ada@example.com',
  display_name: 'Ada Lovelace',
  role: 'project_manager',
  weekly_capacity_hours: 40,
  is_active: true,
  created_at: '2026-01-04T10:00:00Z',
}

function renderSignIn(overrides: Partial<AuthContextValue> = {}) {
  const value: AuthContextValue = {
    user: null,
    status: 'anonymous',
    signIn: vi.fn().mockResolvedValue(ada),
    signUp: vi.fn().mockResolvedValue(ada),
    signOut: vi.fn(),
    refresh: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  }
  render(
    <MemoryRouter initialEntries={['/signin']}>
      <AuthContext.Provider value={value}>
        <SignInPage />
      </AuthContext.Provider>
    </MemoryRouter>,
  )
  return value
}

describe('sign-in form', () => {
  it('shows inline errors when the form is submitted empty', async () => {
    const user = userEvent.setup()
    const auth = renderSignIn()

    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByText('Enter your email address.')).toBeInTheDocument()
    expect(screen.getByText('Enter your password.')).toBeInTheDocument()
    expect(auth.signIn).not.toHaveBeenCalled()
  })

  it('rejects a malformed email address', async () => {
    const user = userEvent.setup()
    const auth = renderSignIn()

    await user.type(screen.getByLabelText('Email'), 'not-an-email')
    await user.type(screen.getByLabelText('Password'), 'supersecret')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByText('Enter a valid email address.')).toBeInTheDocument()
    expect(auth.signIn).not.toHaveBeenCalled()
  })

  it('rejects a password shorter than eight characters', async () => {
    const user = userEvent.setup()
    const auth = renderSignIn()

    await user.type(screen.getByLabelText('Email'), 'ada@example.com')
    await user.type(screen.getByLabelText('Password'), 'short')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(
      await screen.findByText('Your password must be at least 8 characters.'),
    ).toBeInTheDocument()
    expect(auth.signIn).not.toHaveBeenCalled()
  })

  it('submits the trimmed email and the password when the form is valid', async () => {
    const user = userEvent.setup()
    const auth = renderSignIn()

    await user.type(screen.getByLabelText('Email'), '  ada@example.com ')
    await user.type(screen.getByLabelText('Password'), 'supersecret')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    await waitFor(() => expect(auth.signIn).toHaveBeenCalledWith('ada@example.com', 'supersecret'))
  })

  it('shows a server error inline instead of crashing', async () => {
    const user = userEvent.setup()
    const signIn = vi
      .fn()
      .mockRejectedValue(new ApiError(401, 'unauthorized', 'Email or password is incorrect.'))
    renderSignIn({ signIn })

    await user.type(screen.getByLabelText('Email'), 'ada@example.com')
    await user.type(screen.getByLabelText('Password'), 'supersecret')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByText('Email or password is incorrect.')).toBeInTheDocument()
  })
})

function SessionProbe() {
  const { status, user } = useAuth()
  return (
    <div>
      <span data-testid="status">{status}</span>
      <span data-testid="user">{user?.display_name ?? 'nobody'}</span>
    </div>
  )
}

describe('session persistence', () => {
  it('restores the signed-in user from the stored token after a reload', async () => {
    window.localStorage.setItem('taskaty.access_token', 'stored-token')
    const calls = mockFetch((call) => {
      if (call.url === '/api/auth/me') return jsonResponse(ada)
      throw new Error(`unexpected request: ${call.method} ${call.url}`)
    })

    render(
      <AuthProvider>
        <SessionProbe />
      </AuthProvider>,
    )

    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('authenticated'))
    expect(screen.getByTestId('user')).toHaveTextContent('Ada Lovelace')
    expect(calls[0].url).toBe('/api/auth/me')
  })

  it('drops a stored token the API no longer accepts', async () => {
    window.localStorage.setItem('taskaty.access_token', 'expired-token')
    mockFetch(() => jsonResponse({ error: { code: 'unauthorized', message: 'Token expired' } }, 401))

    render(
      <AuthProvider>
        <SessionProbe />
      </AuthProvider>,
    )

    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('anonymous'))
    expect(window.localStorage.getItem('taskaty.access_token')).toBeNull()
  })
})
