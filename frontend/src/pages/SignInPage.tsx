import { useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { toApiError } from '../api/client'
import { useAuth } from '../auth/AuthProvider'
import { Button } from '../components/ui/Button'
import { TextField } from '../components/ui/Field'

interface FieldErrors {
  email?: string
  password?: string
  form?: string
}

export function validateSignIn(email: string, password: string): FieldErrors {
  const errors: FieldErrors = {}
  const trimmed = email.trim()
  if (!trimmed) errors.email = 'Enter your email address.'
  else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) errors.email = 'Enter a valid email address.'
  if (!password) errors.password = 'Enter your password.'
  else if (password.length < 8) errors.password = 'Your password must be at least 8 characters.'
  return errors
}

export function SignInPage() {
  const { signIn, status } = useAuth()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<FieldErrors>({})
  const [submitting, setSubmitting] = useState(false)

  const redirectTo = (location.state as { from?: string } | null)?.from ?? '/'

  if (status === 'authenticated') return <Navigate to={redirectTo} replace />

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const found = validateSignIn(email, password)
    setErrors(found)
    if (found.email || found.password) return

    setSubmitting(true)
    try {
      await signIn(email.trim(), password)
    } catch (cause) {
      const apiError = toApiError(cause)
      const fieldErrors: FieldErrors = {
        email: apiError.fieldError('email'),
        password: apiError.fieldError('password'),
      }
      const hasFieldErrors = Boolean(fieldErrors.email || fieldErrors.password)
      setErrors({ ...fieldErrors, form: hasFieldErrors ? undefined : apiError.message })
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="page page--narrow">
      <h1 className="page__title">Sign in to Taskaty</h1>
      <p className="page__subtitle">Pick up where your team left off.</p>

      <form className="card" style={{ marginTop: 16 }} onSubmit={submit} noValidate>
        {errors.form ? (
          <p className="form-error" role="alert">
            {errors.form}
          </p>
        ) : null}
        <TextField
          label="Email"
          name="email"
          type="email"
          autoComplete="email"
          value={email}
          error={errors.email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <TextField
          label="Password"
          name="password"
          type="password"
          autoComplete="current-password"
          value={password}
          error={errors.password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <Button type="submit" busy={submitting}>
          Sign in
        </Button>
      </form>

      <p className="page__subtitle" style={{ marginTop: 12 }}>
        New to Taskaty? <Link to="/signup">Create an account</Link>
      </p>
    </main>
  )
}
