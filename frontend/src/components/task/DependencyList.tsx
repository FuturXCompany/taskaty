import type { TaskLink } from '../../api/types'
import { STATUS_LABELS } from '../../lib/format'

export interface DependencyListProps {
  prerequisites: TaskLink[]
  dependents: TaskLink[]
}

export function DependencyList({ prerequisites, dependents }: DependencyListProps) {
  return (
    <div className="stack stack--tight">
      <div>
        <p className="section-title">Depends on</p>
        {prerequisites.length === 0 ? (
          <p className="card__meta">No prerequisites.</p>
        ) : (
          <ul className="list-plain">
            {prerequisites.map((task) => (
              <li key={task.id}>
                {task.title} <span className="badge">{STATUS_LABELS[task.status]}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div>
        <p className="section-title">Blocks</p>
        {dependents.length === 0 ? (
          <p className="card__meta">Nothing depends on this task.</p>
        ) : (
          <ul className="list-plain">
            {dependents.map((task) => (
              <li key={task.id}>
                {task.title} <span className="badge">{STATUS_LABELS[task.status]}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
