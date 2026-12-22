import type { TaskCardData } from '../../api/types'
import { PRIORITY_LABELS, STATUS_LABELS, formatDate, initials } from '../../lib/format'

export type ListSortKey = 'due_date' | 'priority' | 'status'
export type ListSortOrder = 'asc' | 'desc'

export interface ListViewProps {
  tasks: TaskCardData[]
  sort: ListSortKey
  order: ListSortOrder
  onSortChange: (sort: ListSortKey, order: ListSortOrder) => void
  onOpenTask: (taskId: string) => void
}

const SORTABLE: Array<{ key: ListSortKey; label: string }> = [
  { key: 'due_date', label: 'Due date' },
  { key: 'priority', label: 'Priority' },
  { key: 'status', label: 'Status' },
]

export function ListView({ tasks, sort, order, onSortChange, onOpenTask }: ListViewProps) {
  const toggle = (key: ListSortKey) => {
    if (key === sort) onSortChange(key, order === 'asc' ? 'desc' : 'asc')
    else onSortChange(key, 'asc')
  }

  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">Task</th>
            {SORTABLE.map((column) => (
              <th key={column.key} scope="col">
                <button
                  type="button"
                  className={`sort-button${sort === column.key ? ' sort-button--active' : ''}`}
                  onClick={() => toggle(column.key)}
                  aria-label={`Sort by ${column.label.toLowerCase()}`}
                >
                  {column.label}
                  {sort === column.key ? (order === 'asc' ? ' ▲' : ' ▼') : ''}
                </button>
              </th>
            ))}
            <th scope="col">Assignees</th>
          </tr>
        </thead>
        <tbody>
          {tasks.map((task) => (
            <tr key={task.id}>
              <td>
                <button type="button" className="task-card__title" onClick={() => onOpenTask(task.id)}>
                  {task.title}
                </button>
                {task.is_overdue ? <span className="badge badge--overdue">Overdue</span> : null}
                {task.has_blocker ? <span className="badge badge--blocker">Blocker</span> : null}
              </td>
              <td>{task.due_date ? formatDate(task.due_date) : '—'}</td>
              <td>
                <span className={`badge badge--${task.priority}`}>{PRIORITY_LABELS[task.priority]}</span>
              </td>
              <td>{STATUS_LABELS[task.status]}</td>
              <td>
                {task.assignees.length === 0
                  ? '—'
                  : task.assignees.map((assignee) => (
                      <span key={assignee.id} className="avatar" title={assignee.display_name}>
                        {initials(assignee.display_name)}
                      </span>
                    ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
