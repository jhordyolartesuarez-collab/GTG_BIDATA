import type { ReactNode } from 'react'
import { QueryClientProvider } from '@tanstack/react-query'
import { queryClient } from './queryClient'
import { AuthProvider } from '../features/auth/AuthContext'
import { ToastProvider } from '../components/feedback/ToastProvider'
import { UpdatePrompt } from '../components/pwa/UpdatePrompt'
import { ThemeProvider } from '../hooks/useThemePreference'

export function AppProviders({ children }: { children: ReactNode }) {
  return (
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <AuthProvider>{children}</AuthProvider>
          <UpdatePrompt />
        </ToastProvider>
      </QueryClientProvider>
    </ThemeProvider>
  )
}
