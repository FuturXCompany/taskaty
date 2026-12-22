import type { SubtaskSummary } from '../../api/types'
import { PRIORITY_LABELS, STATUS_LABELS, formatDate } from '../../lib/format'

export function SubtaskList({ subtasks }: { subtasks: SubtaskSummary[] }) {
  if (subtasks.length === 0) return <p className="card__meta">No subtasks yet.</p>
  return (
    <ul className="list-plain">
      {subtasks.map((subtask) => (
        <li key={subtask.id}>
          <span>{subtask.title}</span>{' '}
          <span className="badge">{STATUS_LABELS[subtask.status]}</span>{' '}
          <span className={`badge badge--${subtask.priority}`}>
            {PRIORITY_LABELS[subtask.priority]}
          </span>
          {subtask.due_date ? <span className="card__meta"> · {formatDate(subtask.due_date)}</span> : null}
          {subtask.is_overdue ? <span className="badge badge--overdue">Overdue</span> : null}
        </li>
      ))}
    </ul>
  )
}
