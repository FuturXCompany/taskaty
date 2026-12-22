import { useState } from 'react'
import { Link } from 'react-router-dom'
import { toApiError } from '../api/client'
import { createWorkspace, listWorkspaces } from '../api/workspaces'
import { Button } from '../components/ui/Button'
import { EmptyState } from '../components/ui/EmptyState'
import { ErrorState } from '../components/ui/ErrorState'
import { TextAreaField, TextField } from '../components/ui/Field'
import { Spinner } from '../components/ui/Spinner'
import { useApi } from '../hooks/useApi'

export function WorkspacesPage() {
  const workspaces = useApi(() => listWorkspaces({ limit: 100 }), [])
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!name.trim()) {
      setError('Give the workspace a name.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await createWorkspace({ name: name.trim(), description: description.trim() || undefined })
      setName('')
      setDescription('')
      workspaces.reload()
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
          <h1 className="page__title">Your workspaces</h1>
          <p className="page__subtitle">Every workspace you belong to, in one place.</p>
        </div>
      </header>

      <div className="stack">
        <section className="panel" aria-label="Create a workspace">
          <div className="panel__header">
            <h2 className="panel__title">Create a workspace</h2>
          </div>
          <form onSubmit={submit}>
            {error ? (
              <p className="form-error" role="alert">
                {error}
              </p>
            ) : null}
            <TextField
              label="Workspace name"
              name="workspace-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
            <TextAreaField
              label="Description"
              name="workspace-description"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
            />
            <Button type="submit" busy={busy}>
              Create workspace
            </Button>
          </form>
        </section>

        <section aria-label="Workspaces">
          {workspaces.loading ? <Spinner label="Loading workspaces" /> : null}
          {workspaces.error ? (
            <ErrorState message={workspaces.error.message} onRetry={workspaces.reload} />
          ) : null}
          {workspaces.data && workspaces.data.items.length === 0 ? (
            <EmptyState
              title="No workspaces yet"
              description="Create your first workspace above to start organising work."
            />
          ) : null}
          {workspaces.data && workspaces.data.items.length > 0 ? (
            <div className="grid">
              {workspaces.data.items.map((workspace) => (
                <article key={workspace.id} className="card">
                  <h3 className="card__title">
                    <Link to={`/workspaces/${workspace.id}`}>{workspace.name}</Link>
                  </h3>
                  {workspace.description ? (
                    <p className="card__meta">{workspace.description}</p>
                  ) : null}
                  <p className="card__meta" style={{ marginTop: 8 }}>
                    {workspace.project_count} projects · {workspace.member_count} members · your role:{' '}
                    {workspace.role}
                  </p>
                </article>
              ))}
            </div>
          ) : null}
        </section>
      </div>
    </main>
  )
}
