import { describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type {
  StatusReport,
  VelocityReport,
  WorkloadReport,
} from '../../frontend/src/api/types'
import { StatusReportPanel } from '../../frontend/src/components/analytics/StatusReportPanel'
import { VelocityChart } from '../../frontend/src/components/analytics/VelocityChart'
import { WorkloadPanel } from '../../frontend/src/components/analytics/WorkloadPanel'
import { csvResponse, errorResponse, jsonResponse, mockFetch } from './helpers'

const workload: WorkloadReport = {
  project_id: 'proj-1',
  generated_at: '2026-01-06T09:12:00Z',
  members: [
    {
      user_id: 'user-1',
      display_name: 'Ada Lovelace',
      email: 'ada@example.com',
      workspace_role: 'member',
      active_task_count: 4,
      assigned_estimated_hours: 50,
      logged_hours: 11.5,
      remaining_estimated_hours: 38.5,
      weekly_capacity_hours: 40,
      capacity_ratio: 1.25,
      over_capacity: true,
      upcoming_deadlines: [
        {
          task_id: 'task-1',
          title: 'Design the board API',
          due_date: '2026-01-10T17:00:00Z',
          priority: 'high',
          status: 'in_progress',
          days_until_due: 4,
        },
      ],
    },
    {
      user_id: 'user-2',
      display_name: 'Grace Hopper',
      email: 'grace@example.com',
      workspace_role: 'manager',
      active_task_count: 1,
      assigned_estimated_hours: 8,
      logged_hours: 2,
      remaining_estimated_hours: 6,
      weekly_capacity_hours: 40,
      capacity_ratio: 0.2,
      over_capacity: false,
      upcoming_deadlines: [],
    },
  ],
}

const velocity: VelocityReport = {
  project_id: 'proj-1',
  period: 'week',
  from: '2025-10-20',
  to: '2026-01-11',
  buckets: [
    {
      bucket_start: '2025-12-29',
      bucket_end: '2026-01-05',
      label: '2026-W01',
      completed_count: 3,
      pending_count: 12,
    },
    {
      bucket_start: '2026-01-05',
      bucket_end: '2026-01-12',
      label: '2026-W02',
      completed_count: 5,
      pending_count: 9,
    },
  ],
  project: { completed_total: 8, pending_total: 9, average_completed_per_bucket: 4 },
  members: [],
}

const statusReport: StatusReport = {
  project_id: 'proj-1',
  project_name: 'Q1 Platform',
  generated_at: '2026-01-06T09:12:00Z',
  window: { since: '2025-12-30T00:00:00Z', until: '2026-01-06T09:12:00Z' },
  summary: {
    completed_count: 5,
    delayed_count: 2,
    blocker_count: 1,
    total_estimated_hours: 120,
    total_logged_hours: 64.5,
  },
  completed: [
    {
      task_id: 'task-9',
      title: 'Define the data model',
      milestone: 'Beta',
      assignees: ['Ada Lovelace'],
      completed_at: '2026-01-02T15:00:00Z',
      logged_hours: 5.5,
    },
  ],
  delayed: [
    {
      task_id: 'task-1',
      title: 'Design the board API',
      milestone: 'Beta',
      assignees: ['Ada Lovelace'],
      due_date: '2026-01-04T17:00:00Z',
      days_overdue: 2,
      status: 'in_progress',
      priority: 'high',
    },
  ],
  blockers: [
    {
      comment_id: 'comment-1',
      task_id: 'task-1',
      task_title: 'Design the board API',
      author: 'Ada Lovelace',
      body: 'Blocked on the staging credentials',
      created_at: '2026-01-05T11:00:00Z',
    },
  ],
}

describe('workload panel', () => {
  it('renders each member with their active task count and capacity ratio', async () => {
    mockFetch((call) => {
      if (call.url === '/api/projects/proj-1/analytics/workload') return jsonResponse(workload)
      throw new Error(`unexpected request: ${call.method} ${call.url}`)
    })

    render(<WorkloadPanel projectId="proj-1" />)

    expect(await screen.findByText('Ada Lovelace')).toBeInTheDocument()
    expect(screen.getByText('4 active tasks')).toBeInTheDocument()
    expect(screen.getByText('Capacity ratio 1.25 of 40 h per week')).toBeInTheDocument()
    expect(screen.getByText('Over capacity')).toBeInTheDocument()
    expect(screen.getByText('Design the board API')).toBeInTheDocument()

    expect(screen.getByText('Grace Hopper')).toBeInTheDocument()
    expect(screen.getByText('Capacity ratio 0.20 of 40 h per week')).toBeInTheDocument()
    expect(screen.getAllByText('Over capacity')).toHaveLength(1)
  })

  it('shows a readable error instead of a blank panel when the API fails', async () => {
    mockFetch(() =>
      errorResponse(403, 'forbidden', 'You do not have permission to perform this action.'),
    )

    render(<WorkloadPanel projectId="proj-1" />)

    expect(
      await screen.findByText('You do not have permission to perform this action.'),
    ).toBeInTheDocument()
  })

  it('shows an empty state when the workspace has no members', async () => {
    mockFetch(() => jsonResponse({ ...workload, members: [] }))

    render(<WorkloadPanel projectId="proj-1" />)

    expect(await screen.findByText('No members to show')).toBeInTheDocument()
  })
})

describe('velocity chart', () => {
  it('refetches the report when the period switch changes', async () => {
    const user = userEvent.setup()
    const calls = mockFetch((call) => {
      if (call.url.startsWith('/api/projects/proj-1/analytics/velocity')) {
        const period = new URL(call.url, 'http://localhost').searchParams.get('period')
        return jsonResponse({ ...velocity, period })
      }
      throw new Error(`unexpected request: ${call.method} ${call.url}`)
    })

    render(<VelocityChart projectId="proj-1" />)

    await waitFor(() =>
      expect(calls.some((call) => call.url.includes('period=week'))).toBe(true),
    )

    await user.click(screen.getByRole('button', { name: 'Month' }))

    await waitFor(() =>
      expect(calls.some((call) => call.url.includes('period=month'))).toBe(true),
    )
    expect(screen.getByRole('button', { name: 'Month' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('shows a readable error when the velocity request fails', async () => {
    mockFetch(() => errorResponse(400, 'validation_error', 'period must be one of day, week, month'))

    render(<VelocityChart projectId="proj-1" />)

    expect(
      await screen.findByText('period must be one of day, week, month'),
    ).toBeInTheDocument()
  })
})

describe('status report panel', () => {
  it('downloads the CSV export when the button is pressed', async () => {
    const user = userEvent.setup()
    const createObjectURL = vi.fn(() => 'blob:taskaty-status')
    const revokeObjectURL = vi.fn()
    const originalCreate = URL.createObjectURL
    const originalRevoke = URL.revokeObjectURL
    ;(URL as unknown as { createObjectURL: unknown }).createObjectURL = createObjectURL
    ;(URL as unknown as { revokeObjectURL: unknown }).revokeObjectURL = revokeObjectURL
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

    const calls = mockFetch((call) => {
      if (call.url.includes('format=csv')) {
        return csvResponse(
          'section,task_id,title\ncompleted,task-9,Define the data model\n',
          'taskaty-status-q1-platform-2026-01-06.csv',
        )
      }
      if (call.url.startsWith('/api/projects/proj-1/reports/status')) {
        return jsonResponse(statusReport)
      }
      throw new Error(`unexpected request: ${call.method} ${call.url}`)
    })

    render(<StatusReportPanel projectId="proj-1" />)
    expect(await screen.findByText('5 completed')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Download CSV' }))

    await waitFor(() => expect(clickSpy).toHaveBeenCalledTimes(1))
    expect(calls.some((call) => call.url.includes('format=csv'))).toBe(true)
    expect(createObjectURL).toHaveBeenCalledTimes(1)
    expect(revokeObjectURL).toHaveBeenCalledTimes(1)

    URL.createObjectURL = originalCreate
    URL.revokeObjectURL = originalRevoke
  })

  it('summarises completed work, delayed tasks and blockers', async () => {
    mockFetch(() => jsonResponse(statusReport))

    render(<StatusReportPanel projectId="proj-1" />)

    expect(await screen.findByText('5 completed')).toBeInTheDocument()
    expect(screen.getByText('2 delayed')).toBeInTheDocument()
    expect(screen.getByText('1 blockers')).toBeInTheDocument()
    expect(screen.getByText('Define the data model')).toBeInTheDocument()
    expect(screen.getByText('2d overdue')).toBeInTheDocument()
    expect(screen.getByText('Blocked on the staging credentials')).toBeInTheDocument()
  })
})
