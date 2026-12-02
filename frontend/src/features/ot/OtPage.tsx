// Bandeja de las OT de Garantías (2026-11-30, docs/OT_ADJUNTOS.md): el técnico escribe su OT, ve la ficha que
// tiene Garantías y adjunta fotos y videos con la cámara de la app. Todo queda en la bandeja de esa OT hasta
// que Calidad elija; nada se sube a Garantías.
import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/ot'
import { CameraCapture, type GrupoCamara } from '../../components/camera/CameraCapture'
import { describeApiError, EmptyState, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useDebouncedValue } from '../../utils/useDebouncedValue'
import { ReferenciaGarantias } from '../almacen/ReferenciaGarantias'
import { useSubidaOt } from './useSubidaOt'

const GRUPOS: GrupoCamara<'OT'>[] = [{ valor: 'OT', etiqueta: 'Foto o video', video: true }]

/** "3107", "OT3107" u "OT-3107" -> 3107; null mientras todavía no parece un número de OT. */
function leerOt(texto: string): number | null {
  const digitos = texto.replace(/\D/g, '')
  return digitos.length >= 3 && digitos.length <= 10 && Number(digitos) > 0 ? Number(digitos) : null
}

const nuevoId = () => globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`
const plural = (n: number, palabra: string) => `${n} ${palabra}${n === 1 ? '' : 's'}`

export function OtPage() {
  useDocumentTitle('OT: fotos y videos')
  const [params, setParams] = useSearchParams()
  const [texto, setTexto] = useState(params.get('ot') ?? '')
  const ot = leerOt(useDebouncedValue(texto, 400))
  const subida = useSubidaOt()
  const [camara, setCamara] = useState(false)
  const [sinCamara, setSinCamara] = useState(false)

  // La OT queda en la dirección: si Android recarga la pestaña, vuelve a la misma.
  useEffect(() => { if (ot !== null) setParams({ ot: String(ot) }, { replace: true }) }, [ot, setParams])

  const adjuntos = useQuery({
    queryKey: ['ot', ot, 'adjuntos'],
    queryFn: ({ signal }) => api.listarAdjuntos(ot as number, signal),
    enabled: ot !== null,
  })
  const lista = adjuntos.data?.adjuntos ?? []
  const fotos = lista.filter((a) => a.tipo === 'FOTO').length
  const errores = subida.cola.filter((x) => x.estado === 'error')

  const desdeGaleria = (archivos: FileList | null) => {
    if (ot === null || !archivos) return
    for (const f of Array.from(archivos)) void subida.encolar(ot, nuevoId(), f, f.type.startsWith('video/'))
  }

  return (
    <div className="page-shell flex flex-col gap-3">
      <h1 className="page-title">OT: fotos y videos</h1>
      <label className="flex flex-col gap-1 text-xs">Número de OT
        <input type="text" inputMode="numeric" autoFocus className="input-field text-2xl font-bold" placeholder="Ej. 3107"
          value={texto} onChange={(e) => setTexto(e.target.value)} />
      </label>

      {ot !== null && (
        <>
          <ReferenciaGarantias tipo="OT" numero={String(ot)} />
          <button type="button" className="btn-primary w-full py-4 text-lg" onClick={() => { setSinCamara(false); setCamara(true) }}>
            Adjuntar fotos y videos
          </button>
          <label className="btn-secondary w-full cursor-pointer text-center">
            Subir desde la galería
            <input type="file" accept="image/*,video/*" multiple className="sr-only"
              onChange={(e) => { desdeGaleria(e.target.files); e.target.value = '' }} />
          </label>
        </>
      )}
      {sinCamara && (
        <p role="alert" className="text-sm">Este navegador no deja usar la cámara. Usa «Subir desde la galería» o prueba con Chrome.</p>
      )}

      {subida.cola.length > 0 && (
        <div role="status" className="rounded border border-[var(--color-border)] p-2 text-sm">
          {subida.cola.length} por enviar (guardadas en este celular).
          {errores.map((x) => (
            <div key={x.id} className="mt-1 flex flex-wrap items-center gap-2">
              <span className="text-[var(--color-danger)]">OT {x.ot}: {describeApiError(x.error)}</span>
              <button type="button" className="btn-secondary text-sm" onClick={() => subida.reintentar(x.id)}>Reintentar</button>
              <button type="button" className="btn-secondary text-sm" onClick={() => void subida.descartar(x.id)}>Descartar</button>
            </div>
          ))}
        </div>
      )}

      {ot !== null && (
        <section aria-label={`Bandeja de la OT ${ot}`} className="flex flex-col gap-2">
          <h2 className="text-sm font-semibold">En la bandeja: {plural(fotos, 'foto')} · {plural(lista.length - fotos, 'video')}</h2>
          <p className="text-xs text-[var(--color-text-muted)]">
            Quedan aquí hasta que Calidad elija cuáles van al informe. Nada se sube a Garantías.
          </p>
          {adjuntos.isPending ? (
            <LoadingBlock label="Cargando la bandeja…" />
          ) : adjuntos.isError ? (
            <ErrorBanner error={adjuntos.error} onRetry={() => void adjuntos.refetch()} />
          ) : lista.length === 0 ? (
            <EmptyState title="Todavía no hay fotos ni videos" description="Toca «Adjuntar fotos y videos» para empezar." />
          ) : (
            <ul className="grid grid-cols-3 gap-2 sm:grid-cols-5">
              {lista.map((a) => (
                <li key={a.id}>
                  <a href={api.archivoUrl(ot, a.id)} target="_blank" rel="noreferrer"
                    className="flex aspect-square items-center justify-center overflow-hidden rounded border border-[var(--color-border)] text-sm">
                    {a.tipo === 'FOTO'
                      ? <img src={api.miniaturaUrl(ot, a.id)} alt={`Foto ${a.id} de la OT ${ot}`} loading="lazy" className="h-full w-full object-cover" />
                      : <span>▶ Video</span>}
                  </a>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {camara && ot !== null && createPortal(
        <CameraCapture<'OT'>
          grupos={GRUPOS} grupoInicial="OT"
          onCerrar={() => setCamara(false)}
          onNoSoportado={() => { setCamara(false); setSinCamara(true) }}
          onCaptura={({ id, file }) => void subida.encolar(ot, id, file, false)}
          onCorregida={() => { /* sin escáner de hojas: nunca llega */ }}
          onVideo={({ id, blob }) => void subida.encolar(ot, id, blob, true)}
          estadoPorId={subida.estadoPorId(ot)}
          modelo={`OT ${ot}`}
          sinSubir={{ total: subida.cola.length, conError: errores.length > 0 }}
        />,
        document.body,
      )}
    </div>
  )
}
