import { describe, expect, it } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import type { Workspace, WorkspaceMember } from '../../frontend/src/api/types'
import { ToastProvider } from '../../frontend/src/components/ui/Toast'
import { MembersPanel } from '../../frontend/src/components/workspace/MembersPanel'
import { WorkspacesPage } from '../../frontend/src/pages/WorkspacesPage'
import { errorResponse, jsonResponse, mockFetch } from './helpers'

const platform: Workspace = {
  id: 'ws-1',
  name: 'Platform',
  description: 'Core platform work',
  owner_id: 'user-1',
  role: 'owner',
  member_count: 3,
  project_count: 2,
  created_at: '2026-01-04T10:00:00Z',
}

const mobile: Workspace = {
  id: 'ws-2',
  name: 'Mobile App',
  description: null,
  owner_id: 'user-2',
  role: 'member',
  member_count: 4,
  project_count: 1,
  created_at: '2026-01-05T10:00:00Z',
}

const ada: WorkspaceMember = {
  user_id: 'user-1',
  email: 'ada@example.com',
  display_name: 'Ada Lovelace',
  role: 'owner',
  joined_at: '2026-01-04T10:00:00Z',
}

function renderWorkspaces() {
  return render(
    <MemoryRouter>
      <ToastProvider>
        <WorkspacesPage />
      </ToastProvider>
    </MemoryRouter>,
  )
}

describe('workspace overview', () => {
  it('lists only the workspaces the API returns for the caller', async () => {
    mockFetch((call) => {
      if (call.url.startsWith('/api/workspaces')) {
        return jsonResponse({ items: [platform, mobile], total: 2, limit: 100, offset: 0 })
      }
      throw new Error(`unexpected request: ${call.method} ${call.url}`)
    })

    renderWorkspaces()

    expect(await screen.findByText('Platform')).toBeInTheDocument()
    expect(screen.getByText('Mobile App')).toBeInTheDocument()
    expect(
      screen.getByText('2 projects · 3 members · your role: owner'),
    ).toBeInTheDocument()
  })

  it('creates a workspace and reloads the list', async () => {
    const user = userEvent.setup()
    let items: Workspace[] = []
    const calls = mockFetch((call) => {
      if (call.url.startsWith('/api/workspaces') && call.method === 'GET') {
        return jsonResponse({ items, total: items.length, limit: 100, offset: 0 })
      }
      if (call.url === '/api/workspaces' && call.method === 'POST') {
        const created: Workspace = { ...platform, id: 'ws-9', name: 'Design System' }
        items = [created]
        return jsonResponse(created, 201)
      }
      throw new Error(`unexpected request: ${call.method} ${call.url}`)
    })

    renderWorkspaces()
    expect(await screen.findByText('No workspaces yet')).toBeInTheDocument()

    await user.type(screen.getByLabelText('Workspace name'), 'Design System')
    await user.click(screen.getByRole('button', { name: 'Create workspace' }))

    expect(await screen.findByText('Design System')).toBeInTheDocument()
    const post = calls.find((call) => call.method === 'POST')
    expect(post?.body).toMatchObject({ name: 'Design System' })
  })
})

describe('members panel', () => {
  it('invites a member by email and shows them in the list', async () => {
    const user = userEvent.setup()
    let members: WorkspaceMember[] = [ada]
    const calls = mockFetch((call) => {
      if (call.url.startsWith('/api/workspaces/ws-1/members') && call.method === 'GET') {
        return jsonResponse({ items: members, total: members.length, limit: 100, offset: 0 })
      }
      if (call.url === '/api/workspaces/ws-1/members' && call.method === 'POST') {
        const body = call.body as { email: string; role: WorkspaceMember['role'] }
        const created: WorkspaceMember = {
          user_id: 'user-2',
          email: body.email,
          display_name: 'Grace Hopper',
          role: body.role,
          joined_at: '2026-01-05T10:00:00Z',
        }
        members = [...members, created]
        return jsonResponse(created, 201)
      }
      throw new Error(`unexpected request: ${call.method} ${call.url}`)
    })

    render(<MembersPanel workspaceId="ws-1" role="owner" />)
    expect(await screen.findByText('Ada Lovelace')).toBeInTheDocument()

    await user.type(screen.getByLabelText('Invite by email'), 'grace@example.com')
    await user.selectOptions(screen.getByLabelText('Role'), 'manager')
    await user.click(screen.getByRole('button', { name: 'Invite member' }))

    expect(await screen.findByText('Grace Hopper')).toBeInTheDocument()
    const post = calls.find((call) => call.method === 'POST')
    expect(post?.body).toEqual({ email: 'grace@example.com', role: 'manager' })
  })

  it('hides the invite form for a plain member', async () => {
    mockFetch((call) => {
      if (call.url.startsWith('/api/workspaces/ws-1/members')) {
        return jsonResponse({ items: [ada], total: 1, limit: 100, offset: 0 })
      }
      throw new Error(`unexpected request: ${call.method} ${call.url}`)
    })

    render(<MembersPanel workspaceId="ws-1" role="member" />)

    expect(await screen.findByText('Ada Lovelace')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Invite member' })).not.toBeInTheDocument()
    expect(screen.getByText(/Only workspace owners and managers/)).toBeInTheDocument()
  })

  it('shows a readable message when the API answers 403', async () => {
    mockFetch(() =>
      errorResponse(403, 'forbidden', 'You do not have permission to perform this action.'),
    )

    render(<MembersPanel workspaceId="ws-1" role="owner" />)

    expect(
      await screen.findByText('You do not have permission to perform this action.'),
    ).toBeInTheDocument()
  })

  it('falls back to a readable message when a 403 carries no server text', async () => {
    mockFetch(() => errorResponse(403, 'forbidden', ''))

    render(<MembersPanel workspaceId="ws-1" role="owner" />)

    expect(await screen.findByText('You do not have permission to do that.')).toBeInTheDocument()
  })

  it('reports a conflict when the invitee is already a member', async () => {
    const user = userEvent.setup()
    mockFetch((call) => {
      if (call.method === 'GET') {
        return jsonResponse({ items: [ada], total: 1, limit: 100, offset: 0 })
      }
      return errorResponse(409, 'conflict', 'That user is already a member of this workspace.')
    })

    render(<MembersPanel workspaceId="ws-1" role="owner" />)
    await screen.findByText('Ada Lovelace')

    await user.type(screen.getByLabelText('Invite by email'), 'ada@example.com')
    await user.click(screen.getByRole('button', { name: 'Invite member' }))

    await waitFor(() =>
      expect(
        screen.getByText('That user is already a member of this workspace.'),
      ).toBeInTheDocument(),
    )
  })
})
