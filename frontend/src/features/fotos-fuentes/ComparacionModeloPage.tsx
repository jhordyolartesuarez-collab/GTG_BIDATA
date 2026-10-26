// Vista dedicada de comparación (2026-10-13): para quien revisa y arma los informes de calidad.
// Un modelo a la vez -- modelo, descripción y SKU arriba; a la izquierda TODAS las fotos de
// referencia y a la derecha TODAS las que llegaron en este packing (Producto, Manual,
// Especificaciones y evidencia). Solo lectura: el veredicto se sigue dando en la hoja del visor.
// La misma pantalla vive dentro del menú (`ComparacionModeloPage`) y en una pestaña propia sin
// menú (`ComparacionModeloVentanaPage`, la abre `window.open` sin medidas = pestaña).
import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import * as api from '../../api/fotosFuentes'
import type { CapturaParams, TarjetaCatalogo, TipoFuente } from '../../api/fotosFuentes'
import { CatalogoErrorBlock, useResumenCatalogo } from './CatalogoPackingGrid'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { ImagePreview } from '../../components/images/ImagePreview'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'

type VistaFoto = { grande: string; chica: string; original?: string; nombre?: string }

const TIPOS: { tipo: TipoFuente; titulo: string }[] = [
  { tipo: 'ALLI', titulo: 'Producto' },
  { tipo: 'MAN', titulo: 'Manual' },
  { tipo: 'ESPEC', titulo: 'Especificaciones' },
  { tipo: 'OBS', titulo: 'Evidencia de observación' },
]

function Foto({ src, etiqueta, onAbrir }: { src: string; etiqueta: string; onAbrir: () => void }) {
  return (
    <button type="button" className="flex flex-col gap-1 text-left" aria-label={`Ampliar ${etiqueta}`} onClick={onAbrir}>
      <img
        src={src} alt={etiqueta} loading="lazy" decoding="async"
        className="max-h-[70vh] w-full rounded bg-[var(--color-neutral-bg)] object-contain"
      />
      <span className="text-xs text-[var(--color-text-muted)]">{etiqueta}</span>
    </button>
  )
}

function Seccion({ titulo, total, children }: { titulo: string; total: number; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-2" aria-label={titulo}>
      <h2 className="text-sm font-semibold">{titulo} <span className="font-normal text-[var(--color-text-muted)]">({total})</span></h2>
      {total === 0
        ? <p className="rounded bg-[var(--color-neutral-bg)] p-3 text-sm text-[var(--color-text-muted)]">Sin fotos</p>
        : <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">{children}</div>}
    </section>
  )
}

function Comparacion({ t, prefijo, numero, onVer }: {
  t: TarjetaCatalogo; prefijo: string; numero: string; onVer: (v: VistaFoto) => void
}) {
  const params: CapturaParams = { modo: 'packing', prefijo, numero: Number(numero) }
  const estado = useQuery({
    queryKey: ['fotos-fuentes-estado', params.modo, t.modelo, params.prefijo, params.numero],
    queryFn: () => api.verEstado(params, t.modelo),
  })
  // Un backend sin reiniciar no manda `referencia_vs`: entonces hay a lo sumo la foto de siempre.
  const versionesRef = t.referencia_vs ?? (t.tiene_referencia ? [t.referencia_v] : [])
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <div className="flex flex-col gap-3">
        <Seccion titulo="Referencia" total={versionesRef.length}>
          {versionesRef.map((v, i) => {
            const nombre = `${t.modelo}_referencia${i > 0 ? `_${i + 1}` : ''}`
            return (
              <Foto
                key={i} src={api.fotoReferenciaUrl(t.modelo, true, v, false, i)} etiqueta={`Referencia ${i + 1}`}
                onAbrir={() => onVer({
                  grande: api.fotoReferenciaUrl(t.modelo, true, v, false, i), chica: api.fotoReferenciaUrl(t.modelo, false, v, false, i),
                  original: api.fotoReferenciaUrl(t.modelo, false, v, true, i), nombre,
                })}
              />
            )
          })}
        </Seccion>
      </div>
      <div className="flex flex-col gap-3">
        {estado.isLoading && <LoadingBlock label="Cargando las fotos que llegaron…" />}
        {estado.error && <ErrorBanner error={estado.error} onRetry={() => void estado.refetch()} />}
        {estado.data && TIPOS.map(({ tipo, titulo }) => {
          const versiones = estado.data[tipo]?.versiones ?? []
          return (
            <Seccion key={tipo} titulo={titulo} total={versiones.length}>
              {versiones.map((v, i) => (
                <Foto
                  key={i} src={api.miniaturaUrl(params, t.modelo, tipo, i, v, true)} etiqueta={`${titulo} ${i + 1}`}
                  onAbrir={() => onVer({
                    grande: api.miniaturaUrl(params, t.modelo, tipo, i, v, true), chica: api.miniaturaUrl(params, t.modelo, tipo, i, v),
                    original: api.fotoOriginalUrl(params, t.modelo, tipo, i, v), nombre: `${t.modelo}_${tipo}_${i + 1}`,
                  })}
                />
              ))}
            </Seccion>
          )
        })}
      </div>
    </div>
  )
}

function Vista({ ventana }: { ventana: boolean }) {
  const [searchParams, setSearchParams] = useSearchParams()
  const prefijo = searchParams.get('prefijo') ?? ''
  const numero = searchParams.get('numero') ?? ''
  const todos = searchParams.get('nuevos') !== '1'
  const resumen = useResumenCatalogo(prefijo, numero, todos, searchParams.get('repuestos') === '1')
  const [vista, setVista] = useState<VistaFoto | null>(null)

  const modelos = resumen.modelos
  const modeloUrl = searchParams.get('modelo')
  const indice = Math.max(0, modeloUrl ? modelos.indexOf(modeloUrl) : 0)
  const t = resumen.tarjetas[indice] as TarjetaCatalogo | undefined
  useDocumentTitle(t ? `Comparar -- ${t.modelo}` : 'Comparar fotos')

  const ir = (i: number) => {
    const m = modelos[i]
    if (!m) return
    const p = new URLSearchParams(searchParams)
    p.set('modelo', m)
    setSearchParams(p, { replace: true })
  }
  // ←/→ pasan de modelo, salvo escribiendo en un campo o con la foto ampliada abierta.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (vista || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return
      const activo = document.activeElement
      if (activo instanceof HTMLInputElement || activo instanceof HTMLSelectElement || activo instanceof HTMLTextAreaElement) return
      if (e.key === 'ArrowLeft') ir(indice - 1)
      else if (e.key === 'ArrowRight') ir(indice + 1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  if (!prefijo || !numero) return <p className="text-sm text-[var(--color-text-muted)]">Falta el packing (prefijo/número) en la URL.</p>
  const veredicto = t?.observaciones.veredicto
  const volver = `/fotos-fuentes?modo=packing&prefijo=${encodeURIComponent(prefijo)}&numero=${encodeURIComponent(numero)}${todos ? '' : '&nuevos=1'}`
  const enPestana = `/fotos-fuentes/comparacion/ventana?${searchParams.toString()}`

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="page-title mr-auto">Comparar fotos -- Packing {prefijo}-{numero}</h1>
        {modelos.length > 0 && (
          <>
            <span className="text-sm tabular-nums text-[var(--color-text-muted)]">{indice + 1} de {modelos.length}</span>
            <button type="button" className="btn-secondary" aria-label="Modelo anterior" disabled={indice === 0} onClick={() => ir(indice - 1)}>←</button>
            <button type="button" className="btn-secondary" aria-label="Modelo siguiente" disabled={indice >= modelos.length - 1} onClick={() => ir(indice + 1)}>→</button>
            <select aria-label="Saltar a un modelo" value={t?.modelo ?? ''} onChange={(e) => ir(modelos.indexOf(e.target.value))} className="input-field max-w-48 text-sm">
              {modelos.map((m) => <option key={m} value={m}>{m}</option>)}
            </select>
          </>
        )}
        {/* Sin medidas, `window.open` abre una PESTAÑA (no una ventana emergente). */}
        {!ventana && <button type="button" className="btn-secondary" onClick={() => window.open(enPestana, '_blank')}>Abrir en pestaña propia</button>}
        {ventana
          ? <button type="button" className="btn-secondary" onClick={() => window.close()}>Cerrar</button>
          : <Link className="btn-secondary" to={volver}>Volver</Link>}
      </div>

      {resumen.catalogo.isLoading && <LoadingBlock label="Buscando modelos…" />}
      {resumen.catalogo.error && (
        <CatalogoErrorBlock
          error={resumen.catalogo.error} sinNew={resumen.sinNew} todos={todos} onRetry={() => void resumen.catalogo.refetch()}
          onVerTodos={() => { const p = new URLSearchParams(searchParams); p.delete('nuevos'); setSearchParams(p, { replace: true }) }}
        />
      )}
      {resumen.catalogo.data && !t && <p className="text-sm text-[var(--color-text-muted)]">Sin modelos en este packing.</p>}

      {t && (
        <>
          <header className="card-surface flex flex-col gap-1 p-3">
            <p className="text-lg font-semibold">
              {t.modelo}
              {t.es_new && <span className="ml-2 rounded-full bg-[var(--color-info-bg)] px-2 py-0.5 align-middle text-xs font-medium text-[var(--color-info)]">NEW</span>}
              {veredicto && <span className="ml-2 text-sm font-normal text-[var(--color-text-muted)]">{veredicto === 'CONFORME' ? '✓ Sin observaciones' : '⚠ Con observación'}</span>}
            </p>
            <p className="text-sm">{t.descripcion ?? <span className="text-[var(--color-text-muted)]">Sin descripción</span>}</p>
            <p className="text-sm text-[var(--color-text-muted)]">SKU {t.sku ?? '—'}</p>
            {t.observaciones.chips.length > 0 && (
              <p className="text-sm text-[var(--color-warning)]">{t.observaciones.chips.join(' · ')}{t.observaciones.texto ? ` — ${t.observaciones.texto}` : ''}</p>
            )}
          </header>
          <Comparacion key={t.modelo} t={t} prefijo={prefijo} numero={numero} onVer={setVista} />
        </>
      )}
      {vista && (
        <ImagePreview src={vista.grande} srcInicial={vista.chica} srcOriginal={vista.original} nombre={vista.nombre} onCerrar={() => setVista(null)} />
      )}
    </div>
  )
}

export function ComparacionModeloPage() {
  return <div className="page-shell"><Vista ventana={false} /></div>
}

export function ComparacionModeloVentanaPage() {
  return (
    <div className="min-h-screen bg-[var(--color-bg)] px-4 pb-[calc(0.75rem+env(safe-area-inset-bottom,0px))] pt-[calc(0.75rem+env(safe-area-inset-top,0px))] text-[var(--color-text)]">
      <Vista ventana />
    </div>
  )
}
