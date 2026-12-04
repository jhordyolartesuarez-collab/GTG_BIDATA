// Ficha técnica del modelo mientras se revisa un packing (2026-12-04, pedido de Jhordy): para todos
// los que revisan packings, en solo lectura, en la tarjeta (Referencia | Llegó | Ficha) y dentro de
// la cámara. Es la MISMA ficha de /ficha (`TechnicalSheetPreview` sin `edicion`); nada se guarda.
// Un modelo sin ficha (NEW) no deja un hueco: la rueda de Mahoraga gira con una frase.
import { useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import { RuedaMahoraga } from '../../components/feedback/MahoragaWheel'
import { ErrorBanner } from '../../components/feedback/StateViews'
import { TechnicalSheetPreview } from '../../components/technical-sheet/TechnicalSheetPreview'
import { buildTechnicalSheetData, productToLogicalRecord } from '../../utils/technicalSheetMapping'
import { animar } from '../../utils/movimiento'

const FRASES_SIN_FICHA = [
  'Adaptándose a este modelo…',
  'Tan nuevo que ni la ficha lo conoce',
  'Tus fotos le dan su ficha',
  'Vuelve cuando tenga ficha',
  'Adaptación completa: 0 %',
]

function useFicha(modelo: string, activa = true) {
  return useQuery({
    queryKey: ['fotos-fuentes-ficha', modelo],
    queryFn: ({ signal }) => api.fichaPacking(modelo, signal),
    enabled: activa,
    staleTime: 5 * 60_000,
  })
}

/** El easter egg: cada toque gira la rueda y cambia la frase. */
export function SinFicha({ grande = false }: { grande?: boolean }) {
  const [giros, setGiros] = useState(0)
  const ruedaRef = useRef<HTMLSpanElement>(null)
  const girar = () => {
    if (ruedaRef.current) animar(ruedaRef.current, [{ transform: 'rotate(0deg)' }, { transform: 'rotate(405deg)' }], 900)
    setGiros((g) => g + 1)
  }
  return (
    <button
      type="button" onClick={girar} aria-label="Modelo nuevo: todavía no tiene ficha técnica"
      className={`flex w-full flex-col items-center justify-center gap-1 rounded bg-[#0f172a] text-center text-[var(--color-accent-gold)] ${grande ? 'gap-3 p-6' : 'h-full p-1'}`}
    >
      <span ref={ruedaRef} className="inline-flex"><RuedaMahoraga tamano={grande ? 96 : 40} /></span>
      <span aria-live="polite" className={`${grande ? 'text-base font-semibold' : 'text-[11px] leading-tight'} text-[#fde68a]`}>
        {FRASES_SIN_FICHA[giros % FRASES_SIN_FICHA.length]}
      </span>
    </button>
  )
}

/** Tercera miniatura de la tarjeta, junto a Referencia y Llegó. Tocarla abre la ficha completa. */
export function MiniaturaFicha({ modelo, esNew, altoImagen }: { modelo: string; esNew: boolean; altoImagen: string }) {
  const [abierta, setAbierta] = useState(false)
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <span className="text-xs text-[var(--color-text-muted)]">Ficha</span>
      <div className={altoImagen}>
        {esNew ? <SinFicha /> : (
          <button
            type="button" onClick={() => setAbierta(true)} aria-label="Ver ficha técnica"
            className="flex h-full w-full flex-col gap-1.5 rounded border border-[var(--color-border)] bg-white p-2 text-left"
          >
            <span className="h-1.5 w-3/4 rounded bg-[var(--color-info)]" />
            {[90, 80, 85, 60].map((w) => <span key={w} className="h-1 rounded bg-[var(--color-border)]" style={{ width: `${w}%` }} />)}
            <span className="mt-auto text-[11px] text-[var(--color-info)]">Tocar para abrir</span>
          </button>
        )}
      </div>
      {abierta && <VisorFicha modelo={modelo} onCerrar={() => setAbierta(false)} />}
    </div>
  )
}

/** La ficha completa a pantalla entera, fuera de la hoja (que puede tener `zoom`). */
function VisorFicha({ modelo, onCerrar }: { modelo: string; onCerrar: () => void }) {
  const q = useFicha(modelo)
  const producto = q.data?.producto
  let contenido
  if (producto) {
    const registro = productToLogicalRecord(producto)
    contenido = (
      <TechnicalSheetPreview
        productos={[{ id: modelo, etiqueta: `${producto.modelo} — ${producto.descripcion ?? ''}`, actual: buildTechnicalSheetData((l) => registro[l]) }]}
        vistaInicial="ACTUAL" modoInicial="FICHA_LIMPIA" onClose={onCerrar}
      />
    )
  } else {
    contenido = (
      <div role="dialog" aria-modal="true" aria-label={`Ficha de ${modelo}`} className="fixed inset-0 z-40 flex flex-col items-center justify-center gap-4 bg-black/80 p-4">
        <div className="w-full max-w-sm">
          {q.isLoading ? <p className="text-center text-white">Cargando ficha…</p>
            : q.error ? <ErrorBanner error={q.error} onRetry={() => void q.refetch()} />
              : <SinFicha grande />}
        </div>
        <button type="button" className="btn-secondary" onClick={onCerrar}>Cerrar</button>
      </div>
    )
  }
  // Dentro del visor en pantalla completa (`.visor-marco`), como la cámara: si no, no se vería.
  return createPortal(contenido, document.querySelector('.visor-marco') ?? document.body)
}

/** Lo que va en el panel de la cámara: los datos para comparar con la placa o la caja. */
export function FichaCamara({ modelo, esNew }: { modelo: string; esNew: boolean }) {
  const q = useFicha(modelo, !esNew)
  const producto = q.data?.producto
  if (esNew || (q.isSuccess && !producto)) return <SinFicha grande />
  if (q.isLoading) return <p className="p-3 text-sm">Cargando ficha…</p>
  if (!producto) return <p className="p-3 text-sm">No se pudo cargar la ficha.</p>
  const registro = productToLogicalRecord(producto)
  const ficha = buildTechnicalSheetData((l) => registro[l])
  const filas = [
    ...ficha.especificaciones.map((e) => [e.campo, e.valor]),
    ...ficha.caracteristicas.map((c) => [c.carac, c.valor]),
  ].filter(([k, v]) => k.trim() && v.trim())
  return (
    <div className="flex flex-col gap-1 p-2 text-sm">
      <p className="text-xs text-black/60">Compara cada dato con la placa o la caja. Solo lectura.</p>
      {filas.length === 0 && <p>La ficha de este modelo todavía no tiene especificaciones.</p>}
      <dl className="m-0">
        {filas.map(([k, v], i) => (
          <div key={i} className="flex justify-between gap-3 border-b border-black/10 py-1">
            <dt className="text-black/60">{k}</dt>
            <dd className="m-0 text-right font-semibold">{v}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}
