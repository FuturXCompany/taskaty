import { apiFetch, buildQuery } from './client'
import type {
  Attachment,
  BoardData,
  Paginated,
  TaskCardData,
  TaskDetail,
  TaskPriority,
  TaskStatus,
} from './types'

export interface BoardParams {
  milestone_id?: string
  assignee_id?: string
}

export function getBoard(projectId: string, params: BoardParams = {}): Promise<BoardData> {
  return apiFetch<BoardData>(`/projects/${projectId}/board${buildQuery({ ...params })}`)
}

export interface ListTasksParams {
  view?: 'list' | 'timeline'
  sort?: 'due_date' | 'priority' | 'status' | 'created_at'
  order?: 'asc' | 'desc'
  status?: TaskStatus
  priority?: TaskPriority
  assignee_id?: string
  milestone_id?: string
  limit?: number
  offset?: number
}

export function listTasks(
  projectId: string,
  params: ListTasksParams = {},
): Promise<Paginated<TaskCardData>> {
  return apiFetch<Paginated<TaskCardData>>(`/projects/${projectId}/tasks${buildQuery({ ...params })}`)
}

export function getTask(taskId: string): Promise<TaskDetail> {
  return apiFetch<TaskDetail>(`/tasks/${taskId}`)
}

export interface CreateTaskInput {
  title: string
  description?: string
  priority?: TaskPriority
  estimate_hours?: number
  start_date?: string
  due_date?: string
  milestone_id?: string | null
  parent_task_id?: string | null
  assignee_ids?: string[]
}

export function createTask(projectId: string, input: CreateTaskInput): Promise<TaskDetail> {
  return apiFetch<TaskDetail>(`/projects/${projectId}/tasks`, { method: 'POST', body: input })
}

export function updateTask(taskId: string, input: Partial<CreateTaskInput>): Promise<TaskDetail> {
  return apiFetch<TaskDetail>(`/tasks/${taskId}`, { method: 'PATCH', body: input })
}

export function deleteTask(taskId: string): Promise<void> {
  return apiFetch<void>(`/tasks/${taskId}`, { method: 'DELETE' })
}

export function updateTaskStatus(
  taskId: string,
  status: TaskStatus,
  note?: string,
): Promise<TaskDetail> {
  return apiFetch<TaskDetail>(`/tasks/${taskId}/status`, {
    method: 'PATCH',
    body: note ? { status, note } : { status },
  })
}

export function approveTask(taskId: string, note?: string): Promise<TaskDetail> {
  return apiFetch<TaskDetail>(`/tasks/${taskId}/approve`, {
    method: 'POST',
    body: note ? { note } : {},
  })
}

export function addDependency(taskId: string, dependsOnTaskId: string): Promise<TaskDetail> {
  return apiFetch<TaskDetail>(`/tasks/${taskId}/dependencies`, {
    method: 'POST',
    body: { depends_on_task_id: dependsOnTaskId },
  })
}

export function removeDependency(taskId: string, dependsOnTaskId: string): Promise<TaskDetail> {
  return apiFetch<TaskDetail>(`/tasks/${taskId}/dependencies/${dependsOnTaskId}`, {
    method: 'DELETE',
  })
}

export function uploadAttachment(taskId: string, file: File): Promise<Attachment> {
  const formData = new FormData()
  formData.append('file', file)
  return apiFetch<Attachment>(`/tasks/${taskId}/attachments`, { method: 'POST', formData })
}

export function listAttachments(
  taskId: string,
  params: { limit?: number; offset?: number } = {},
): Promise<Paginated<Attachment>> {
  return apiFetch<Paginated<Attachment>>(`/tasks/${taskId}/attachments${buildQuery({ ...params })}`)
}
