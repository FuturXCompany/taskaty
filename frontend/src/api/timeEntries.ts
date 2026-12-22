import { apiFetch, buildQuery } from './client'
import type { TimeEntry, TimeEntryPage, Timer, TimerStopResponse } from './types'

export function listTimeEntries(
  taskId: string,
  params: { limit?: number; offset?: number } = {},
): Promise<TimeEntryPage> {
  return apiFetch<TimeEntryPage>(`/tasks/${taskId}/time-entries${buildQuery({ ...params })}`)
}

export function createTimeEntry(
  taskId: string,
  input: { hours: number; entry_date?: string; note?: string },
): Promise<TimeEntry> {
  return apiFetch<TimeEntry>(`/tasks/${taskId}/time-entries`, { method: 'POST', body: input })
}

export function deleteTimeEntry(entryId: string): Promise<void> {
  return apiFetch<void>(`/time-entries/${entryId}`, { method: 'DELETE' })
}

export function startTimer(taskId: string): Promise<Timer> {
  return apiFetch<Timer>(`/tasks/${taskId}/timer/start`, { method: 'POST' })
}

export function stopTimer(taskId: string): Promise<TimerStopResponse> {
  return apiFetch<TimerStopResponse>(`/tasks/${taskId}/timer/stop`, { method: 'POST' })
}

export function getActiveTimer(): Promise<{ timer: Timer | null }> {
  return apiFetch<{ timer: Timer | null }>('/timers/active')
}
