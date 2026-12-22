import { useState } from 'react'
import {
  DndContext,
  KeyboardSensor,
  MeasuringStrategy,
  PointerSensor,
  closestCenter,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core'
import type { BoardColumnData, TaskStatus } from '../../api/types'
import { BoardColumn } from './BoardColumn'
import { columnCoordinateGetter } from './columnCoordinateGetter'

export interface BoardProps {
  columns: BoardColumnData[]
  onMoveTask: (taskId: string, toStatus: TaskStatus) => void
  onOpenTask: (taskId: string) => void
  /** False on a narrow viewport, where the card status menu is used instead. */
  dragEnabled?: boolean
}

export function Board({ columns, onMoveTask, onOpenTask, dragEnabled = true }: BoardProps) {
  const [activeId, setActiveId] = useState<string | null>(null)

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: columnCoordinateGetter }),
  )

  const handleDragEnd = (event: DragEndEvent) => {
    setActiveId(null)
    const { active, over } = event
    if (!over) return
    const taskId = String(active.id)
    const toStatus = String(over.id) as TaskStatus
    const fromStatus = active.data.current?.status as TaskStatus | undefined
    if (!fromStatus || fromStatus === toStatus) return
    onMoveTask(taskId, toStatus)
  }

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={closestCenter}
      measuring={{ droppable: { strategy: MeasuringStrategy.Always } }}
      onDragStart={(event) => setActiveId(String(event.active.id))}
      onDragCancel={() => setActiveId(null)}
      onDragEnd={handleDragEnd}
    >
      <div className="board" data-active-task={activeId ?? undefined}>
        {columns.map((column) => (
          <BoardColumn
            key={column.status}
            column={column}
            onOpenTask={onOpenTask}
            onChangeStatus={onMoveTask}
            dragEnabled={dragEnabled}
          />
        ))}
      </div>
    </DndContext>
  )
}
