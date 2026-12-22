import { useDroppable } from '@dnd-kit/core'
import type { BoardColumnData, TaskStatus } from '../../api/types'
import { TaskCard } from './TaskCard'

export interface BoardColumnProps {
  column: BoardColumnData
  onOpenTask: (taskId: string) => void
  onChangeStatus?: (taskId: string, status: TaskStatus) => void
  dragEnabled: boolean
}

export function BoardColumn({ column, onOpenTask, onChangeStatus, dragEnabled }: BoardColumnProps) {
  const { setNodeRef, isOver } = useDroppable({ id: column.status })

  return (
    <section
      ref={setNodeRef}
      data-column-status={column.status}
      className={`board-column${isOver ? ' board-column--over' : ''}`}
      aria-label={column.title}
    >
      <header className="board-column__header">
        <h3>{column.title}</h3>
        <span className="board-column__count">{column.count}</span>
      </header>
      <div className="board-column__cards">
        {column.tasks.length === 0 ? (
          <p className="board-column__empty">No tasks</p>
        ) : (
          column.tasks.map((task) => (
            <DraggableTaskCard
              key={task.id}
              task={task}
              onOpenTask={onOpenTask}
              onChangeStatus={onChangeStatus}
              dragEnabled={dragEnabled}
            />
          ))
        )}
      </div>
    </section>
  )
}

import { useDraggable } from '@dnd-kit/core'
import type { TaskCardData } from '../../api/types'

interface DraggableTaskCardProps {
  task: TaskCardData
  onOpenTask: (taskId: string) => void
  onChangeStatus?: (taskId: string, status: TaskStatus) => void
  dragEnabled: boolean
}

function DraggableTaskCard({
  task,
  onOpenTask,
  onChangeStatus,
  dragEnabled,
}: DraggableTaskCardProps) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: task.id,
    data: { status: task.status },
    disabled: !dragEnabled,
  })

  const style = transform
    ? { transform: `translate3d(${transform.x}px, ${transform.y}px, 0)` }
    : undefined

  return (
    <div
      ref={setNodeRef}
      style={style}
      data-task-id={task.id}
      className={isDragging ? 'task-card-wrapper task-card--dragging' : 'task-card-wrapper'}
    >
      <TaskCard
        task={task}
        onOpen={onOpenTask}
        onChangeStatus={onChangeStatus}
        dragHandle={dragEnabled ? { attributes, listeners } : undefined}
      />
    </div>
  )
}
