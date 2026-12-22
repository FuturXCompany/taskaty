import { apiDownload, apiFetch, buildQuery } from './client'
import type {
  MilestoneReport,
  StatusReport,
  VelocityReport,
  WorkloadReport,
} from './types'

export type VelocityPeriod = 'day' | 'week' | 'month'

export function getWorkload(projectId: string): Promise<WorkloadReport> {
  return apiFetch<WorkloadReport>(`/projects/${projectId}/analytics/workload`)
}

export function getVelocity(
  projectId: string,
  period: VelocityPeriod,
  buckets?: number,
): Promise<VelocityReport> {
  return apiFetch<VelocityReport>(
    `/projects/${projectId}/analytics/velocity${buildQuery({ period, buckets })}`,
  )
}

export function getMilestoneProgress(projectId: string): Promise<MilestoneReport> {
  return apiFetch<MilestoneReport>(`/projects/${projectId}/analytics/milestones`)
}

export function getStatusReport(
  projectId: string,
  params: { since?: string; until?: string } = {},
): Promise<StatusReport> {
  return apiFetch<StatusReport>(
    `/projects/${projectId}/reports/status${buildQuery({ ...params, format: 'json' })}`,
  )
}

export function downloadStatusReportCsv(
  projectId: string,
  params: { since?: string; until?: string } = {},
): Promise<{ blob: Blob; filename: string }> {
  return apiDownload(
    `/projects/${projectId}/reports/status${buildQuery({ ...params, format: 'csv' })}`,
    'taskaty-status.csv',
  )
}
