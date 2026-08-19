import { lazy, Suspense } from 'react'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'
import { LoginPage } from '../features/auth/LoginPage'
import { ProtectedRoute } from '../features/auth/ProtectedRoute'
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
import { HelpPage } from '../features/help/HelpPage'
import { StatusPage } from '../features/settings/StatusPage'
import { NotFoundPage } from '../pages/NotFoundPage'
import { LoadingBlock } from '../components/feedback/StateViews'

// Cargadas de forma diferida (React.lazy): son las 3 únicas páginas que
// importan AG Grid Community (~460 KB gzip) -- así el bundle principal
// (login/dashboard/búsqueda/historial) no paga ese costo si el usuario nunca
// entra a Editar en grilla/Agregar/Híbrido en esa sesión.
const EditGridPage = lazy(() => import('../features/products/EditGridPage').then((m) => ({ default: m.EditGridPage })))
const AddProductsPage = lazy(() =>
  import('../features/add/AddProductsPage').then((m) => ({ default: m.AddProductsPage })),
)
const HybridPage = lazy(() => import('../features/hybrid/HybridPage').then((m) => ({ default: m.HybridPage })))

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
    path: '/buscar',
    element: (
      <ProtectedRoute>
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
    path: '/ficha',
    element: (
      <ProtectedRoute>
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
    // No usa AG Grid (la comparación es una tabla simple ya paginada por el
    // backend), así que no necesita carga diferida.
    path: '/actualizar-data',
    element: (
      <ProtectedRoute>
        <ActualizarDataPage />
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
    path: '/ayuda',
    element: (
      <ProtectedRoute>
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
