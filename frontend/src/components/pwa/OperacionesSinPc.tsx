// Operaciones con la PC apagada (2026-12-21; docs/OPERACIONES.md, «Sin PC»): las mismas pantallas, leyendo la copia de
// internet y dejando cada registro en el buzón (`api/operacionesSinPc.ts`). Tiene su propio enrutador porque el de la
// app no está montado mientras no hay servidor.
// ponytail: en memoria, así que «atrás» del celular sale de la app; la flecha de la pantalla sí vuelve a la agenda.
import { lazy, Suspense, useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { MemoryRouter, Navigate, Route, Routes } from 'react-router-dom'
import { CLAVE, usarSinPc } from '../../api/operaciones'
import { resumen, sinPc } from '../../api/operacionesSinPc'
import { fechaCorta } from '../../features/operaciones/comun'
import { LoadingBlock } from '../feedback/StateViews'

const OperacionesPage = lazy(() => import('../../features/operaciones/OperacionesPage').then((m) => ({ default: m.OperacionesPage })))
const RegistroDescargaPage = lazy(() =>
  import('../../features/operaciones/RegistroDescargaPage').then((m) => ({ default: m.RegistroDescargaPage })))

export function OperacionesSinPc() {
  const qc = useQueryClient()
  // Al dibujar y no en un efecto: las pantallas de adentro piden sus datos antes que los efectos de aquí.
  useState(() => usarSinPc(sinPc))
  useEffect(() => {
    usarSinPc(sinPc)
    return () => {
      usarSinPc(null)
      void qc.invalidateQueries({ queryKey: CLAVE })
    }
  }, [qc])
  const q = useQuery({ queryKey: [...CLAVE, 'sin-pc'], queryFn: resumen, refetchInterval: 60_000 })

  return (
    <div className="flex flex-col gap-3">
      {q.data && (
        <p role="status" className="text-sm text-[var(--color-text-muted)]">
          Datos de la PC al {fechaCorta(q.data.copiaDe)}, {q.data.copiaDe.slice(11, 16)}.{' '}
          {q.data.pendientes
            ? <b className="text-[var(--color-warning)]">{q.data.pendientes} registro{q.data.pendientes === 1 ? '' : 's'} en internet; pasa{q.data.pendientes === 1 ? '' : 'n'} a la PC cuando encienda.</b>
            : 'Lo que registres queda en internet y pasa a la PC cuando encienda.'}
        </p>
      )}
      <MemoryRouter initialEntries={['/operaciones/agenda']}>
        <Suspense fallback={<LoadingBlock />}>
          <Routes>
            <Route path="/operaciones" element={<OperacionesPage vista="tablero" />} />
            <Route path="/operaciones/agenda" element={<OperacionesPage vista="agenda" />} />
            <Route path="/operaciones/calidad" element={<OperacionesPage vista="calidad" />} />
            <Route path="/operaciones/:packingId" element={<RegistroDescargaPage />} />
            <Route path="*" element={<Navigate to="/operaciones/agenda" replace />} />
          </Routes>
        </Suspense>
      </MemoryRouter>
    </div>
  )
}
