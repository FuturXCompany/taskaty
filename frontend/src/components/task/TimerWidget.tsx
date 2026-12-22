import { useState } from 'react'
import { toApiError } from '../../api/client'
import { startTimer, stopTimer } from '../../api/timeEntries'
import type { Timer } from '../../api/types'
import { formatDuration } from '../../lib/format'
import { Button } from '../ui/Button'

export interface TimerWidgetProps {
  taskId: string
  timer: Timer | null
  onChanged: () => void
  onError: (message: string) => void
}

export function TimerWidget({ taskId, timer, onChanged, onError }: TimerWidgetProps) {
  const [busy, setBusy] = useState(false)
  const running = timer !== null && timer.stopped_at === null && timer.task_id === taskId

  const handleStart = async () => {
    setBusy(true)
    try {
      await startTimer(taskId)
      onChanged()
    } catch (cause) {
      onError(toApiError(cause).message)
    } finally {
      setBusy(false)
    }
  }

  const handleStop = async () => {
    setBusy(true)
    try {
      await stopTimer(taskId)
      onChanged()
    } catch (cause) {
      onError(toApiError(cause).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="row row--between">
      <div>
        <p className="section-title">Timer</p>
        {running && timer ? (
          <p className="card__meta">Running · {formatDuration(timer.elapsed_seconds)}</p>
        ) : (
          <p className="card__meta">No timer running on this task.</p>
        )}
      </div>
      {running ? (
        <Button variant="danger" size="sm" busy={busy} onClick={handleStop}>
          Stop timer
        </Button>
      ) : (
        <Button variant="secondary" size="sm" busy={busy} onClick={handleStart}>
          Start timer
        </Button>
      )}
    </div>
  )
}
