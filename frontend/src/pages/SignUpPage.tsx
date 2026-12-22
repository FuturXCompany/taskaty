import { useState, type FormEvent } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { toApiError } from '../api/client'
import { useAuth } from '../auth/AuthProvider'
import { Button } from '../components/ui/Button'
import { TextField } from '../components/ui/Field'

interface FieldErrors {
  displayName?: string
  email?: string
  password?: string
  confirmPassword?: string
  form?: string
}

export function validateSignUp(
  displayName: string,
  email: string,
  password: string,
  confirmPassword: string,
): FieldErrors {
  const errors: FieldErrors = {}
  if (!displayName.trim()) errors.displayName = 'Enter your name.'
  const trimmedEmail = email.trim()
  if (!trimmedEmail) errors.email = 'Enter your email address.'
  else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) errors.email = 'Enter a valid email address.'
  if (!password) errors.password = 'Choose a password.'
  else if (password.length < 8) errors.password = 'Your password must be at least 8 characters.'
  if (confirmPassword !== password) errors.confirmPassword = 'The two passwords do not match.'
  return errors
}

export function SignUpPage() {
  const { signUp, status } = useAuth()
  const [displayName, setDisplayName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [errors, setErrors] = useState<FieldErrors>({})
  const [submitting, setSubmitting] = useState(false)

  if (status === 'authenticated') return <Navigate to="/" replace />

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const found = validateSignUp(displayName, email, password, confirmPassword)
    setErrors(found)
    if (Object.keys(found).length > 0) return

    setSubmitting(true)
    try {
      await signUp(displayName.trim(), email.trim(), password)
    } catch (cause) {
      const apiError = toApiError(cause)
      const fieldErrors: FieldErrors = {
        displayName: apiError.fieldError('display_name'),
        email: apiError.fieldError('email'),
        password: apiError.fieldError('password'),
      }
      const hasFieldErrors = Boolean(
        fieldErrors.displayName || fieldErrors.email || fieldErrors.password,
      )
      setErrors({ ...fieldErrors, form: hasFieldErrors ? undefined : apiError.message })
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="page page--narrow">
      <h1 className="page__title">Create your Taskaty account</h1>
      <p className="page__subtitle">Set up a workspace and invite your team in minutes.</p>

      <form className="card" style={{ marginTop: 16 }} onSubmit={submit} noValidate>
        {errors.form ? (
          <p className="form-error" role="alert">
            {errors.form}
          </p>
        ) : null}
        <TextField
          label="Display name"
          name="display_name"
          autoComplete="name"
          value={displayName}
          error={errors.displayName}
          onChange={(event) => setDisplayName(event.target.value)}
        />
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
          autoComplete="new-password"
          value={password}
          error={errors.password}
          hint="At least 8 characters."
          onChange={(event) => setPassword(event.target.value)}
        />
        <TextField
          label="Confirm password"
          name="confirm_password"
          type="password"
          autoComplete="new-password"
          value={confirmPassword}
          error={errors.confirmPassword}
          onChange={(event) => setConfirmPassword(event.target.value)}
        />
        <Button type="submit" busy={submitting}>
          Create account
        </Button>
      </form>

      <p className="page__subtitle" style={{ marginTop: 12 }}>
        Already have an account? <Link to="/signin">Sign in</Link>
      </p>
    </main>
  )
}
