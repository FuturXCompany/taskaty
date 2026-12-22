import { apiFetch } from './client'
import type { AuthResponse, User } from './types'

export interface RegisterInput {
  email: string
  password: string
  display_name: string
}

export interface LoginInput {
  email: string
  password: string
}

export function register(input: RegisterInput): Promise<AuthResponse> {
  return apiFetch<AuthResponse>('/auth/register', { method: 'POST', body: input, auth: false })
}

export function login(input: LoginInput): Promise<AuthResponse> {
  return apiFetch<AuthResponse>('/auth/login', { method: 'POST', body: input, auth: false })
}

export function fetchCurrentUser(): Promise<User> {
  return apiFetch<User>('/auth/me')
}

export function updateProfile(input: {
  display_name?: string
  weekly_capacity_hours?: number
}): Promise<User> {
  return apiFetch<User>('/users/me', { method: 'PATCH', body: input })
}
