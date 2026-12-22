import { apiFetch, buildQuery } from './client'
import type { Milestone, Paginated, Project } from './types'

export function getProject(projectId: string): Promise<Project> {
  return apiFetch<Project>(`/projects/${projectId}`)
}

export function listMilestones(
  projectId: string,
  params: { limit?: number; offset?: number } = {},
): Promise<Paginated<Milestone>> {
  return apiFetch<Paginated<Milestone>>(`/projects/${projectId}/milestones${buildQuery({ ...params })}`)
}

export function createMilestone(
  projectId: string,
  input: { title: string; target_date: string },
): Promise<Milestone> {
  return apiFetch<Milestone>(`/projects/${projectId}/milestones`, { method: 'POST', body: input })
}

export function deleteMilestone(milestoneId: string): Promise<void> {
  return apiFetch<void>(`/milestones/${milestoneId}`, { method: 'DELETE' })
}
