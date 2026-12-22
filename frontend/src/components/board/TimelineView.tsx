import type { TaskCardData } from '../../api/types'
import { formatDate } from '../../lib/format'

const DAY_MS = 24 * 60 * 60 * 1000

export interface TimelineViewProps {
  tasks: TaskCardData[]
  onOpenTask: (taskId: string) => void
}

function dayStart(value: string): number {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 0
  return Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate())
}

export function TimelineView({ tasks, onOpenTask }: TimelineViewProps) {
  if (tasks.length === 0) return null

  const starts = tasks.map((task) => dayStart(task.start_date))
  const ends = tasks.map((task) => dayStart(task.due_date ?? task.start_date))
  const min = Math.min(...starts)
  const max = Math.max(...ends, min)
  const totalDays = Math.max(1, Math.round((max - min) / DAY_MS) + 1)

  const tickCount = Math.min(5, totalDays)
  const ticks = Array.from({ length: tickCount }, (_, index) => {
    const offset = Math.round((index * (totalDays - 1)) / Math.max(1, tickCount - 1))
    return formatDate(new Date(min + offset * DAY_MS).toISOString())
  })

  return (
    <div className="timeline">
      <div className="timeline__grid">
        <div className="timeline__axis">
          <div className="timeline__axis-label">Task</div>
          <div className="timeline__ticks">
            {ticks.map((tick, index) => (
              <span key={`${tick}-${index}`}>{tick}</span>
            ))}
          </div>
        </div>
        {tasks.map((task) => {
          const start = dayStart(task.start_date)
          const end = dayStart(task.due_date ?? task.start_date)
          const offset = Math.round((start - min) / DAY_MS)
          const span = Math.max(1, Math.round((end - start) / DAY_MS) + 1)
          const left = (offset / totalDays) * 100
          const width = Math.max(2, (span / totalDays) * 100)
          const barClass = [
            'timeline__bar',
            task.status === 'completed' ? 'timeline__bar--completed' : '',
            task.is_overdue ? 'timeline__bar--overdue' : '',
          ]
            .filter(Boolean)
            .join(' ')
          return (
            <div className="timeline__row" key={task.id}>
              <div className="timeline__label" title={task.title}>
                {task.title}
              </div>
              <div className="timeline__track">
                <button
                  type="button"
                  className={barClass}
                  style={{ left: `${left}%`, width: `${width}%` }}
                  onClick={() => onOpenTask(task.id)}
                  aria-label={`${task.title}, ${formatDate(task.start_date)} to ${formatDate(
                    task.due_date ?? task.start_date,
                  )}`}
                >
                  {task.title}
                </button>
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
