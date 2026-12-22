import { useState } from 'react'
import { toApiError } from '../api/client'
import { listNotifications, markAllNotificationsRead, markNotificationRead } from '../api/notifications'
import { Button } from '../components/ui/Button'
import { EmptyState } from '../components/ui/EmptyState'
import { ErrorState } from '../components/ui/ErrorState'
import { Spinner } from '../components/ui/Spinner'
import { useApi } from '../hooks/useApi'
import { formatDateTime } from '../lib/format'

export function NotificationsPage() {
  const notifications = useApi(() => listNotifications({ limit: 100 }), [])
  const [error, setError] = useState<string | null>(null)

  const markRead = async (id: string) => {
    setError(null)
    try {
      await markNotificationRead(id)
      notifications.reload()
    } catch (cause) {
      setError(toApiError(cause).message)
    }
  }

  const markAll = async () => {
    setError(null)
    try {
      await markAllNotificationsRead()
      notifications.reload()
    } catch (cause) {
      setError(toApiError(cause).message)
    }
  }

  return (
    <main className="page">
      <header className="page__header">
        <div>
          <h1 className="page__title">Notifications</h1>
          {notifications.data ? (
            <p className="page__subtitle">{`${notifications.data.unread_count} unread`}</p>
          ) : null}
        </div>
        <Button variant="secondary" size="sm" onClick={() => void markAll()}>
          Mark all as read
        </Button>
      </header>

      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}
      {notifications.loading ? <Spinner label="Loading notifications" /> : null}
      {notifications.error ? (
        <ErrorState message={notifications.error.message} onRetry={notifications.reload} />
      ) : null}
      {notifications.data && notifications.data.items.length === 0 ? (
        <EmptyState title="You are all caught up" description="New activity will show up here." />
      ) : null}

      {notifications.data && notifications.data.items.length > 0 ? (
        <ul className="list-plain">
          {notifications.data.items.map((notification) => (
            <li key={notification.id} className="card">
              <div className="row row--between">
                <strong>{notification.title}</strong>
                <span className="card__meta">{formatDateTime(notification.created_at)}</span>
              </div>
              {notification.body ? <p className="card__meta">{notification.body}</p> : null}
              {notification.read_at ? (
                <span className="badge badge--ok">Read</span>
              ) : (
                <Button variant="ghost" size="sm" onClick={() => void markRead(notification.id)}>
                  Mark as read
                </Button>
              )}
            </li>
          ))}
        </ul>
      ) : null}
    </main>
  )
}
