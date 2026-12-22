import { useState, type FormEvent } from 'react'
import { toApiError } from '../../api/client'
import {
  inviteWorkspaceMember,
  listWorkspaceMembers,
  removeWorkspaceMember,
  updateWorkspaceMemberRole,
} from '../../api/workspaces'
import type { WorkspaceRole } from '../../api/types'
import { useApi } from '../../hooks/useApi'
import { formatDate } from '../../lib/format'
import { Button } from '../ui/Button'
import { EmptyState } from '../ui/EmptyState'
import { ErrorState } from '../ui/ErrorState'
import { SelectField, TextField } from '../ui/Field'
import { Spinner } from '../ui/Spinner'
import { roleAtLeast } from '../ui/RoleGate'

export interface MembersPanelProps {
  workspaceId: string
  /** The caller's effective workspace role. */
  role: WorkspaceRole
}

const ROLES: WorkspaceRole[] = ['owner', 'manager', 'member']

export function MembersPanel({ workspaceId, role }: MembersPanelProps) {
  const members = useApi(() => listWorkspaceMembers(workspaceId, { limit: 100 }), [workspaceId])
  const [email, setEmail] = useState('')
  const [inviteRole, setInviteRole] = useState<WorkspaceRole>('member')
  const [inviteError, setInviteError] = useState<string | null>(null)
  const [inviting, setInviting] = useState(false)
  const [rowError, setRowError] = useState<string | null>(null)

  const canManage = roleAtLeast(role, 'manager')
  const isOwner = role === 'owner'
  const assignableRoles = ROLES.filter((option) => option !== 'owner' || isOwner)

  const invite = async (event: FormEvent) => {
    event.preventDefault()
    const trimmed = email.trim()
    if (!trimmed) {
      setInviteError('Enter the email address of the person you want to invite.')
      return
    }
    setInviting(true)
    setInviteError(null)
    try {
      await inviteWorkspaceMember(workspaceId, { email: trimmed, role: inviteRole })
      setEmail('')
      setInviteRole('member')
      members.reload()
    } catch (cause) {
      setInviteError(toApiError(cause).message)
    } finally {
      setInviting(false)
    }
  }

  const changeRole = async (userId: string, nextRole: WorkspaceRole) => {
    setRowError(null)
    try {
      await updateWorkspaceMemberRole(workspaceId, userId, nextRole)
      members.reload()
    } catch (cause) {
      setRowError(toApiError(cause).message)
    }
  }

  const remove = async (userId: string) => {
    setRowError(null)
    try {
      await removeWorkspaceMember(workspaceId, userId)
      members.reload()
    } catch (cause) {
      setRowError(toApiError(cause).message)
    }
  }

  return (
    <section className="panel" aria-label="Workspace members">
      <div className="panel__header">
        <h2 className="panel__title">Members</h2>
      </div>

      {members.loading ? <Spinner label="Loading members" /> : null}
      {members.error ? <ErrorState message={members.error.message} onRetry={members.reload} /> : null}
      {rowError ? (
        <p className="form-error" role="alert">
          {rowError}
        </p>
      ) : null}

      {members.data ? (
        <div className="stack stack--tight">
          {members.data.items.length === 0 ? (
            <EmptyState title="No members yet" />
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Name</th>
                    <th scope="col">Email</th>
                    <th scope="col">Role</th>
                    <th scope="col">Joined</th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {members.data.items.map((member) => {
                    const canEditRow = canManage && (member.role !== 'owner' || isOwner)
                    return (
                      <tr key={member.user_id}>
                        <td>{member.display_name}</td>
                        <td>{member.email}</td>
                        <td>
                          {canEditRow ? (
                            <select
                              className="field__input field__input--select"
                              aria-label={`Role for ${member.display_name}`}
                              value={member.role}
                              onChange={(event) =>
                                void changeRole(member.user_id, event.target.value as WorkspaceRole)
                              }
                            >
                              {assignableRoles.map((option) => (
                                <option key={option} value={option}>
                                  {option}
                                </option>
                              ))}
                            </select>
                          ) : (
                            <span className="badge">{member.role}</span>
                          )}
                        </td>
                        <td>{formatDate(member.joined_at)}</td>
                        <td>
                          {canEditRow ? (
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => void remove(member.user_id)}
                              aria-label={`Remove ${member.display_name}`}
                            >
                              Remove
                            </Button>
                          ) : (
                            <span className="card__meta">—</span>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}

          {canManage ? (
            <form onSubmit={invite} className="stack stack--tight">
              {inviteError ? (
                <p className="form-error" role="alert">
                  {inviteError}
                </p>
              ) : null}
              <TextField
                label="Invite by email"
                name="invite-email"
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="teammate@example.com"
              />
              <SelectField
                label="Role"
                name="invite-role"
                value={inviteRole}
                onChange={(event) => setInviteRole(event.target.value as WorkspaceRole)}
              >
                {assignableRoles.map((option) => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </SelectField>
              <div className="row">
                <Button type="submit" busy={inviting}>
                  Invite member
                </Button>
              </div>
            </form>
          ) : (
            <p className="card__meta">
              Only workspace owners and managers can invite members or change roles.
            </p>
          )}
        </div>
      ) : null}
    </section>
  )
}
