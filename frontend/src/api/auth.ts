import { apiRequest } from './client'
import type { AuthStatus, UserPublic } from '../types/api'

export function login(username: string, password: string) {
  return apiRequest<{ user: UserPublic; expires_minutes: number }>('/api/auth/login', {
    method: 'POST',
    body: { username, password },
  })
}

export function logout() {
  return apiRequest<{ cerrado: boolean }>('/api/auth/logout', { method: 'POST' })
}

export function me() {
  return apiRequest<UserPublic>('/api/auth/me')
}

export function status() {
  return apiRequest<AuthStatus>('/api/auth/status')
}

export function changePassword(currentPassword: string, newPassword: string) {
  return apiRequest<{ cambiada: boolean }>('/api/auth/change-password', {
    method: 'POST',
    body: { current_password: currentPassword, new_password: newPassword },
  })
}
