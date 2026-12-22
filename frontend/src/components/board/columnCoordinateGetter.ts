import type { KeyboardCoordinateGetter } from '@dnd-kit/core'

/**
 * Keyboard drag helper: the left and right arrow keys jump the dragged card to
 * the centre of the neighbouring column instead of nudging it by a few pixels,
 * so a card can be moved across the whole board from the keyboard.
 */
export const columnCoordinateGetter = ((event: KeyboardEvent, args: any) => {
  const code = event.code
  if (code !== 'ArrowRight' && code !== 'ArrowLeft') return undefined

  const context = args?.context
  const currentCoordinates = args?.currentCoordinates
  if (!context || !currentCoordinates) return undefined

  const droppableContainers = context.droppableContainers
  const droppableRects = context.droppableRects
  if (!droppableContainers || !droppableRects) return undefined

  const enabled =
    typeof droppableContainers.getEnabled === 'function'
      ? droppableContainers.getEnabled()
      : Array.from(droppableContainers.values())

  const columns = enabled
    .map((container: any) => ({ id: container.id, rect: droppableRects.get(container.id) }))
    .filter((entry: any) => Boolean(entry.rect))
    .sort((a: any, b: any) => a.rect.left - b.rect.left)

  if (columns.length === 0) return undefined

  event.preventDefault()

  const activeWidth: number = context.activeNodeRect?.width ?? 0
  const activeHeight: number = context.activeNodeRect?.height ?? 0
  const centerX = currentCoordinates.x + activeWidth / 2

  let currentIndex = 0
  let bestDistance = Number.POSITIVE_INFINITY
  columns.forEach((column: any, index: number) => {
    const columnCenter = column.rect.left + column.rect.width / 2
    const distance = Math.abs(columnCenter - centerX)
    if (distance < bestDistance) {
      bestDistance = distance
      currentIndex = index
    }
  })

  const step = code === 'ArrowRight' ? 1 : -1
  const nextIndex = Math.min(columns.length - 1, Math.max(0, currentIndex + step))
  const target = columns[nextIndex].rect

  return {
    x: target.left + target.width / 2 - activeWidth / 2,
    y: target.top + target.height / 2 - activeHeight / 2,
  }
}) as KeyboardCoordinateGetter
