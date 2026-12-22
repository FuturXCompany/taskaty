import { useState, type FormEvent } from 'react'
import { toApiError } from '../../api/client'
import { createMilestone, getProject } from '../../api/projects'
import { useApi } from '../../hooks/useApi'
import { formatDate, fromDateInputValue } from '../../lib/format'
import { Button } from '../ui/Button'
import { ErrorState } from '../ui/ErrorState'
import { TextField } from '../ui/Field'
import { Spinner } from '../ui/Spinner'

export interface ProjectMilestonesProps {
  projectId: string
  canManage: boolean
}

/** Milestones of one project, with the add-milestone form for owner/manager roles. */
export function ProjectMilestones({ projectId, canManage }: ProjectMilestonesProps) {
  const project = useApi(() => getProject(projectId), [projectId])
  const [title, setTitle] = useState('')
  const [targetDate, setTargetDate] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!title.trim()) {
      setError('Give the milestone a title.')
      return
    }
    if (!targetDate) {
      setError('Pick a target date for the milestone.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await createMilestone(projectId, {
        title: title.trim(),
        target_date: fromDateInputValue(targetDate),
      })
      setTitle('')
      setTargetDate('')
      project.reload()
    } catch (cause) {
      setError(toApiError(cause).message)
    } finally {
      setBusy(false)
    }
  }

  if (project.loading) return <Spinner label="Loading milestones" />
  if (project.error) return <ErrorState message={project.error.message} onRetry={project.reload} />

  const milestones = project.data?.milestones ?? []

  return (
    <div className="stack stack--tight">
      {milestones.length === 0 ? (
        <p className="card__meta">No milestones yet.</p>
      ) : (
        <ul className="list-plain">
          {milestones.map((milestone) => (
            <li key={milestone.id}>
              <strong>{milestone.title}</strong>{' '}
              <span className="card__meta">{`target ${formatDate(milestone.target_date)}`}</span>
            </li>
          ))}
        </ul>
      )}

      {canManage ? (
        <form onSubmit={submit} className="stack stack--tight">
          {error ? (
            <p className="form-error" role="alert">
              {error}
            </p>
          ) : null}
          <TextField
            label="Milestone title"
            name={`milestone-title-${projectId}`}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
          />
          <TextField
            label="Target date"
            name={`milestone-date-${projectId}`}
            type="date"
            value={targetDate}
            onChange={(event) => setTargetDate(event.target.value)}
          />
          <div className="row">
            <Button type="submit" variant="secondary" size="sm" busy={busy}>
              Add milestone
            </Button>
          </div>
        </form>
      ) : null}
    </div>
  )
}
