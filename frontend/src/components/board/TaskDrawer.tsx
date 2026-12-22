import { useState } from 'react'
import { useApi } from '../../hooks/useApi'
import { toApiError } from '../../api/client'
import { listComments } from '../../api/comments'
import { approveTask, getTask } from '../../api/tasks'
import { createTimeEntry, getActiveTimer, listTimeEntries } from '../../api/timeEntries'
import type { Comment, TaskDetail } from '../../api/types'
import { PRIORITY_LABELS, STATUS_LABELS, formatDate, formatHours } from '../../lib/format'
import { AttachmentList } from '../task/AttachmentList'
import { CommentThread } from '../task/CommentThread'
import { DependencyList } from '../task/DependencyList'
import { SubtaskList } from '../task/SubtaskList'
import { TimeEntryList } from '../task/TimeEntryList'
import { TimerWidget } from '../task/TimerWidget'
import { Button } from '../ui/Button'
import { EmptyState } from '../ui/EmptyState'
import { ErrorState } from '../ui/ErrorState'
import { TextField } from '../ui/Field'
import { Spinner } from '../ui/Spinner'

export interface TaskDrawerProps {
  taskId: string
  onClose: () => void
  onChanged: () => void
}

export function TaskDrawer({ taskId, onClose, onChanged }: TaskDrawerProps) {
  const task = useApi(() => getTask(taskId), [taskId])
  const comments = useApi(() => listComments(taskId, { limit: 100 }), [taskId])
  const entries = useApi(() => listTimeEntries(taskId, { limit: 100 }), [taskId])
  const activeTimer = useApi(() => getActiveTimer(), [taskId])

  const [actionError, setActionError] = useState<string | null>(null)
  const [approving, setApproving] = useState(false)
  const [hours, setHours] = useState('')
  const [hoursError, setHoursError] = useState<string | undefined>(undefined)
  const [logging, setLogging] = useState(false)

  const reloadAll = () => {
    task.reload()
    entries.reload()
    activeTimer.reload()
    onChanged()
  }

  const handleApprove = async () => {
    setApproving(true)
    setActionError(null)
    try {
      await approveTask(taskId)
      reloadAll()
    } catch (cause) {
      setActionError(toApiError(cause).message)
    } finally {
      setApproving(false)
    }
  }

  const handleLogTime = async (event: React.FormEvent) => {
    event.preventDefault()
    const value = Number(hours)
    if (!Number.isFinite(value) || value <= 0) {
      setHoursError('Enter a number of hours greater than zero.')
      return
    }
    setHoursError(undefined)
    setLogging(true)
    try {
      await createTimeEntry(taskId, { hours: value })
      setHours('')
      reloadAll()
    } catch (cause) {
      setHoursError(toApiError(cause).message)
    } finally {
      setLogging(false)
    }
  }

  const handleCommentCreated = (comment: Comment) => {
    comments.reload()
    task.reload()
    onChanged()
    void comment
  }

  return (
    <div className="drawer-backdrop" role="presentation" onClick={onClose}>
      <aside
        className="drawer"
        role="dialog"
        aria-modal="true"
        aria-label="Task details"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="drawer__header">
          <h2 className="drawer__title">{task.data?.title ?? 'Task'}</h2>
          <Button variant="ghost" size="sm" onClick={onClose} aria-label="Close task details">
            Close
          </Button>
        </header>

        {task.loading ? <Spinner label="Loading task" /> : null}
        {task.error ? <ErrorState message={task.error.message} onRetry={task.reload} /> : null}

        {task.data ? (
          <TaskBody
            task={task.data}
            approving={approving}
            actionError={actionError}
            onApprove={handleApprove}
          />
        ) : null}

        {task.data ? (
          <>
            <section>
              <p className="section-title">Subtasks</p>
              <SubtaskList subtasks={task.data.subtasks} />
            </section>

            <section>
              <p className="section-title">Dependencies</p>
              <DependencyList
                prerequisites={task.data.prerequisites}
                dependents={task.data.dependents}
              />
            </section>

            <section>
              <p className="section-title">Attachments</p>
              <AttachmentList attachments={task.data.attachments} />
            </section>

            <section>
              <TimerWidget
                taskId={taskId}
                timer={activeTimer.data?.timer ?? null}
                onChanged={reloadAll}
                onError={setActionError}
              />
              <form onSubmit={handleLogTime} style={{ marginTop: 12 }}>
                <TextField
                  label="Log hours"
                  name="hours"
                  type="number"
                  min="0.01"
                  step="0.25"
                  value={hours}
                  error={hoursError}
                  onChange={(event) => setHours(event.target.value)}
                />
                <Button type="submit" variant="secondary" size="sm" busy={logging}>
                  Log time
                </Button>
              </form>
            </section>

            <section>
              <p className="section-title">Time entries</p>
              {entries.loading ? <Spinner label="Loading time entries" /> : null}
              {entries.error ? (
                <ErrorState message={entries.error.message} onRetry={entries.reload} />
              ) : null}
              {entries.data ? (
                <TimeEntryList
                  entries={entries.data.items}
                  totalHours={entries.data.total_hours}
                />
              ) : null}
            </section>

            <section>
              <p className="section-title">Comments</p>
              {comments.loading ? <Spinner label="Loading comments" /> : null}
              {comments.error ? (
                <ErrorState message={comments.error.message} onRetry={comments.reload} />
              ) : null}
              {comments.data ? (
                <CommentThread
                  taskId={taskId}
                  comments={comments.data.items}
                  onCreated={handleCommentCreated}
                />
              ) : null}
            </section>
          </>
        ) : null}
      </aside>
    </div>
  )
}

interface TaskBodyProps {
  task: TaskDetail
  approving: boolean
  actionError: string | null
  onApprove: () => void
}

function TaskBody({ task, approving, actionError, onApprove }: TaskBodyProps) {
  return (
    <section className="stack stack--tight">
      <div className="row">
        <span className="badge">{STATUS_LABELS[task.status]}</span>
        <span className={`badge badge--${task.priority}`}>{PRIORITY_LABELS[task.priority]}</span>
        {task.is_overdue ? <span className="badge badge--overdue">Overdue</span> : null}
        {task.has_blocker ? <span className="badge badge--blocker">Blocker</span> : null}
      </div>

      <p className="card__meta">
        {task.due_date ? `Due ${formatDate(task.due_date)}` : 'No due date'} ·{' '}
        {task.estimate_hours !== null ? `Estimate ${formatHours(task.estimate_hours)}` : 'No estimate'} ·{' '}
        Logged {formatHours(task.logged_hours)}
      </p>

      {task.assignees.length > 0 ? (
        <p className="card__meta">
          Assigned to {task.assignees.map((assignee) => assignee.display_name).join(', ')}
        </p>
      ) : (
        <p className="card__meta">Nobody is assigned yet.</p>
      )}

      <div>
        <p className="section-title">Description</p>
        {task.description ? (
          <p className="comment__body">{task.description}</p>
        ) : (
          <EmptyState title="No description" description="This task has no description yet." />
        )}
      </div>

      {actionError ? (
        <p className="form-error" role="alert">
          {actionError}
        </p>
      ) : null}

      {task.status === 'under_review' ? (
        <div className="row">
          <Button busy={approving} onClick={onApprove}>
            Approve status
          </Button>
        </div>
      ) : null}
    </section>
  )
}
