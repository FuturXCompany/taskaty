import { apiFetch, buildQuery } from './client'
import type { Notification, NotificationPage } from './types'

export function listNotifications(
  params: { unread_only?: boolean; limit?: number; offset?: number } = {},
): Promise<NotificationPage> {
  return apiFetch<NotificationPage>(`/notifications${buildQuery({ ...params })}`)
}

export function markNotificationRead(notificationId: string): Promise<Notification> {
  return apiFetch<Notification>(`/notifications/${notificationId}/read`, { method: 'POST' })
}

export function markAllNotificationsRead(): Promise<{ updated: number }> {
  return apiFetch<{ updated: number }>('/notifications/read-all', { method: 'POST' })
}
