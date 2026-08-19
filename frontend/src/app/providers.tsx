import type { ReactNode } from 'react'
import { QueryClientProvider } from '@tanstack/react-query'
import { queryClient } from './queryClient'
import { AuthProvider } from '../features/auth/AuthContext'
import { ToastProvider } from '../components/feedback/ToastProvider'
import { UpdatePrompt } from '../components/pwa/UpdatePrompt'

export function AppProviders({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>{children}</AuthProvider>
        <UpdatePrompt />
      </ToastProvider>
    </QueryClientProvider>
  )
}
