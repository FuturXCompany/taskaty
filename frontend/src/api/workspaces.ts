import { apiFetch, buildQuery } from './client'
import type {
  Paginated,
  Project,
  Workspace,
  WorkspaceMember,
  WorkspaceRole,
} from './types'

export interface ListParams {
  limit?: number
  offset?: number
}

export function listWorkspaces(params: ListParams = {}): Promise<Paginated<Workspace>> {
  return apiFetch<Paginated<Workspace>>(`/workspaces${buildQuery({ ...params })}`)
}

export function createWorkspace(input: {
  name: string
  description?: string
}): Promise<Workspace> {
  return apiFetch<Workspace>('/workspaces', { method: 'POST', body: input })
}

export function getWorkspace(workspaceId: string): Promise<Workspace> {
  return apiFetch<Workspace>(`/workspaces/${workspaceId}`)
}

export function listWorkspaceMembers(
  workspaceId: string,
  params: ListParams = {},
): Promise<Paginated<WorkspaceMember>> {
  return apiFetch<Paginated<WorkspaceMember>>(
    `/workspaces/${workspaceId}/members${buildQuery({ ...params })}`,
  )
}

export function inviteWorkspaceMember(
  workspaceId: string,
  input: { email: string; role: WorkspaceRole },
): Promise<WorkspaceMember> {
  return apiFetch<WorkspaceMember>(`/workspaces/${workspaceId}/members`, {
    method: 'POST',
    body: input,
  })
}

export function updateWorkspaceMemberRole(
  workspaceId: string,
  userId: string,
  role: WorkspaceRole,
): Promise<WorkspaceMember> {
  return apiFetch<WorkspaceMember>(`/workspaces/${workspaceId}/members/${userId}`, {
    method: 'PATCH',
    body: { role },
  })
}

export function removeWorkspaceMember(workspaceId: string, userId: string): Promise<void> {
  return apiFetch<void>(`/workspaces/${workspaceId}/members/${userId}`, { method: 'DELETE' })
}

export function listWorkspaceProjects(
  workspaceId: string,
  params: ListParams = {},
): Promise<Paginated<Project>> {
  return apiFetch<Paginated<Project>>(
    `/workspaces/${workspaceId}/projects${buildQuery({ ...params })}`,
  )
}

export function createWorkspaceProject(
  workspaceId: string,
  input: { name: string; description?: string; target_deadline?: string },
): Promise<Project> {
  return apiFetch<Project>(`/workspaces/${workspaceId}/projects`, { method: 'POST', body: input })
}
