import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from './AuthProvider'
import { Spinner } from '../components/ui/Spinner'

/** Sends anonymous visitors to the sign-in screen and remembers where they were going. */
export function RequireAuth() {
  const { status } = useAuth()
  const location = useLocation()

  if (status === 'loading') {
    return (
      <div className="page page--centered">
        <Spinner label="Restoring your session" />
      </div>
    )
  }

  if (status !== 'authenticated') {
    return <Navigate to="/signin" replace state={{ from: location.pathname + location.search }} />
  }

  return <Outlet />
}
