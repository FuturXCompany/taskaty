import type { TaskCardData, TaskStatus } from '../../api/types'
import { PRIORITY_LABELS, STATUS_LABELS, formatDate, initials } from '../../lib/format'

const STATUS_ORDER: TaskStatus[] = ['todo', 'in_progress', 'under_review', 'completed']

export interface TaskCardProps {
  task: TaskCardData
  onOpen: (taskId: string) => void
  onChangeStatus?: (taskId: string, status: TaskStatus) => void
  /** Drag handle props from @dnd-kit; omitted when dragging is unavailable. */
  dragHandle?: { attributes: any; listeners: any }
}

export function TaskCard({ task, onOpen, onChangeStatus, dragHandle }: TaskCardProps) {
  return (
    <article className="task-card" aria-label={task.title}>
      <div className="task-card__header">
        <button type="button" className="task-card__title" onClick={() => onOpen(task.id)}>
          {task.title}
        </button>
        {dragHandle ? (
          <button
            type="button"
            {...dragHandle.attributes}
            {...dragHandle.listeners}
            className="task-card__handle"
            aria-label={`Move ${task.title}`}
            title="Drag to another column"
          >
            ⠿
          </button>
        ) : null}
      </div>

      <div className="task-card__meta">
        <span className={`badge badge--${task.priority}`}>{PRIORITY_LABELS[task.priority]}</span>
        {task.due_date ? <span>Due {formatDate(task.due_date)}</span> : <span>No due date</span>}
        {task.is_overdue ? <span className="badge badge--overdue">Overdue</span> : null}
        {task.has_blocker ? <span className="badge badge--blocker">Blocker</span> : null}
      </div>

      {task.assignees.length > 0 ? (
        <div className="task-card__assignees">
          {task.assignees.map((assignee) => (
            <span key={assignee.id} className="avatar" title={assignee.display_name}>
              {initials(assignee.display_name)}
            </span>
          ))}
        </div>
      ) : null}

      {task.subtask_count > 0 ? (
        <p className="task-card__meta">
          {task.completed_subtask_count}/{task.subtask_count} subtasks
        </p>
      ) : null}

      {onChangeStatus ? (
        <select
          className="task-card__status"
          aria-label={`Status for ${task.title}`}
          value={task.status}
          onClick={(event) => event.stopPropagation()}
          onChange={(event) => onChangeStatus(task.id, event.target.value as TaskStatus)}
        >
          {STATUS_ORDER.map((status) => (
            <option key={status} value={status}>
              {STATUS_LABELS[status]}
            </option>
          ))}
        </select>
      ) : null}
    </article>
  )
}
