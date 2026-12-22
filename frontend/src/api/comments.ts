import { apiFetch, buildQuery } from './client'
import type { Comment, Paginated } from './types'

export function listComments(
  taskId: string,
  params: { limit?: number; offset?: number } = {},
): Promise<Paginated<Comment>> {
  return apiFetch<Paginated<Comment>>(`/tasks/${taskId}/comments${buildQuery({ ...params })}`)
}

export function createComment(
  taskId: string,
  input: { body: string; is_blocker?: boolean },
): Promise<Comment> {
  return apiFetch<Comment>(`/tasks/${taskId}/comments`, { method: 'POST', body: input })
}
