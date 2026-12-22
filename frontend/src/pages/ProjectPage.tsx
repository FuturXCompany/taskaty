import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { toApiError, type ApiError } from '../api/client'
import { getProject } from '../api/projects'
import { createTask, getBoard, listTasks, updateTaskStatus } from '../api/tasks'
import { listWorkspaceMembers } from '../api/workspaces'
import type { BoardData, TaskCardData, TaskPriority, TaskStatus } from '../api/types'
import { Board } from '../components/board/Board'
import { ListView, type ListSortKey, type ListSortOrder } from '../components/board/ListView'
import { TaskDrawer } from '../components/board/TaskDrawer'
import { TimelineView } from '../components/board/TimelineView'
import { moveTaskInBoard, patchTaskInBoard } from '../components/board/boardState'
import { Button } from '../components/ui/Button'
import { EmptyState } from '../components/ui/EmptyState'
import { ErrorState } from '../components/ui/ErrorState'
import { Modal } from '../components/ui/Modal'
import { SelectField, TextAreaField, TextField } from '../components/ui/Field'
import { Spinner } from '../components/ui/Spinner'
import { useToast } from '../components/ui/Toast'
import { useApi } from '../hooks/useApi'
import { NARROW_VIEWPORT_QUERY, useMediaQuery } from '../hooks/useMediaQuery'
import { usePolling } from '../hooks/usePolling'
import { PRIORITY_LABELS, fromDateInputValue } from '../lib/format'

type ProjectView = 'board' | 'list' | 'timeline'

const PRIORITIES: TaskPriority[] = ['low', 'medium', 'high', 'critical']

const EMPTY_PAGE = { items: [] as TaskCardData[], total: 0, limit: 0, offset: 0 }

export function ProjectPage() {
  const params = useParams<{ projectId: string; taskId?: string }>()
  const projectId = params.projectId ?? ''
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const { showToast } = useToast()
  const narrow = useMediaQuery(NARROW_VIEWPORT_QUERY)

  const rawView = searchParams.get('view')
  const view: ProjectView = rawView === 'list' || rawView === 'timeline' ? rawView : 'board'

  const project = useApi(() => getProject(projectId), [projectId])

  const [board, setBoard] = useState<BoardData | null>(null)
  const [boardLoading, setBoardLoading] = useState(true)
  const [boardError, setBoardError] = useState<ApiError | null>(null)

  const loadBoard = useCallback(async () => {
    try {
      const next = await getBoard(projectId)
      setBoard(next)
      setBoardError(null)
    } catch (cause) {
      setBoardError(toApiError(cause))
    } finally {
      setBoardLoading(false)
    }
  }, [projectId])

  useEffect(() => {
    if (view !== 'board') return
    setBoardLoading(true)
    void loadBoard()
  }, [view, loadBoard])

  usePolling(() => void loadBoard(), view === 'board')

  const [sort, setSort] = useState<ListSortKey>('due_date')
  const [order, setOrder] = useState<ListSortOrder>('asc')

  const tasks = useApi(
    () =>
      view === 'board'
        ? Promise.resolve(EMPTY_PAGE)
        : listTasks(projectId, {
            view: view === 'timeline' ? 'timeline' : 'list',
            sort,
            order,
            limit: 200,
          }),
    [projectId, view, sort, order],
  )

  const setView = (next: ProjectView) => {
    const nextParams = new URLSearchParams(searchParams)
    if (next === 'board') nextParams.delete('view')
    else nextParams.set('view', next)
    setSearchParams(nextParams, { replace: true })
  }

  const openTask = (taskId: string) => navigate(`/projects/${projectId}/tasks/${taskId}`)

  const closeTask = () => {
    navigate(`/projects/${projectId}${view === 'board' ? '' : `?view=${view}`}`)
  }

  const handleMoveTask = useCallback(
    async (taskId: string, toStatus: TaskStatus) => {
      const current = board
      if (!current) return
      const source = current.columns.find((column) => column.tasks.some((task) => task.id === taskId))
      if (!source || source.status === toStatus) return
      const fromStatus = source.status

      setBoard(moveTaskInBoard(current, taskId, toStatus))

      try {
        const updated = await updateTaskStatus(taskId, toStatus)
        setBoard((previous) =>
          previous
            ? patchTaskInBoard(previous, taskId, {
                status: updated.status,
                is_overdue: updated.is_overdue,
                logged_hours: updated.logged_hours,
                has_blocker: updated.has_blocker,
              })
            : previous,
        )
      } catch (cause) {
        const apiError = toApiError(cause)
        setBoard((previous) => (previous ? moveTaskInBoard(previous, taskId, fromStatus) : previous))
        showToast(apiError.message, 'error')
      }
    },
    [board, showToast],
  )

  const [newTaskOpen, setNewTaskOpen] = useState(false)

  return (
    <main className="page">
      <header className="page__header">
        <div>
          <h1 className="page__title">{project.data?.name ?? 'Project'}</h1>
          {project.data?.description ? (
            <p className="page__subtitle">{project.data.description}</p>
          ) : null}
        </div>
        <div className="row">
          <Link to={`/projects/${projectId}/analytics`}>Analytics</Link>
          <Button variant="secondary" size="sm" onClick={() => setNewTaskOpen(true)}>
            New task
          </Button>
        </div>
      </header>

      <nav className="row" aria-label="Project views" style={{ marginBottom: 16 }}>
        {(['board', 'list', 'timeline'] as ProjectView[]).map((option) => (
          <Button
            key={option}
            size="sm"
            variant={view === option ? 'primary' : 'secondary'}
            onClick={() => setView(option)}
            aria-pressed={view === option}
          >
            {option === 'board' ? 'Board' : option === 'list' ? 'List' : 'Timeline'}
          </Button>
        ))}
      </nav>

      {view === 'board' ? (
        <section aria-label="Kanban board">
          {boardLoading ? <Spinner label="Loading board" /> : null}
          {boardError ? <ErrorState message={boardError.message} onRetry={() => void loadBoard()} /> : null}
          {board ? (
            <Board
              columns={board.columns}
              onMoveTask={(taskId, status) => void handleMoveTask(taskId, status)}
              onOpenTask={openTask}
              dragEnabled={!narrow}
            />
          ) : null}
        </section>
      ) : null}

      {view === 'list' ? (
        <section aria-label="Task list">
          {tasks.loading ? <Spinner label="Loading tasks" /> : null}
          {tasks.error ? <ErrorState message={tasks.error.message} onRetry={tasks.reload} /> : null}
          {tasks.data && tasks.data.items.length === 0 ? (
            <EmptyState title="No tasks yet" description="Create a task to get the project moving." />
          ) : null}
          {tasks.data && tasks.data.items.length > 0 ? (
            <ListView
              tasks={tasks.data.items}
              sort={sort}
              order={order}
              onSortChange={(nextSort, nextOrder) => {
                setSort(nextSort)
                setOrder(nextOrder)
              }}
              onOpenTask={openTask}
            />
          ) : null}
        </section>
      ) : null}

      {view === 'timeline' ? (
        <section aria-label="Task timeline">
          {tasks.loading ? <Spinner label="Loading timeline" /> : null}
          {tasks.error ? <ErrorState message={tasks.error.message} onRetry={tasks.reload} /> : null}
          {tasks.data && tasks.data.items.length === 0 ? (
            <EmptyState title="No tasks to place on the timeline" />
          ) : null}
          {tasks.data && tasks.data.items.length > 0 ? (
            <TimelineView tasks={tasks.data.items} onOpenTask={openTask} />
          ) : null}
        </section>
      ) : null}

      {params.taskId ? (
        <TaskDrawer
          taskId={params.taskId}
          onClose={closeTask}
          onChanged={() => {
            if (view === 'board') void loadBoard()
            else tasks.refresh()
          }}
        />
      ) : null}

      <NewTaskModal
        open={newTaskOpen}
        projectId={projectId}
        workspaceId={project.data?.workspace_id ?? ''}
        onClose={() => setNewTaskOpen(false)}
        onCreated={() => {
          setNewTaskOpen(false)
          if (view === 'board') void loadBoard()
          else tasks.reload()
        }}
      />
    </main>
  )
}

interface NewTaskModalProps {
  open: boolean
  projectId: string
  workspaceId: string
  onClose: () => void
  onCreated: () => void
}

function NewTaskModal({ open, projectId, workspaceId, onClose, onCreated }: NewTaskModalProps) {
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [priority, setPriority] = useState<TaskPriority>('medium')
  const [estimate, setEstimate] = useState('')
  const [dueDate, setDueDate] = useState('')
  const [assignees, setAssignees] = useState<string[]>([])
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const members = useApi(
    () =>
      open && workspaceId
        ? listWorkspaceMembers(workspaceId, { limit: 100 })
        : Promise.resolve({ items: [], total: 0, limit: 0, offset: 0 }),
    [open, workspaceId],
  )

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!title.trim()) {
      setError('Give the task a title.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await createTask(projectId, {
        title: title.trim(),
        description: description.trim() || undefined,
        priority,
        estimate_hours: estimate ? Number(estimate) : undefined,
        due_date: dueDate ? fromDateInputValue(dueDate) : undefined,
        assignee_ids: assignees,
      })
      setTitle('')
      setDescription('')
      setPriority('medium')
      setEstimate('')
      setDueDate('')
      setAssignees([])
      onCreated()
    } catch (cause) {
      setError(toApiError(cause).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title="New task" open={open} onClose={onClose}>
      <form onSubmit={submit}>
        {error ? (
          <p className="form-error" role="alert">
            {error}
          </p>
        ) : null}
        <TextField
          label="Title"
          name="task-title"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
        />
        <TextAreaField
          label="Description"
          name="task-description"
          value={description}
          onChange={(event) => setDescription(event.target.value)}
        />
        <SelectField
          label="Priority"
          name="task-priority"
          value={priority}
          onChange={(event) => setPriority(event.target.value as TaskPriority)}
        >
          {PRIORITIES.map((option) => (
            <option key={option} value={option}>
              {PRIORITY_LABELS[option]}
            </option>
          ))}
        </SelectField>
        <TextField
          label="Estimate (hours)"
          name="task-estimate"
          type="number"
          min="0"
          step="0.25"
          value={estimate}
          onChange={(event) => setEstimate(event.target.value)}
        />
        <TextField
          label="Due date"
          name="task-due-date"
          type="date"
          value={dueDate}
          onChange={(event) => setDueDate(event.target.value)}
        />
        {members.data && members.data.items.length > 0 ? (
          <fieldset className="field">
            <legend className="field__label">Assignees</legend>
            {members.data.items.map((member) => (
              <label key={member.user_id} className="row">
                <input
                  type="checkbox"
                  checked={assignees.includes(member.user_id)}
                  onChange={(event) =>
                    setAssignees((current) =>
                      event.target.checked
                        ? [...current, member.user_id]
                        : current.filter((id) => id !== member.user_id),
                    )
                  }
                />
                <span>{member.display_name}</span>
              </label>
            ))}
          </fieldset>
        ) : null}
        <div className="row">
          <Button type="submit" busy={busy}>
            Create task
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Modal>
  )
}
