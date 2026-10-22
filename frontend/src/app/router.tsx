import { lazy, Suspense } from 'react'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'
import { LoginPage } from '../features/auth/LoginPage'
import { ProtectedRoute, ProtectedRouteSinShell } from '../features/auth/ProtectedRoute'
import { DashboardPage } from '../features/dashboard/DashboardPage'
import { SearchPage } from '../features/products/SearchPage'
import { ProductsListPage } from '../features/products/ProductsListPage'
import { ProductEditPage } from '../features/products/ProductEditPage'
import { LegacyProductRedirect } from '../features/products/LegacyProductRedirect'
import { TechnicalSheetPage } from '../features/products/TechnicalSheetPage'
import { DevicesPage } from '../features/devices/DevicesPage'
import { ActualizarDataPage } from '../features/actualizar-data/ActualizarDataPage'
import { HistoryPage } from '../features/history/HistoryPage'
import { OperationDetailPage } from '../features/history/OperationDetailPage'
import {
  ReconciliationCenterPage,
  ReconciliationWizardPage,
} from '../features/reconciliation/ReconciliationPage'
import { GlobalMigrationPage } from '../features/global-migration/GlobalMigrationPage'
import { ImportarZkPage } from '../features/zk/ImportarZkPage'
import { TogroupPipelinePage } from '../features/togroup-pipeline/TogroupPipelinePage'
import { FotosFuentesPage } from '../features/fotos-fuentes/FotosFuentesPage'
import { ChangePasswordPage } from '../features/auth/ChangePasswordPage'
import { FotosFuentesPlantillaPage } from '../features/fotos-fuentes/FotosFuentesPlantillaPage'
import { HelpPage } from '../features/help/HelpPage'
import { StatusPage } from '../features/settings/StatusPage'
import { NotFoundPage } from '../pages/NotFoundPage'
import { LoadingBlock } from '../components/feedback/StateViews'
import { ROLES_ALMACEN } from '../features/auth/rutas'

// Cargadas de forma diferida (React.lazy): son las 3 únicas páginas que
// importan AG Grid Community (~460 KB gzip) -- así el bundle principal
// (login/dashboard/búsqueda/historial) no paga ese costo si el usuario nunca
// entra a Editar en grilla/Agregar/Híbrido en esa sesión.
const EditGridPage = lazy(() => import('../features/products/EditGridPage').then((m) => ({ default: m.EditGridPage })))
const AddProductsPage = lazy(() =>
  import('../features/add/AddProductsPage').then((m) => ({ default: m.AddProductsPage })),
)
const HybridPage = lazy(() => import('../features/hybrid/HybridPage').then((m) => ({ default: m.HybridPage })))
const CreateFromZkPageLazy = lazy(() =>
  import('../features/products/CreateFromZkPage').then((m) => ({ default: m.CreateFromZkPage })),
)
const PackingRevisionCompletaPage = lazy(() =>
  import('../features/products/PackingRevisionCompletaPage').then((m) => ({ default: m.PackingRevisionCompletaPage })),
)

// Casos de Fotos de fuentes (Fase 4): diferidos, solo los abre quien trata casos.
const CasosListaPage = lazy(() => import('../features/casos/CasosListaPage').then((m) => ({ default: m.CasosListaPage })))
const CasosListaVentanaPage = lazy(() =>
  import('../features/casos/CasosListaPage').then((m) => ({ default: m.CasosListaVentanaPage })),
)
const ComparacionModeloPage = lazy(() =>
  import('../features/fotos-fuentes/ComparacionModeloPage').then((m) => ({ default: m.ComparacionModeloPage })),
)
const ComparacionModeloVentanaPage = lazy(() =>
  import('../features/fotos-fuentes/ComparacionModeloPage').then((m) => ({ default: m.ComparacionModeloVentanaPage })),
)
// Almacén de repuestos (2026-10-22): diferido, una página por vista.
const ConsultaPage = lazy(() => import('../features/almacen/ConsultaPage').then((m) => ({ default: m.ConsultaPage })))
const SolicitudesPage = lazy(() => import('../features/almacen/SolicitudesPage').then((m) => ({ default: m.SolicitudesPage })))
const NuevaSolicitudPage = lazy(() => import('../features/almacen/NuevaSolicitudPage').then((m) => ({ default: m.NuevaSolicitudPage })))
const SolicitudPage = lazy(() => import('../features/almacen/SolicitudPage').then((m) => ({ default: m.SolicitudPage })))
const KardexPage = lazy(() => import('../features/almacen/KardexPage').then((m) => ({ default: m.KardexPage })))
const IOPage = lazy(() => import('../features/almacen/IOPage').then((m) => ({ default: m.IOPage })))
const CasoDetallePage = lazy(() => import('../features/casos/CasoDetallePage').then((m) => ({ default: m.CasoDetallePage })))
const CasoVentanaPage = lazy(() => import('../features/casos/CasoDetallePage').then((m) => ({ default: m.CasoVentanaPage })))

function LazyPage({ children }: { children: React.ReactNode }) {
  return <Suspense fallback={<LoadingBlock label="Cargando…" />}>{children}</Suspense>
}

const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  {
    path: '/',
    element: (
      <ProtectedRoute>
        <DashboardPage />
      </ProtectedRoute>
    ),
  },
  {
    // CONTROL_CALIDAD también entra: es el único camino que tiene para
    // llegar a la ficha de un producto en lectura (SearchPage se adapta a su
    // rol -- ver ese archivo).
    path: '/buscar',
    element: (
      <ProtectedRoute roles={['ADMINISTRADOR', 'CONTROL_CALIDAD']}>
        <SearchPage />
      </ProtectedRoute>
    ),
  },
  {
    path: '/productos',
    element: (
      <ProtectedRoute>
        <ProductsListPage />
      </ProtectedRoute>
    ),
  },
  {
    path: '/productos/editar',
    element: (
      <ProtectedRoute>
        <ProductEditPage />
      </ProtectedRoute>
    ),
  },
  {
    // ALTA DESDE ZK: borrador prellenado desde ZK_ORDENAMIENTO.xlsx para un
    // Modelo/SKU que no existe en BD_PRODUCTOS. Usa AG Grid (ProductExcelGrid
    // modo ADD), así que carga diferida igual que /agregar.
    path: '/productos/nuevo-desde-zk',
    element: (
      <ProtectedRoute>
        <LazyPage>
          <CreateFromZkPageLazy />
        </LazyPage>
      </ProtectedRoute>
    ),
  },
  {
    // Packing con modelos mezclados (altas + ediciones) -- ver docstring de
    // PackingRevisionCompletaPage. Misma carga diferida que las dos páginas
    // que junta.
    path: '/productos/packing-revision-completa',
    element: (
      <ProtectedRoute>
        <LazyPage>
          <PackingRevisionCompletaPage />
        </LazyPage>
      </ProtectedRoute>
    ),
  },
  {
    // Ruta antigua (Modelo como segmento de path). Solo alcanzable para
    // Modelos sin '/' -- uno con '/' nunca llega aquí como una sola ruta
    // (el navegador la trata como dos segmentos, cae en NotFoundPage). Se
    // conserva para no romper enlaces/marcadores existentes de Modelos simples,
    // redirigiendo a la ruta segura por query parameter.
    path: '/productos/:modelo',
    element: (
      <ProtectedRoute>
        <LegacyProductRedirect />
      </ProtectedRoute>
    ),
  },
  {
    // Ficha técnica de un producto guardado, en pestaña propia. Protegida por
    // sesión igual que el resto -- nunca una ruta pública de la ficha.
    // CONTROL_CALIDAD también entra: es de solo lectura (TechnicalSheetPage
    // nunca pasa `edicion` a TechnicalSheetPreview), la única ficha que ese
    // rol puede ver.
    path: '/ficha',
    element: (
      <ProtectedRoute roles={['ADMINISTRADOR', 'CONTROL_CALIDAD']}>
        <TechnicalSheetPage />
      </ProtectedRoute>
    ),
  },
  {
    path: '/productos-grilla',
    element: (
      <ProtectedRoute>
        <LazyPage>
          <EditGridPage />
        </LazyPage>
      </ProtectedRoute>
    ),
  },
  {
    path: '/agregar',
    element: (
      <ProtectedRoute>
        <LazyPage>
          <AddProductsPage />
        </LazyPage>
      </ProtectedRoute>
    ),
  },
  {
    path: '/hibrido',
    element: (
      <ProtectedRoute>
        <LazyPage>
          <HybridPage />
        </LazyPage>
      </ProtectedRoute>
    ),
  },
  {
    // Solo alcanzable de verdad desde el dispositivo principal: el backend
    // responde 403 al resto (require_device_admin).
    path: '/dispositivos',
    element: (
      <ProtectedRoute>
        <DevicesPage />
      </ProtectedRoute>
    ),
  },
  {
    path: '/historial',
    element: (
      <ProtectedRoute>
        <HistoryPage />
      </ProtectedRoute>
    ),
  },
  {
    path: '/historial/:operationId',
    element: (
      <ProtectedRoute>
        <OperationDetailPage />
      </ProtectedRoute>
    ),
  },
  {
    // ACTUALIZAR DATA. El backend exige ADMINISTRADOR en cada endpoint
    // (`require_admin` al registrar el router); `ProtectedRoute` solo evita
    // mostrar una pantalla vacía a quien no tiene sesión. No usa AG Grid (la
    // comparación es una tabla simple ya paginada por el backend), así que no
    // necesita carga diferida.
    path: '/administracion/actualizar-data',
    element: (
      <ProtectedRoute>
        <ActualizarDataPage />
      </ProtectedRoute>
    ),
  },
  {
    // Importar el ZK. El backend exige ADMINISTRADOR y la palabra IMPORTAR.
    path: '/administracion/importar-zk',
    element: (
      <ProtectedRoute>
        <ImportarZkPage />
      </ProtectedRoute>
    ),
  },
  {
    // Centro de conciliación administrativa. El backend exige ADMINISTRADOR
    // en cada endpoint; `ProtectedRoute` solo evita mostrar una pantalla vacía
    // a quien no tiene sesión.
    path: '/administracion/conciliacion',
    element: (
      <ProtectedRoute>
        <ReconciliationCenterPage />
      </ProtectedRoute>
    ),
  },
  {
    path: '/administracion/conciliacion/:operationId',
    element: (
      <ProtectedRoute>
        <ReconciliationWizardPage />
      </ProtectedRoute>
    ),
  },
  {
    // Migración global CJ/CK/CL. Solo ADMINISTRADOR, igual que la conciliación:
    // la barrera real la aplica el backend en cada endpoint.
    path: '/administracion/migracion-columnas-calculadas',
    element: (
      <ProtectedRoute>
        <GlobalMigrationPage />
      </ProtectedRoute>
    ),
  },
  {
    // Ficha técnica TOGroup + Copilot (fase 2026-09-02). Solo ADMINISTRADOR,
    // mismo patrón que la migración global: la barrera real la aplica el
    // backend en cada endpoint.
    path: '/administracion/fichas-togroup',
    element: (
      <ProtectedRoute>
        <TogroupPipelinePage />
      </ProtectedRoute>
    ),
  },
  {
    // CONTROL_CALIDAD (equipo de calidad): su función principal -- alimentar
    // la base de fuentes con fotos. El backend ya restringe cada endpoint
    // (require_calidad_o_admin en app/main.py); esto solo evita una pantalla
    // en blanco.
    path: '/fotos-fuentes',
    element: (
      <ProtectedRoute roles={['ADMINISTRADOR', 'CONTROL_CALIDAD']}>
        <FotosFuentesPage />
      </ProtectedRoute>
    ),
  },
  {
    // Fase 7: la misma grilla del catálogo, en ventana propia (window.open
    // desde SelectorPacking) -- SIN AppShell, todo el ancho para la grilla.
    // Sigue exigiendo sesión (mismo patrón que /login: ruta fuera del
    // layout normal, pero `ProtectedRouteSinShell` igual redirige sin sesión).
    path: '/fotos-fuentes/plantilla',
    element: (
      <ProtectedRouteSinShell>
        <FotosFuentesPlantillaPage />
      </ProtectedRouteSinShell>
    ),
  },
  {
    // Comparacion modelo por modelo (Referencia vs TODO lo que llego). `/ventana`: la misma
    // pantalla en pestana propia, sin menu.
    path: '/fotos-fuentes/comparacion',
    element: (
      <ProtectedRoute roles={['ADMINISTRADOR', 'CONTROL_CALIDAD']}>
        <LazyPage>
          <ComparacionModeloPage />
        </LazyPage>
      </ProtectedRoute>
    ),
  },
  {
    path: '/fotos-fuentes/comparacion/ventana',
    element: (
      <ProtectedRouteSinShell>
        <LazyPage>
          <ComparacionModeloVentanaPage />
        </LazyPage>
      </ProtectedRouteSinShell>
    ),
  },
  {
    // Casos de Fotos de fuentes (Fase 4, docs/CASOS_FOTOS_FUENTES.md). Cada
    // decisión la valida el backend (rol + permiso funcional + estado); estas
    // rutas solo evitan una pantalla vacía. `/ventana`: misma pantalla en
    // ventana propia, sin menú, igual de protegida por sesión.
    path: '/fotos-fuentes/casos',
    element: (
      <ProtectedRoute roles={['ADMINISTRADOR', 'CONTROL_CALIDAD']}>
        <LazyPage>
          <CasosListaPage />
        </LazyPage>
      </ProtectedRoute>
    ),
  },
  {
    path: '/fotos-fuentes/casos/ventana',
    element: (
      <ProtectedRouteSinShell>
        <LazyPage>
          <CasosListaVentanaPage />
        </LazyPage>
      </ProtectedRouteSinShell>
    ),
  },
  {
    path: '/fotos-fuentes/casos/:id',
    element: (
      <ProtectedRoute roles={['ADMINISTRADOR', 'CONTROL_CALIDAD']}>
        <LazyPage>
          <CasoDetallePage />
        </LazyPage>
      </ProtectedRoute>
    ),
  },
  {
    path: '/fotos-fuentes/casos/:id/ventana',
    element: (
      <ProtectedRouteSinShell>
        <LazyPage>
          <CasoVentanaPage />
        </LazyPage>
      </ProtectedRouteSinShell>
    ),
  },
  // Almacén de repuestos (2026-10-22, docs/ALMACEN_REPUESTOS.md): todos los roles; lo
  // que cada uno puede registrar o atender lo valida el backend en cada acción.
  ...([
    ['/almacen', <ConsultaPage />],
    ['/almacen/solicitudes', <SolicitudesPage />],
    ['/almacen/solicitudes/nueva', <NuevaSolicitudPage />],
    ['/almacen/solicitudes/:id', <SolicitudPage />],
    ['/almacen/kardex/:codigo', <KardexPage />],
    ['/almacen/io', <IOPage />],
  ] as const).map(([path, pagina]) => ({
    path,
    element: (
      <ProtectedRoute roles={ROLES_ALMACEN}>
        <LazyPage>{pagina}</LazyPage>
      </ProtectedRoute>
    ),
  })),
  {
    path: '/cuenta/contrasena',
    element: (
      <ProtectedRoute roles={ROLES_ALMACEN}>
        <ChangePasswordPage />
      </ProtectedRoute>
    ),
  },
  {
    path: '/ayuda',
    element: (
      <ProtectedRoute roles={['ADMINISTRADOR', 'CONTROL_CALIDAD']}>
        <HelpPage />
      </ProtectedRoute>
    ),
  },
  {
    path: '/estado',
    element: (
      <ProtectedRoute>
        <StatusPage />
      </ProtectedRoute>
    ),
  },
  { path: '*', element: <NotFoundPage /> },
])

export function AppRouter() {
  return <RouterProvider router={router} />
}
