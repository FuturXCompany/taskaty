import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import { Button } from './ui/Button'

export function AppHeader() {
  const { user, signOut } = useAuth()
  const navigate = useNavigate()

  return (
    <header className="app-header">
      <Link className="app-header__brand" to="/">
        Taskaty
      </Link>
      <Link to="/notifications">Notifications</Link>
      <span className="app-header__spacer" />
      {user ? <span className="app-header__user">{user.display_name}</span> : null}
      <Button
        variant="ghost"
        size="sm"
        onClick={() => {
          signOut()
          navigate('/signin')
        }}
      >
        Sign out
      </Button>
    </header>
  )
}
