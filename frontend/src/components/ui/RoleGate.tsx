import type { ReactNode } from 'react'
import type { WorkspaceRole } from '../../api/types'

const RANK: Record<WorkspaceRole, number> = { member: 0, manager: 1, owner: 2 }

export function roleAtLeast(role: WorkspaceRole | null | undefined, min: WorkspaceRole): boolean {
  if (!role) return false
  return RANK[role] >= RANK[min]
}

export interface RoleGateProps {
  role: WorkspaceRole | null | undefined
  min: WorkspaceRole
  children: ReactNode
  /** Rendered instead of the children when the role is too low. */
  fallback?: ReactNode
}

/**
 * Hides an action the caller's effective workspace role does not allow. The API
 * enforces the same rule; this only keeps the screen honest.
 */
export function RoleGate({ role, min, children, fallback = null }: RoleGateProps) {
  if (!roleAtLeast(role, min)) return <>{fallback}</>
  return <>{children}</>
}
