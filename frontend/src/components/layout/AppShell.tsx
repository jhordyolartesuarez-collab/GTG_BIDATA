import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../features/auth/AuthContext'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { GRUPOS, NAV_ITEMS, itemsVisibles, type NavItem } from './navItems'
import { InstallPwaButton } from '../pwa/InstallPwaButton'
import { BotonChats } from './BotonChats'
import { NotificationBell } from './NotificationBell'
import { ReconciliationBanner } from './ReconciliationBanner'
import { MiCelularAvisos } from '../../features/mi-celular/MiCelular'
import { Logo } from '../brand/Logo'
import { ROLES_CHATS } from '../../features/auth/rutas'
import { salirDeVerComo } from '../../features/auth/verComo'
import { Mascota } from '../mascota/Mascota'
import { useDraftsSync } from '../../features/search/useDraftsSync'
import * as statusApi from '../../api/status'
import { alIrse, anotarRuta, entrarPagina } from '../../utils/movimiento'
import { sincronizarAvisos } from '../../utils/sincronizarAvisos'

/**
 * commit_habilitado refleja el doble candado real (WRITE_ENABLED +
 * ALLOW_ORIGINAL_REPLACEMENT) -- nunca se asume "modo de prueba" por
 * defecto salvo mientras la consulta está en curso o falla, para no
 * afirmar erróneamente que la escritura real está deshabilitada.
 *
 * `/api/status/technical` es admin-only (Tanda 1, 2026-09-24): CONTROL_CALIDAD
 * nunca escribe, así que ni consulta el endpoint (evita el 403 en bucle) y ve
 * una pastilla neutra en vez del aviso de producción/prueba.
 */
function useWriteModeBanner(esAdministrador: boolean, viendoComo: string | null | undefined) {
  const query = useQuery({
    queryKey: ['status', 'technical'],
    queryFn: ({ signal }) => statusApi.technicalStatus(signal),
    enabled: esAdministrador,
  })
  if (viendoComo) {
    return { text: `VIENDO COMO ${viendoComo.replaceAll('_', ' ')} — NO SE GUARDA NADA`, tone: 'warning' as const }
  }
  if (!esAdministrador) {
    return { text: 'SOLO LECTURA', tone: 'neutral' as const }
  }
  // Bug real encontrado en la prueba de navegador 2026-09-18: `query.data`
  // es `undefined` mientras carga o si falla, y `undefined?.commit_habilitado`
  // es falsy -- eso hacía caer siempre en "MODO DE PRUEBA" durante ese
  // instante, exactamente lo que este comentario dice que nunca debe pasar.
  // Solo se afirma "modo de prueba" con una respuesta confirmada en false.
  if (query.isSuccess && query.data.commit_habilitado === false) {
    return { text: 'MODO DE PRUEBA — EL EXCEL ORIGINAL NO SERÁ MODIFICADO', tone: 'warning' as const }
  }
  return { text: 'PRODUCCIÓN — ESCRITURA REAL HABILITADA', tone: 'danger' as const }
}

// Un ítem que es prefijo de otro (p. ej. Fotos de fuentes / Casos) se marca
// activo solo en su propia ruta, no en la del otro.
const esPrefijoDeOtro = (to: string) => to === '/' || NAV_ITEMS.some((o) => o.to.startsWith(`${to}/`))

function NavItemLink({ item, onNavigate }: { item: NavItem; onNavigate?: () => void }) {
  return (
    <NavLink
      to={item.to}
      end={esPrefijoDeOtro(item.to)}
      onClick={onNavigate}
      className={({ isActive }) =>
        `flex items-center gap-3 rounded-md px-3 py-2.5 text-sm font-medium transition-all ${
          isActive
            ? 'bg-[var(--color-info-bg)] text-[var(--color-info)]'
            : 'text-[var(--color-text)] hover:translate-x-0.5 hover:bg-[var(--color-neutral-bg)] motion-reduce:hover:translate-x-0'
        }`
      }
    >
      <span aria-hidden="true">{item.icon}</span>
      {item.label}
    </NavLink>
  )
}

/** Menú agrupado (T8 del plan de conexión de pantallas, extendido el
 * 2026-11-02): sueltos arriba, cada grupo plegado (abierto solo el de la
 * pantalla actual), Cuenta y Ayuda al final. Se arma con lo que el rol ve: un
 * grupo vacío no aparece, uno de un solo ítem se muestra suelto, y si el rol
 * ve un único grupo no se pliega nada. Conciliación vive en "Avanzado", pero
 * eso no la esconde de verdad -- `ReconciliationBanner` (en AppShell, fuera de
 * este menú) sigue avisando en todas las pantallas si hay algo pendiente. */
function NavList({ onNavigate }: { onNavigate?: () => void }) {
  const location = useLocation()
  const { user } = useAuth()
  const visibles = itemsVisibles(user?.role)
  const grupos = GRUPOS.map((nombre) => ({ nombre, items: visibles.filter((item) => item.grupo === nombre) }))
    .filter((g) => g.items.length > 0)
  const plegar = (items: NavItem[]) => items.length > 1 && grupos.length > 1
  const sueltos = visibles.filter((item) => !item.grupo)
  const alFinal = (item: NavItem) => ['/mis-avisos', '/cuenta/contrasena', '/ayuda'].includes(item.to)
  const link = (item: NavItem) => <NavItemLink key={item.to} item={item} onNavigate={onNavigate} />
  const esActual = (item: NavItem) => location.pathname === item.to || location.pathname.startsWith(`${item.to}/`)

  return (
    <nav aria-label="Navegación principal" className="flex flex-col gap-1 p-3">
      {sueltos.filter((item) => !alFinal(item)).map(link)}
      {grupos.map(({ nombre, items }) => plegar(items) ? (
        <details key={nombre} open={items.some(esActual)} className="mt-1">
          <summary className="cursor-pointer rounded-md px-3 py-2.5 text-sm font-medium text-[var(--color-text-muted)]">
            {nombre}
          </summary>
          <div className="flex flex-col gap-1">{items.map(link)}</div>
        </details>
      ) : items.map(link))}
      {sueltos.filter(alFinal).map(link)}
    </nav>
  )
}

/** Componente propio (no JSX inline en AppShell) para que useFocusTrap se
 * monte/desmonte junto con el drawer -- un hook con dependencias vacías solo
 * corre en el montaje de quien lo llama, así que necesita ser un componente
 * que en sí mismo aparece y desaparece del árbol. */
function MobileDrawer({ onClose }: { onClose: () => void }) {
  const panelRef = useRef<HTMLDivElement>(null)
  useFocusTrap(panelRef, onClose)
  return (
    <div className="fixed inset-0 z-30 md:hidden">
      <button
        type="button"
        aria-label="Descartar panel de navegación"
        className="overlay-enter absolute inset-0 bg-black/40"
        onClick={onClose}
      />
      {/* Superficie opaca, no glass-surface: es un panel a toda la altura de
          la pantalla en móvil -- desenfocar esa área completa es el costo
          que la sección RESPONSIVE del encargo pide evitar. */}
      <div
        ref={panelRef}
        className="drawer-enter absolute left-0 top-0 flex h-full w-72 flex-col border-r border-[var(--color-border)] bg-[var(--color-surface)] shadow-xl"
        role="dialog"
        aria-modal="true"
        aria-label="Menú de navegación"
      >
        <div className="flex min-h-[calc(3.5rem+env(safe-area-inset-top,0px))] shrink-0 items-center justify-between border-b border-[var(--color-border)] px-4 pt-[env(safe-area-inset-top,0px)]">
          <span className="flex items-center gap-2 font-editorial font-semibold">
            <Logo size={22} />
            Menú
          </span>
          <button type="button" aria-label="Cerrar menú" className="text-xl" onClick={onClose}>
            ×
          </button>
        </div>
        {/* Solo la lista se desplaza (el encabezado con la X queda fijo):
            con muchas opciones visibles no cabe en la altura del celular. */}
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain pb-[env(safe-area-inset-bottom,0px)]">
          <NavList onNavigate={onClose} />
        </div>
      </div>
    </div>
  )
}

/** Una pantalla: entra deslizándose hacia donde se va y, al irse, sale al revés. */
function Pagina({ ruta, children }: { ruta: string; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = ref.current!
    entrarPagina(el, ruta)
    return () => alIrse(el, true)
  }, [ruta])
  return <div ref={ref} className="page-enter">{children}</div>
}

export function AppShell({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth()
  const location = useLocation()
  anotarRuta(location.pathname)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const esAdministrador = user?.role === 'ADMINISTRADOR'
  const banner = useWriteModeBanner(esAdministrador, user?.viendo_como)
  useDraftsSync(esAdministrador)
  const username = user?.username
  const role = user?.role
  const viendoComo = user?.viendo_como
  useEffect(() => {
    // Viendo como otro rol, los avisos de este dispositivo siguen siendo del administrador: no se tocan.
    if (username && role && !viendoComo) void sincronizarAvisos({ username, role }).catch(() => undefined)
  }, [username, role, viendoComo])
  const bannerToneClass =
    banner.tone === 'danger'
      ? 'bg-[var(--color-danger-bg)] text-[var(--color-danger)]'
      : banner.tone === 'warning'
        ? 'bg-[var(--color-warning-bg)] text-[var(--color-warning)]'
        : 'bg-[var(--color-neutral-bg)] text-[var(--color-neutral)]'

  return (
    <div className="flex min-h-screen flex-col text-[var(--color-text)]">
      <header className="glass-surface sticky top-0 z-20 flex min-h-[calc(3.5rem+env(safe-area-inset-top,0px))] items-center justify-between px-2 pt-[env(safe-area-inset-top,0px)] sm:px-4">
        <div className="flex items-center gap-1 sm:gap-3">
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
        <div className="flex items-center gap-1 sm:gap-3">
          <BotonChats enabled={ROLES_CHATS.includes(role ?? '')} />
          <NotificationBell enabled={Boolean(user) && user?.role !== 'MARKETING'} esAdministrador={esAdministrador} esSolicitante={user?.role === 'SOLICITANTE' || user?.role === 'GARANTIAS'} />
          <InstallPwaButton />
          {user && (
            <span className="hidden text-sm text-[var(--color-text-muted)] sm:inline">{user.username}</span>
          )}
          <button
            type="button"
            onClick={() => (viendoComo ? salirDeVerComo() : void logout())}
            className={viendoComo ? 'btn-primary' : 'btn-secondary'}
          >
            {viendoComo ? <>Salir<span className="sr-only sm:not-sr-only"> de la vista</span></> : 'Cerrar sesión'}
          </button>
        </div>
      </header>

      <p className={`aviso-modo border-b border-[var(--color-border)] px-4 py-1 text-center text-xs font-medium sm:hidden ${bannerToneClass}`}>
        {banner.text}
      </p>

      <ReconciliationBanner />
      {username && <MiCelularAvisos key={username} username={username} />}

      <div className="flex flex-1">
        <aside className="glass-surface sticky top-[calc(3.5rem+env(safe-area-inset-top,0px))] hidden h-[calc(100vh-3.5rem-env(safe-area-inset-top,0px))] w-64 shrink-0 flex-col md:flex">
          <div className="flex-1 overflow-y-auto">
            <NavList />
          </div>
          <p className="font-editorial border-t border-[var(--color-border)] px-3 py-3 text-center text-xs italic text-[var(--color-text-muted)]">
            Cogito, ergo sum
            <br />
            <span className="not-italic">Glory To God</span>
          </p>
        </aside>

        {drawerOpen && <MobileDrawer onClose={() => setDrawerOpen(false)} />}

        <main id="contenido" className="min-w-0 flex-1 p-4 sm:p-6">
          <Pagina key={location.pathname} ruta={location.pathname}>{children}</Pagina>
        </main>
      </div>

      <Mascota />
    </div>
  )
}
