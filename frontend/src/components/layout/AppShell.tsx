import { useState, type ReactNode } from 'react'
import { NavLink } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../features/auth/AuthContext'
import { NAV_ITEMS } from './navItems'
import { InstallPwaButton } from '../pwa/InstallPwaButton'
import { Logo } from '../brand/Logo'
import * as statusApi from '../../api/status'

/**
 * commit_habilitado refleja el doble candado real (WRITE_ENABLED +
 * ALLOW_ORIGINAL_REPLACEMENT) -- nunca se asume "modo de prueba" por
 * defecto salvo mientras la consulta está en curso o falla, para no
 * afirmar erróneamente que la escritura real está deshabilitada.
 */
function useWriteModeBanner() {
  const query = useQuery({
    queryKey: ['status', 'technical'],
    queryFn: ({ signal }) => statusApi.technicalStatus(signal),
  })
  if (query.data?.commit_habilitado) {
    return { text: 'PRODUCCIÓN — ESCRITURA REAL HABILITADA', tone: 'danger' as const }
  }
  return { text: 'MODO DE PRUEBA — EL EXCEL ORIGINAL NO SERÁ MODIFICADO', tone: 'warning' as const }
}

function NavList({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav aria-label="Navegación principal" className="flex flex-col gap-1 p-3">
      {NAV_ITEMS.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.to === '/'}
          onClick={onNavigate}
          className={({ isActive }) =>
            `flex items-center gap-3 rounded-md px-3 py-2.5 text-sm font-medium transition-colors ${
              isActive
                ? 'bg-[var(--color-info-bg)] text-[var(--color-info)]'
                : 'text-[var(--color-text)] hover:bg-[var(--color-neutral-bg)]'
            }`
          }
        >
          <span aria-hidden="true">{item.icon}</span>
          {item.label}
        </NavLink>
      ))}
    </nav>
  )
}

export function AppShell({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth()
  const [drawerOpen, setDrawerOpen] = useState(false)
  const banner = useWriteModeBanner()
  const bannerToneClass =
    banner.tone === 'danger'
      ? 'bg-[var(--color-danger-bg)] text-[var(--color-danger)]'
      : 'bg-[var(--color-warning-bg)] text-[var(--color-warning)]'

  return (
    <div
      className="flex min-h-screen flex-col text-[var(--color-text)]"
      style={{ background: 'var(--gradient-app)' }}
    >
      <header className="glass-surface sticky top-0 z-20 flex h-14 items-center justify-between px-4">
        <div className="flex items-center gap-3">
          <button
            type="button"
            className="rounded-md p-2 text-xl md:hidden"
            aria-label="Abrir menú de navegación"
            aria-expanded={drawerOpen}
            onClick={() => setDrawerOpen(true)}
          >
            ☰
          </button>
          <span className="flex items-center gap-2 font-editorial font-semibold">
            <Logo size={24} />
            GTG.BIDATA
          </span>
          <span className={`hidden rounded-full px-2.5 py-0.5 text-xs font-medium sm:inline ${bannerToneClass}`}>
            {banner.text}
          </span>
        </div>
        <div className="flex items-center gap-3">
          <InstallPwaButton />
          {user && (
            <span className="hidden text-sm text-[var(--color-text-muted)] sm:inline">{user.username}</span>
          )}
          <button
            type="button"
            onClick={() => void logout()}
            className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-sm font-medium hover:bg-[var(--color-neutral-bg)]"
          >
            Cerrar sesión
          </button>
        </div>
      </header>

      <p className={`border-b border-[var(--color-border)] px-4 py-1 text-center text-xs font-medium sm:hidden ${bannerToneClass}`}>
        {banner.text}
      </p>

      <div className="flex flex-1">
        <aside className="glass-surface sticky top-14 hidden h-[calc(100vh-3.5rem)] w-64 shrink-0 flex-col md:flex">
          <div className="flex-1 overflow-y-auto">
            <NavList />
          </div>
          <p className="font-editorial border-t border-[var(--color-border)] px-3 py-3 text-center text-xs italic text-[var(--color-text-muted)]">
            Cogito, ergo sum
            <br />
            <span className="not-italic">Glory To God</span>
          </p>
        </aside>

        {drawerOpen && (
          <div className="fixed inset-0 z-30 md:hidden">
            <button
              type="button"
              aria-label="Descartar panel de navegación"
              className="absolute inset-0 bg-black/40"
              onClick={() => setDrawerOpen(false)}
            />
            <div
              className="glass-surface absolute left-0 top-0 h-full w-72 shadow-xl"
              role="dialog"
              aria-modal="true"
              aria-label="Menú de navegación"
            >
              <div className="flex h-14 items-center justify-between border-b border-[var(--color-border)] px-4">
                <span className="flex items-center gap-2 font-editorial font-semibold">
                  <Logo size={22} />
                  Menú
                </span>
                <button
                  type="button"
                  aria-label="Cerrar menú"
                  className="text-xl"
                  onClick={() => setDrawerOpen(false)}
                >
                  ×
                </button>
              </div>
              <NavList onNavigate={() => setDrawerOpen(false)} />
            </div>
          </div>
        )}

        <main id="contenido" className="min-w-0 flex-1 p-4 sm:p-6">
          {children}
        </main>
      </div>
    </div>
  )
}
