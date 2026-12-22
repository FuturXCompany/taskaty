// TypeScript mirrors of the JSON contracts documented in docs/architecture.md.
// Field names are kept identical to the wire format on purpose.

export type GlobalRole = 'admin' | 'project_manager' | 'member'
export type WorkspaceRole = 'owner' | 'manager' | 'member'
export type TaskStatus = 'todo' | 'in_progress' | 'under_review' | 'completed'
export type TaskPriority = 'low' | 'medium' | 'high' | 'critical'
export type TimeEntrySource = 'manual' | 'timer'
export type NotificationType =
  | 'deadline_reminder'
  | 'overdue'
  | 'review_requested'
  | 'mention'
  | 'task_assigned'
  | 'approval_recorded'
  | 'status_changed'

export interface Paginated<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface User {
  id: string
  email: string
  display_name: string
  role: GlobalRole
  weekly_capacity_hours: number
  is_active: boolean
  created_at: string
}

export interface AuthResponse {
  access_token: string
  token_type: string
  expires_in: number
  user: User
}

export interface Workspace {
  id: string
  name: string
  description: string | null
  owner_id: string
  role: WorkspaceRole
  member_count: number
  project_count: number
  created_at: string
}

export interface WorkspaceMember {
  user_id: string
  email: string
  display_name: string
  role: WorkspaceRole
  joined_at: string
}

export interface Milestone {
  id: string
  title: string
  target_date: string
  task_count?: number
}

export interface Project {
  id: string
  workspace_id: string
  name: string
  description: string | null
  target_deadline: string | null
  task_count: number
  completed_task_count: number
  milestones?: Milestone[]
  created_at: string
}

export interface Assignee {
  id: string
  display_name: string
}

export interface SubtaskSummary {
  id: string
  title: string
  status: TaskStatus
  priority: TaskPriority
  due_date: string | null
  is_overdue: boolean
  assignees: Assignee[]
}

export interface AttachmentSummary {
  id: string
  filename: string
  content_type: string
  size_bytes: number
  created_at: string
}

export interface Attachment extends AttachmentSummary {
  task_id: string
  uploaded_by: string
}

export interface TaskCardData {
  id: string
  project_id: string
  title: string
  status: TaskStatus
  priority: TaskPriority
  start_date: string
  due_date: string | null
  is_overdue: boolean
  assignees: Assignee[]
  milestone_id: string | null
  milestone_title: string | null
  estimate_hours: number | null
  logged_hours: number
  subtask_count: number
  completed_subtask_count: number
  subtasks: SubtaskSummary[]
  attachment_count: number
  attachments: AttachmentSummary[]
  comment_count: number
  has_blocker: boolean
}

export interface BoardColumnData {
  status: TaskStatus
  title: string
  count: number
  tasks: TaskCardData[]
}

export interface BoardData {
  project_id: string
  generated_at: string
  columns: BoardColumnData[]
}

export interface TaskLink {
  id: string
  title: string
  status: TaskStatus
  priority: TaskPriority
}

export interface TaskDetail {
  id: string
  project_id: string
  milestone_id: string | null
  milestone_title: string | null
  parent_task_id: string | null
  title: string
  description: string | null
  status: TaskStatus
  priority: TaskPriority
  estimate_hours: number | null
  logged_hours: number
  start_date: string | null
  due_date: string | null
  completed_at: string | null
  completed_by: string | null
  is_overdue: boolean
  has_blocker: boolean
  assignees: Assignee[]
  subtasks: SubtaskSummary[]
  prerequisites: TaskLink[]
  dependents: TaskLink[]
  attachments: AttachmentSummary[]
  comment_count: number
  created_by: string
  created_at: string
  updated_at: string
}

export interface Comment {
  id: string
  task_id: string
  author: Assignee
  body: string
  is_blocker: boolean
  mentions: Assignee[]
  created_at: string
}

export interface TimeEntry {
  id: string
  task_id: string
  user: Assignee
  entry_date: string
  hours: number
  note: string | null
  source: TimeEntrySource
  created_at: string
}

export interface TimeEntryPage extends Paginated<TimeEntry> {
  total_hours: number
}

export interface Timer {
  id: string
  task_id: string
  user_id: string
  started_at: string
  stopped_at: string | null
  elapsed_seconds: number
  stopped_previous: boolean
}

export interface TimerStopResponse {
  timer: Timer
  time_entry: TimeEntry
}

export interface Notification {
  id: string
  type: NotificationType
  title: string
  body: string | null
  task_id: string | null
  project_id: string | null
  created_at: string
  read_at: string | null
}

export interface NotificationPage extends Paginated<Notification> {
  unread_count: number
}

export interface UpcomingDeadline {
  task_id: string
  title: string
  due_date: string
  priority: TaskPriority
  status: TaskStatus
  days_until_due: number
}

export interface WorkloadMember {
  user_id: string
  display_name: string
  email: string
  workspace_role: WorkspaceRole
  active_task_count: number
  assigned_estimated_hours: number
  logged_hours: number
  remaining_estimated_hours: number
  weekly_capacity_hours: number
  capacity_ratio: number
  over_capacity: boolean
  upcoming_deadlines: UpcomingDeadline[]
}

export interface WorkloadReport {
  project_id: string
  generated_at: string
  members: WorkloadMember[]
}

export interface VelocityBucket {
  bucket_start: string
  bucket_end: string
  label: string
  completed_count: number
  pending_count: number
}

export interface VelocityMember {
  user_id: string
  display_name: string
  buckets: VelocityBucket[]
  completed_total: number
  pending_total: number
  average_completed_per_bucket: number
}

export interface VelocityReport {
  project_id: string
  period: 'day' | 'week' | 'month'
  from: string
  to: string
  buckets: VelocityBucket[]
  project: {
    completed_total: number
    pending_total: number
    average_completed_per_bucket: number
  }
  members: VelocityMember[]
}

export interface MilestoneProgressEntry {
  milestone_id: string
  title: string
  target_date: string
  task_count: number
  completed_task_count: number
  total_weight: number
  weighted_progress: number
  completion_percent: number
  estimated_hours: number
  logged_hours: number
  is_overdue: boolean
}

export interface MilestoneReport {
  project_id: string
  generated_at: string
  milestones: MilestoneProgressEntry[]
}

export interface StatusReportCompletedRow {
  task_id: string
  title: string
  milestone: string | null
  assignees: string[]
  completed_at: string
  logged_hours: number
}

export interface StatusReportDelayedRow {
  task_id: string
  title: string
  milestone: string | null
  assignees: string[]
  due_date: string
  days_overdue: number
  status: TaskStatus
  priority: TaskPriority
}

export interface StatusReportBlockerRow {
  comment_id: string
  task_id: string
  task_title: string
  author: string
  body: string
  created_at: string
}

export interface StatusReport {
  project_id: string
  project_name: string
  generated_at: string
  window: { since: string; until: string }
  summary: {
    completed_count: number
    delayed_count: number
    blocker_count: number
    total_estimated_hours: number
    total_logged_hours: number
  }
  completed: StatusReportCompletedRow[]
  delayed: StatusReportDelayedRow[]
  blockers: StatusReportBlockerRow[]
}
