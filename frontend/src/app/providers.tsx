import type { ReactNode } from 'react'
import { QueryClientProvider } from '@tanstack/react-query'
import { queryClient } from './queryClient'
import { AuthProvider } from '../features/auth/AuthContext'
import { ToastProvider } from '../components/feedback/ToastProvider'
import { ConfirmProvider } from '../components/feedback/ConfirmDialog'
import { UpdatePrompt } from '../components/pwa/UpdatePrompt'
import { MahoragaWheel } from '../components/feedback/MahoragaWheel'
import { ThemeProvider } from '../hooks/useThemePreference'

export function AppProviders({ children }: { children: ReactNode }) {
  return (
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <ConfirmProvider>
            <AuthProvider>{children}</AuthProvider>
            <UpdatePrompt />
            <MahoragaWheel />
          </ConfirmProvider>
        </ToastProvider>
      </QueryClientProvider>
    </ThemeProvider>
  )
}
