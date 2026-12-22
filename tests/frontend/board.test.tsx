import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import type { BoardData, Project, TaskCardData, TaskDetail } from '../../frontend/src/api/types'
import { ToastProvider } from '../../frontend/src/components/ui/Toast'
import { ProjectPage } from '../../frontend/src/pages/ProjectPage'
import { errorResponse, jsonResponse, mockFetch } from './helpers'

const COLUMN_ORDER = ['todo', 'in_progress', 'under_review', 'completed']
const COLUMN_WIDTH = 300
const COLUMN_HEIGHT = 600

function rect(left: number, top: number, width: number, height: number): DOMRect {
  return {
    left,
    top,
    width,
    height,
    right: left + width,
    bottom: top + height,
    x: left,
    y: top,
    toJSON: () => ({}),
  } as DOMRect
}

// jsdom reports a zero-sized box for every element, which makes collision
// detection meaningless. Give the columns and cards a real layout so the drag
// resolves to the column the card was moved onto.
beforeEach(() => {
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    const column = this.getAttribute('data-column-status')
    if (column) {
      const index = COLUMN_ORDER.indexOf(column)
      return rect(index * COLUMN_WIDTH, 0, COLUMN_WIDTH, COLUMN_HEIGHT)
    }
    if (this.getAttribute('data-task-id')) {
      return rect(0, 0, 260, 80)
    }
    return rect(0, 0, 0, 0)
  })

  // jsdom has no layout, so the document always looks scrollable. The keyboard
  // sensor would then scroll the page on an arrow key instead of moving the
  // card, so report no scrolling element and let the arrow keys reach the
  // column coordinate getter.
  Object.defineProperty(document, 'scrollingElement', {
    configurable: true,
    get: () => null,
  })
})

afterEach(() => {
  delete (document as unknown as Record<string, unknown>).scrollingElement
})

const project: Project = {
  id: 'proj-1',
  workspace_id: 'ws-1',
  name: 'Q1 Platform',
  description: 'Deliver the Q1 platform roadmap',
  target_deadline: '2026-03-31T00:00:00Z',
  task_count: 2,
  completed_task_count: 0,
  milestones: [],
  created_at: '2026-01-04T10:00:00Z',
}

const designTask: TaskCardData = {
  id: 'task-1',
  project_id: 'proj-1',
  title: 'Design the board API',
  status: 'todo',
  priority: 'high',
  start_date: '2026-01-06T00:00:00Z',
  due_date: '2026-01-10T17:00:00Z',
  is_overdue: true,
  assignees: [{ id: 'user-1', display_name: 'Ada Lovelace' }],
  milestone_id: null,
  milestone_title: null,
  estimate_hours: 6,
  logged_hours: 2.5,
  subtask_count: 0,
  completed_subtask_count: 0,
  subtasks: [],
  attachment_count: 0,
  attachments: [],
  comment_count: 0,
  has_blocker: false,
}

const reviewTask: TaskCardData = {
  ...designTask,
  id: 'task-2',
  title: 'Review the board API',
  status: 'in_progress',
  priority: 'medium',
  is_overdue: false,
}

const board: BoardData = {
  project_id: 'proj-1',
  generated_at: '2026-01-06T09:12:00Z',
  columns: [
    { status: 'todo', title: 'To Do', count: 1, tasks: [designTask] },
    { status: 'in_progress', title: 'In Progress', count: 1, tasks: [reviewTask] },
    { status: 'under_review', title: 'Under Review', count: 0, tasks: [] },
    { status: 'completed', title: 'Completed', count: 0, tasks: [] },
  ],
}

const movedTask: TaskDetail = {
  id: 'task-1',
  project_id: 'proj-1',
  milestone_id: null,
  milestone_title: null,
  parent_task_id: null,
  title: 'Design the board API',
  description: null,
  status: 'in_progress',
  priority: 'high',
  estimate_hours: 6,
  logged_hours: 2.5,
  start_date: '2026-01-06T00:00:00Z',
  due_date: '2026-01-10T17:00:00Z',
  completed_at: null,
  completed_by: null,
  is_overdue: false,
  has_blocker: false,
  assignees: [{ id: 'user-1', display_name: 'Ada Lovelace' }],
  subtasks: [],
  prerequisites: [],
  dependents: [],
  attachments: [],
  comment_count: 0,
  created_by: 'user-1',
  created_at: '2026-01-05T08:00:00Z',
  updated_at: '2026-01-06T09:12:00Z',
}

function renderProject() {
  return render(
    <MemoryRouter initialEntries={['/projects/proj-1']}>
      <ToastProvider>
        <Routes>
          <Route path="/projects/:projectId" element={<ProjectPage />} />
          <Route path="/projects/:projectId/tasks/:taskId" element={<ProjectPage />} />
        </Routes>
      </ToastProvider>
    </MemoryRouter>,
  )
}

/**
 * Picks a card up with Space, moves it one column right, and drops it. Every
 * key event targets the focused drag handle, exactly as a keyboard user would,
 * and the pending work is flushed between presses so the drag sensor is in
 * place before the next key arrives.
 */
async function dragCardOneColumnRight(title: string) {
  const handle = screen.getByRole('button', { name: `Move ${title}` })
  handle.focus()
  fireEvent.keyDown(handle, { code: 'Space', key: ' ' })
  await act(async () => {})
  fireEvent.keyDown(handle, { code: 'ArrowRight', key: 'ArrowRight' })
  await act(async () => {})
  fireEvent.keyDown(handle, { code: 'Space', key: ' ' })
  await act(async () => {})
}

describe('project board', () => {
  it('renders the four columns and the task cards from the board endpoint', async () => {
    mockFetch((call) => {
      if (call.url === '/api/projects/proj-1') return jsonResponse(project)
      if (call.url === '/api/projects/proj-1/board') return jsonResponse(board)
      throw new Error(`unexpected request: ${call.method} ${call.url}`)
    })

    renderProject()

    expect(await screen.findByText('Design the board API')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'To Do' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'In Progress' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Under Review' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Completed' })).toBeInTheDocument()

    const todoColumn = screen.getByRole('region', { name: 'To Do' })
    expect(within(todoColumn).getByText('Design the board API')).toBeInTheDocument()
    expect(within(todoColumn).getByText('High')).toBeInTheDocument()
    expect(within(todoColumn).getByText('Overdue')).toBeInTheDocument()
    expect(within(todoColumn).getByText('Due 10 Jan 2026')).toBeInTheDocument()
    expect(within(todoColumn).getByTitle('Ada Lovelace')).toBeInTheDocument()
  })

  it('moves a card to the next column and calls the status endpoint', async () => {
    const calls = mockFetch((call) => {
      if (call.url === '/api/projects/proj-1') return jsonResponse(project)
      if (call.url === '/api/projects/proj-1/board') return jsonResponse(board)
      if (call.url === '/api/tasks/task-1/status' && call.method === 'PATCH') {
        return jsonResponse(movedTask)
      }
      throw new Error(`unexpected request: ${call.method} ${call.url}`)
    })

    renderProject()
    await screen.findByText('Design the board API')

    await dragCardOneColumnRight('Design the board API')

    await waitFor(() => {
      const patch = calls.find((call) => call.url === '/api/tasks/task-1/status')
      expect(patch).toBeDefined()
      expect(patch?.method).toBe('PATCH')
      expect(patch?.body).toEqual({ status: 'in_progress' })
    })

    const inProgress = screen.getByRole('region', { name: 'In Progress' })
    await waitFor(() =>
      expect(within(inProgress).getByText('Design the board API')).toBeInTheDocument(),
    )
  })

  it('rolls the card back and shows an error when the status call fails', async () => {
    mockFetch((call) => {
      if (call.url === '/api/projects/proj-1') return jsonResponse(project)
      if (call.url === '/api/projects/proj-1/board') return jsonResponse(board)
      if (call.url === '/api/tasks/task-1/status') {
        return errorResponse(500, 'internal_error', 'The task could not be moved.')
      }
      throw new Error(`unexpected request: ${call.method} ${call.url}`)
    })

    renderProject()
    await screen.findByText('Design the board API')

    await dragCardOneColumnRight('Design the board API')

    expect(await screen.findByText('The task could not be moved.')).toBeInTheDocument()

    const todoColumn = screen.getByRole('region', { name: 'To Do' })
    await waitFor(() =>
      expect(within(todoColumn).getByText('Design the board API')).toBeInTheDocument(),
    )
    const inProgress = screen.getByRole('region', { name: 'In Progress' })
    expect(within(inProgress).queryByText('Design the board API')).not.toBeInTheDocument()
  })

  it('shows a readable message when the board request is forbidden', async () => {
    mockFetch((call) => {
      if (call.url === '/api/projects/proj-1') return jsonResponse(project)
      if (call.url === '/api/projects/proj-1/board') {
        return errorResponse(403, 'forbidden', 'You do not have permission to perform this action.')
      }
      throw new Error(`unexpected request: ${call.method} ${call.url}`)
    })

    renderProject()

    expect(
      await screen.findByText('You do not have permission to perform this action.'),
    ).toBeInTheDocument()
  })

  it('diagnostic: reports the drag outcome', async () => {
    const calls = mockFetch((call) => {
      if (call.url === '/api/projects/proj-1') return jsonResponse(project)
      if (call.url === '/api/projects/proj-1/board') return jsonResponse(board)
      if (call.url === '/api/tasks/task-1/status' && call.method === 'PATCH') {
        return jsonResponse(movedTask)
      }
      throw new Error(`unexpected request: ${call.method} ${call.url}`)
    })

    renderProject()
    await screen.findByText('Design the board API')

    const sensorKeydowns: string[] = []
    const documentKeydowns: string[] = []
    document.addEventListener('keydown', (event) => {
      documentKeydowns.push((event as KeyboardEvent).code)
    })

    const originalAdd = EventTarget.prototype.addEventListener
    vi.spyOn(EventTarget.prototype, 'addEventListener').mockImplementation(function (
      this: EventTarget,
      type: string,
      listener: EventListenerOrEventListenerObject | null,
      options?: boolean | AddEventListenerOptions,
    ) {
      if (type === 'keydown' && typeof listener === 'function') {
        const wrapped = function (this: EventTarget, event: Event) {
          sensorKeydowns.push((event as KeyboardEvent).code)
          return (listener as EventListener).call(this, event)
        }
        return originalAdd.call(this, type, wrapped as EventListener, options)
      }
      return originalAdd.call(this, type, listener, options)
    })

    const handle = screen.getByRole('button', { name: 'Move Design the board API' })
    const snapshots: unknown[] = []
    const snap = (label: string) =>
      snapshots.push({
        label,
        connected: handle.isConnected,
        pressed: handle.getAttribute('aria-pressed'),
        activeTask: document.querySelector('.board')?.getAttribute('data-active-task') ?? null,
        getter: (globalThis as any).__dragDiagnostic ?? null,
        sensorKeydowns: [...sensorKeydowns],
        documentKeydowns: [...documentKeydowns],
      })

    handle.focus()
    snap('before')
    fireEvent.keyDown(handle, { code: 'Space', key: ' ' })
    await act(async () => {})
    snap('after-start')
    fireEvent.keyDown(handle, { code: 'ArrowRight', key: 'ArrowRight' })
    await act(async () => {})
    snap('after-right')
    fireEvent.keyDown(handle, { code: 'Space', key: ' ' })
    await act(async () => {})
    snap('after-drop')

    const moved = Boolean(
      within(screen.getByRole('region', { name: 'In Progress' })).queryByText(
        'Design the board API',
      ),
    )

    if (!moved) {
      expect({
        moved,
        snapshots,
        calls: calls.map((call) => `${call.method} ${call.url}`),
      }).toEqual('DIAGNOSTIC')
    }
  })
})
