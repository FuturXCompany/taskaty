import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { toApiError } from '../api/client'
import {
  createWorkspaceProject,
  getWorkspace,
  listWorkspaceProjects,
} from '../api/workspaces'
import { MembersPanel } from '../components/workspace/MembersPanel'
import { ProjectMilestones } from '../components/workspace/ProjectMilestones'
import { Button } from '../components/ui/Button'
import { EmptyState } from '../components/ui/EmptyState'
import { ErrorState } from '../components/ui/ErrorState'
import { TextAreaField, TextField } from '../components/ui/Field'
import { RoleGate } from '../components/ui/RoleGate'
import { Spinner } from '../components/ui/Spinner'
import { useApi } from '../hooks/useApi'
import { formatDate, fromDateInputValue } from '../lib/format'

export function WorkspacePage() {
  const { workspaceId = '' } = useParams<{ workspaceId: string }>()
  const workspace = useApi(() => getWorkspace(workspaceId), [workspaceId])
  const projects = useApi(() => listWorkspaceProjects(workspaceId, { limit: 100 }), [workspaceId])

  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [deadline, setDeadline] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const role = workspace.data?.role ?? 'member'
  const canManage = role === 'owner' || role === 'manager'

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!name.trim()) {
      setError('Give the project a name.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await createWorkspaceProject(workspaceId, {
        name: name.trim(),
        description: description.trim() || undefined,
        target_deadline: deadline ? fromDateInputValue(deadline) : undefined,
      })
      setName('')
      setDescription('')
      setDeadline('')
      projects.reload()
    } catch (cause) {
      setError(toApiError(cause).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="page">
      <header className="page__header">
        <div>
          <h1 className="page__title">{workspace.data?.name ?? 'Workspace'}</h1>
          {workspace.data?.description ? (
            <p className="page__subtitle">{workspace.data.description}</p>
          ) : null}
        </div>
        <span className="badge">{role}</span>
      </header>

      {workspace.loading ? <Spinner label="Loading workspace" /> : null}
      {workspace.error ? <ErrorState message={workspace.error.message} onRetry={workspace.reload} /> : null}

      <div className="stack">
        <section aria-label="Projects">
          <div className="panel__header">
            <h2 className="panel__title">Projects</h2>
          </div>

          {projects.loading ? <Spinner label="Loading projects" /> : null}
          {projects.error ? (
            <ErrorState message={projects.error.message} onRetry={projects.reload} />
          ) : null}
          {projects.data && projects.data.items.length === 0 ? (
            <EmptyState title="No projects yet" description="Create a project to start planning work." />
          ) : null}

          {projects.data && projects.data.items.length > 0 ? (
            <div className="stack">
              {projects.data.items.map((project) => (
                <article key={project.id} className="card">
                  <div className="row row--between">
                    <h3 className="card__title">
                      <Link to={`/projects/${project.id}`}>{project.name}</Link>
                    </h3>
                    <span className="card__meta">
                      {project.target_deadline
                        ? `Target ${formatDate(project.target_deadline)}`
                        : 'No target deadline'}
                    </span>
                  </div>
                  {project.description ? (
                    <p className="card__meta">{project.description}</p>
                  ) : null}
                  <p className="card__meta" style={{ marginTop: 6 }}>
                    {`${project.completed_task_count}/${project.task_count} tasks completed`}
                  </p>
                  <div style={{ marginTop: 12 }}>
                    <p className="section-title">Milestones</p>
                    <ProjectMilestones projectId={project.id} canManage={canManage} />
                  </div>
                </article>
              ))}
            </div>
          ) : null}

          <RoleGate role={role} min="manager">
            <section className="panel" style={{ marginTop: 16 }} aria-label="Create a project">
              <div className="panel__header">
                <h2 className="panel__title">Create a project</h2>
              </div>
              <form onSubmit={submit}>
                {error ? (
                  <p className="form-error" role="alert">
                    {error}
                  </p>
                ) : null}
                <TextField
                  label="Project name"
                  name="project-name"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                />
                <TextAreaField
                  label="Description"
                  name="project-description"
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                />
                <TextField
                  label="Target deadline"
                  name="project-deadline"
                  type="date"
                  value={deadline}
                  onChange={(event) => setDeadline(event.target.value)}
                />
                <Button type="submit" busy={busy}>
                  Create project
                </Button>
              </form>
            </section>
          </RoleGate>
        </section>

        <MembersPanel workspaceId={workspaceId} role={role} />
      </div>
    </main>
  )
}
