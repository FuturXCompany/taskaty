import type { BoardData, TaskCardData, TaskStatus } from '../../api/types'

/** The column a task currently sits in, or null when it is not on the board. */
export function findTaskColumn(board: BoardData, taskId: string): TaskStatus | null {
  const column = board.columns.find((entry) => entry.tasks.some((task) => task.id === taskId))
  return column ? column.status : null
}

/**
 * Moves a card between columns without touching the server. Used for the
 * optimistic move and, with the original status, for the rollback.
 */
export function moveTaskInBoard(board: BoardData, taskId: string, toStatus: TaskStatus): BoardData {
  const source = board.columns.find((column) => column.tasks.some((task) => task.id === taskId))
  if (!source) return board
  const task = source.tasks.find((entry) => entry.id === taskId)
  if (!task) return board

  const moved: TaskCardData = { ...task, status: toStatus }

  const columns = board.columns.map((column) => {
    let tasks = column.tasks
    if (column.status === source.status) tasks = tasks.filter((entry) => entry.id !== taskId)
    if (column.status === toStatus) tasks = [...tasks, moved]
    return { ...column, tasks, count: tasks.length }
  })

  return { ...board, columns }
}

/** Applies the fields the status endpoint returns to the card already on the board. */
export function patchTaskInBoard(
  board: BoardData,
  taskId: string,
  patch: Partial<TaskCardData>,
): BoardData {
  return {
    ...board,
    columns: board.columns.map((column) => ({
      ...column,
      tasks: column.tasks.map((task) => (task.id === taskId ? { ...task, ...patch } : task)),
    })),
  }
}
