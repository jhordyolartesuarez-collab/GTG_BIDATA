// Contenido de cada hoja del visor (QC-A, plan de control de calidad sin
// WhatsApp/Word): la MISMA tarjeta Referencia vs Llegó de siempre + el
// veredicto de calidad en la propia hoja -- "✓ Sin observaciones" (CONFORME) en UN toque, o
// "⚠ Observación" que despliega acá mismo los chips, la nota y la foto de
// evidencia, sin abrir CapturaPanel. El estado de fotos (rojo/ámbar/verde) de
// la tarjeta sigue igual y aparte: el veredicto NO lo cambia.
//
// El veredicto se pinta de inmediato en el catálogo en caché (así el sello y
// "N de M revisados" cambian al tocar, sin esperar a Funnel) y, si el servidor
// lo rechaza, se restaura lo anterior y se avisa arriba (`onError`).
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import type {
  CapturaParams, ChipObservacion, EstadoCaptura, Observaciones, TarjetaCatalogo, TipoFuente, Veredicto,
} from '../../api/fotosFuentes'
import { CameraCapture } from '../../components/camera/CameraCapture'
import { GRUPOS_CAMARA, GRUPOS_CON_ESCANER } from './reglasFotos'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { girarMahoraga } from '../../components/feedback/mahoraga'
import { TarjetaComparacion } from './CatalogoPackingGrid'
import { FichaCamara } from './FichaPacking'
import type { ItemVisor } from '../../components/images/VisorImagen'
import { ObservacionChips } from './ObservacionChips'
import type { SubidaEvidencia } from './useSubidaEvidencia'
import { useAvisarRevisando } from './usePackingEnVivo'
import { reducirFoto } from './reducirFoto'
import { BotonOTObservacion } from '../ot-garantias/BotonOTObservacion'
import { useAuth } from '../auth/AuthContext'
import { esSoloLectura } from '../auth/rutas'

// Misma clave (por prefijo) que usan `useResumenCatalogo`/`CatalogoPackingGrid`.
const CLAVE_CATALOGO = ['fotos-fuentes-catalogo-packing']
type CatalogoCache = { tarjetas: TarjetaCatalogo[] } | undefined

function conObservaciones(cache: CatalogoCache, modelo: string, obs: Observaciones): CatalogoCache {
  return cache && { ...cache, tarjetas: cache.tarjetas.map((t) => (t.modelo === modelo ? { ...t, observaciones: obs } : t)) }
}

// Producto (la 1ª es el "Llegó", ver useSubidaEvidencia.ts), Manual y Especificaciones en el desplegable de la
// cámara; Evidencia de la observación aparte, en su propia carpeta OBS. Las reglas de cada tipo y qué
// se espera de cada uno están en reglasFotos.ts.

// Último detalle escrito por motivo, en este dispositivo: se ofrece como sugerencia
// para no volver a escribir lo mismo en el siguiente modelo.
const CLAVE_ULTIMO_DETALLE = 'fotos-fuentes:ultimo-detalle'

function ultimosDetalles(): Record<string, string> {
  try {
    return JSON.parse(localStorage.getItem(CLAVE_ULTIMO_DETALLE) ?? '{}') as Record<string, string>
  } catch {
    return {}
  }
}

const ultimoDetalle = (chip: ChipObservacion): string | undefined => ultimosDetalles()[chip]

function recordarDetalles(nuevos: Record<string, string>) {
  try {
    localStorage.setItem(CLAVE_ULTIMO_DETALLE, JSON.stringify({ ...ultimosDetalles(), ...nuevos }))
  } catch {
    // Sin almacenamiento solo se pierde la sugerencia.
  }
}

interface Envio { veredicto: Veredicto | 'PENDIENTE'; chips: ChipObservacion[]; texto: string; cajas?: api.Cajas; previas: Observaciones }

const ESTILO_SELLO: Record<Veredicto | 'PENDIENTE', { texto: string; clase: string }> = {
  CONFORME: { texto: '✓ SIN OBSERVACIONES', clase: 'border-[var(--color-success)] bg-[var(--color-success-bg)] text-[var(--color-success)]' },
  OBSERVACION: { texto: '⚠ OBSERVACIÓN', clase: 'border-[var(--color-warning)] bg-[var(--color-warning-bg)] text-[var(--color-warning)]' },
  PENDIENTE: { texto: 'PENDIENTE DE REVISIÓN', clase: 'border-dashed border-[var(--color-border)] text-[var(--color-text-muted)]' },
}

function fechaCorta(iso: string | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  return Number.isNaN(d.getTime())
    ? ''
    : d.toLocaleString('es', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

const num = (n: number | null | undefined) => (n == null ? null : n.toLocaleString('es', { maximumFractionDigits: 3 }))

/** Lo que dice importaciones del modelo en este packing (hoja GNRL del Excel DESCARGA CONTENEDORES). */
function textoImportacion(i: NonNullable<TarjetaCatalogo['importacion']>) {
  const lwh = i.largo != null && i.ancho != null && i.alto != null ? `${num(i.largo)} × ${num(i.ancho)} × ${num(i.alto)} cm` : null
  return [
    i.cantidad != null ? `${num(i.cantidad)} ${i.unidad ?? ''}`.trim() : null,
    i.cajas != null ? `${num(i.cajas)} cajas${i.por_caja ? ` de ${num(i.por_caja)}` : ''}` : null,
    lwh,
    i.peso_unidad != null ? `${num(i.peso_unidad)} kg/und` : null,
    i.peso_caja ? `${num(i.peso_caja)} kg/caja` : null,
  ].filter(Boolean).join(' · ')
}

interface ValoresMedidas { peso: string; medidas: string }

const RE_PESO = /^(\d+([.,]\d+)?)?$/
const RE_MEDIDAS = /^(\d+([.,]\d+)?(\s*[xX×*]\s*\d+([.,]\d+)?){2})?$/
/** Vacío o completo. A medio escribir ("40 x 30") no se envía; las reglas las decide el servidor. */
const sePuedeGuardar = (v: ValoresMedidas) => RE_PESO.test(v.peso.trim()) && RE_MEDIDAS.test(v.medidas.trim())
const ESPERA_GUARDADO_MS = 800

// Medidas y peso del modelo -> Excel del packing y Excel de importaciones (lo hace el servidor al guardar).
// 2026-12-12: se guarda solo, al dejar de escribir o al salir del campo. Lo propuesto de otro packing no se
// guarda hasta que calidad lo confirma o lo corrige.
function MedidasForm({ t, params, onError }: { t: TarjetaCatalogo; params: CapturaParams; onError: (modelo: string, error: unknown, que?: string) => void }) {
  const qc = useQueryClient()
  // Sin medir en este packing pero sí en otro: se propone esa medida.
  const previa = t.medidas?.registrado_por ? null : t.medidas_previas
  const [borrador, setBorrador] = useState<ValoresMedidas | null>(null)
  const v = borrador ?? {
    peso: String(t.medidas?.peso_kg ?? previa?.peso_kg ?? ''), medidas: t.medidas?.medidas ?? previa?.medidas ?? '',
  }
  const enviado = useRef<string | null>(null) // salir del campo y la espera no mandan lo mismo dos veces
  const guardar = useMutation({
    meta: { visto: true },
    scope: { id: `medidas-${t.modelo}` }, // de a una y en orden: la última escrita es la que queda
    mutationFn: (x: ValoresMedidas) => api.guardarMedidas(params, t.modelo, { peso_kg: x.peso, medidas: x.medidas }),
    onSuccess: (estado: EstadoCaptura, x) => {
      qc.setQueriesData<CatalogoCache>({ queryKey: CLAVE_CATALOGO }, (c) =>
        c && { ...c, tarjetas: c.tarjetas.map((y) => (y.modelo === t.modelo ? { ...y, medidas: estado.medidas } : y)) })
      setBorrador((b) => (b && JSON.stringify(b) !== JSON.stringify(x) ? b : null)) // lo escrito mientras tanto se queda
      girarMahoraga({ discreta: true })
    },
    onError: (error) => onError(t.modelo, error, 'las medidas'),
    onSettled: () => { enviado.current = null },
  })
  const enviar = (x: ValoresMedidas | null) => {
    if (!x || !sePuedeGuardar(x) || enviado.current === JSON.stringify(x)) return
    enviado.current = JSON.stringify(x)
    guardar.mutate(x)
  }
  useEffect(() => {
    if (!borrador) return
    const espera = setTimeout(() => enviar(borrador), ESPERA_GUARDADO_MS)
    return () => clearTimeout(espera)
    // Solo lo escrito arma la espera: si el guardado falla no se reintenta solo.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [borrador])
  const campo = (clave: keyof ValoresMedidas) => ({
    type: 'text', className: 'input-field text-base', value: v[clave],
    onChange: (e: { target: { value: string } }) => setBorrador({ ...v, [clave]: e.target.value }),
    onBlur: () => enviar(borrador),
  })
  return (
    <>
    {t.importacion && (
      <p className="text-sm"><span className="font-semibold">Importaciones:</span> {textoImportacion(t.importacion)}</p>
    )}
    <details className="visor-no-imprimir rounded-md border border-[var(--color-border)] p-3" open={Boolean(t.medidas?.registrado_por || previa)}>
      <summary className="cursor-pointer text-sm font-semibold">
        Medidas y peso{t.medidas?.registrado_por ? ' ✓' : ''}
      </summary>
      {previa && !borrador && (
        <p className="mt-2 flex flex-wrap items-center gap-2 text-xs text-[var(--color-info)]">
          Ya medido en {previa.origen}{previa.registrado_por ? ` (${previa.registrado_por})` : ''}. Confírmalo o corrígelo.
          <button type="button" className="btn-secondary text-xs" disabled={guardar.isPending} onClick={() => enviar(v)}>✓ Confirmar</button>
        </p>
      )}
      {/* `minmax(0,…)` y `min-w-0`: un campo de texto trae su propio ancho y, sin esto, el peso se salía de la hoja. */}
      <div className="mt-2 grid grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)] items-end gap-2">
        <label className="flex min-w-0 flex-col gap-1 text-xs">
          Medidas (cm): largo x ancho x alto
          <input {...campo('medidas')} placeholder="40 x 30 x 20" />
        </label>
        <label className="flex min-w-0 flex-col gap-1 text-xs">
          Peso (kg)
          <input {...campo('peso')} inputMode="decimal" />
        </label>
      </div>
      <p className="mt-1 text-xs text-[var(--color-text-muted)]" role="status">
        {guardar.isPending ? 'Guardando…'
          : borrador && !sePuedeGuardar(borrador) ? 'Se guarda solo al completar largo x ancho x alto.'
          : guardar.isError && borrador ? (
            <span className="text-[var(--color-danger)]">
              No se guardó. <button type="button" className="underline" onClick={() => enviar(borrador)}>Reintentar</button>
            </span>
          ) : guardar.isSuccess && !borrador ? 'Guardado ✓' : 'Se guarda solo.'}
      </p>
    </details>
    </>
  )
}

export function HojaRevision({
  t, prefijo, numero, params, altoImagen, mostrarBadgeNew, subida, onAbrir, onVerGrande, onRevisado, onError, revisando,
}: {
  t: TarjetaCatalogo; prefijo: string; numero: string; params: CapturaParams
  altoImagen: string; mostrarBadgeNew: boolean; subida: SubidaEvidencia
  onAbrir: (modelo: string) => void
  onVerGrande: (items: ItemVisor[], inicio: number) => void
  /** Ya se guardó (o se está guardando) un veredicto de ESTE modelo: la página avanza a la siguiente pendiente. */
  onRevisado: (modelo: string) => void
  onError: (modelo: string, error: unknown, que?: string) => void
  /** Otros usuarios con este modelo abierto ahora (tiempo real). */
  revisando?: string[]
}) {
  const qc = useQueryClient()
  const confirm = useConfirm()
  const soloLectura = esSoloLectura(useAuth().user?.role)
  const obs = t.observaciones
  const veredicto = obs.veredicto
  const [abierta, setAbierta] = useState(false)
  const [chips, setChips] = useState<ChipObservacion[]>(obs.chips)
  const [texto, setTexto] = useState(obs.texto)
  const [detalles, setDetalles] = useState<Partial<Record<ChipObservacion, string>>>(obs.detalles ?? {})
  const motivoFoto = useRef<ChipObservacion | undefined>(undefined)
  const [revisadas, setRevisadas] = useState(String(obs.cajas_revisadas ?? ''))
  const [conObs, setConObs] = useState(String(obs.cajas_con_observacion ?? ''))
  // Grupo con el que abre la cámara (null = cerrada); el input de respaldo sube al mismo.
  const [camara, setCamara] = useState<{ grupo: TipoFuente; video: boolean } | null>(null)
  const grupoArchivo = useRef<TipoFuente>('ALLI')
  const [camaraNoSoportada, setCamaraNoSoportada] = useState(false)
  const archivoRef = useRef<HTMLInputElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)
  // Con el panel de observación abierto, los demás ven que este modelo lo está revisando alguien.
  useAvisarRevisando(prefijo, numero, t.modelo, abierta)

  const guardar = useMutation({
    meta: { visto: true },
    mutationFn: (v: Envio) => api.guardarVeredicto(params, t.modelo, v.veredicto, v.chips, v.texto, v.cajas),
    onSuccess: (estado: EstadoCaptura) => {
      // Lo que devuelve el servidor manda: trae el revisor de la SESIÓN y la hora UTC.
      qc.setQueriesData<CatalogoCache>({ queryKey: CLAVE_CATALOGO }, (c) => conObservaciones(c, t.modelo, estado.observaciones))
      qc.setQueryData(['fotos-fuentes-estado', params.modo, t.modelo, params.prefijo, params.numero], estado)
      girarMahoraga({ discreta: true })
    },
    onError: (error, v) => {
      qc.setQueriesData<CatalogoCache>({ queryKey: CLAVE_CATALOGO }, (c) => conObservaciones(c, t.modelo, v.previas))
      onError(t.modelo, error)
    },
  })

  const revisar = (nuevo: Veredicto | 'PENDIENTE', chipsNuevos: ChipObservacion[], textoNuevo: string, cajas?: api.Cajas) => {
    qc.setQueriesData<CatalogoCache>(
      { queryKey: CLAVE_CATALOGO },
      (c) => conObservaciones(c, t.modelo, {
        chips: chipsNuevos, texto: textoNuevo, veredicto: nuevo === 'PENDIENTE' ? undefined : nuevo, detalles: cajas?.detalles,
        cajas_revisadas: Number(cajas?.cajas_revisadas) || undefined,
        cajas_con_observacion: Number(cajas?.cajas_con_observacion) || undefined,
      }),
    )
    setAbierta(false)
    guardar.mutate({ veredicto: nuevo, chips: chipsNuevos, texto: textoNuevo, cajas, previas: obs })
    if (nuevo !== 'PENDIENTE') onRevisado(t.modelo)
  }

  // Revisión hecha por error (p. ej. de prueba): el modelo vuelve a pendiente.
  const quitarRevision = async () => {
    const ok = await confirm('Se borra la revisión de este modelo (motivos, nota y quién revisó) y vuelve a pendiente.', {
      textoConfirmar: 'Quitar revisión',
    })
    if (ok) revisar('PENDIENTE', [], '')
  }

  const conforme = async () => {
    // Único caso con confirmación: pasar de OBSERVACIÓN a conforme borra motivos y nota.
    if (veredicto === 'OBSERVACION') {
      const ok = await confirm('Esta hoja tiene una observación. Marcarla sin observaciones borra los motivos y la nota.', {
        textoConfirmar: 'Sin observaciones',
      })
      if (!ok) return
    }
    revisar('CONFORME', [], '')
  }

  const abrirObservacion = () => {
    if (abierta) { setAbierta(false); return }
    setChips(obs.chips)
    setTexto(obs.texto)
    setDetalles(obs.detalles ?? {})
    setRevisadas(String(obs.cajas_revisadas ?? ''))
    setConObs(String(obs.cajas_con_observacion ?? ''))
    setAbierta(true)
    // El panel queda debajo de los botones, a veces fuera de pantalla: se trae a la vista.
    requestAnimationFrame(() => panelRef.current?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' }))
  }

  const abrirCamara = (grupo: TipoFuente, motivo?: ChipObservacion, video = false) => {
    grupoArchivo.current = grupo
    motivoFoto.current = motivo
    // Chequeo SÍNCRONO dentro del gesto del click (mismo motivo que en CapturaPanel).
    if (!navigator.mediaDevices?.getUserMedia) {
      setCamaraNoSoportada(true)
      archivoRef.current?.click()
      return
    }
    setCamara({ grupo, video })
  }

  const alternar = (chip: ChipObservacion) =>
    setChips((prev) => (prev.includes(chip) ? prev.filter((c) => c !== chip) : [...prev, chip]))

  const sello = ESTILO_SELLO[veredicto ?? 'PENDIENTE']
  // Todas las fotos de Referencia del modelo, en el orden de la pasarela del catálogo (un backend sin
  // reiniciar no manda `referencia_vs`: entonces hay a lo sumo la de siempre).
  const versionesReferencia = t.referencia_vs ?? (t.tiene_referencia ? [t.referencia_v] : [])
  const fotosReferencia = versionesReferencia.map((v, i) => api.fotoReferenciaUrl(t.modelo, true, v, false, i))
  const enCola = subida.cola.filter((f) => f.modelo === t.modelo)
  // El conteo se refresca cuando terminan de subir las fotos (useSubidaEvidencia).
  const faltan = Math.max(0, api.MIN_FOTOS_VEREDICTO - t.fotos_packing)
  const conError = enCola.find((f) => f.estado === 'error')
  const hayVideoEnCola = enCola.some((f) => f.video)
  const cuando = fechaCorta(obs.revisado_at)

  // MARKETING: la tarjeta con sus fotos y el veredicto, sin nada que escriba.
  if (soloLectura) {
    return (
      <TarjetaComparacion
        t={t} prefijo={prefijo} numero={numero} mostrarBadgeNew={mostrarBadgeNew}
        altoImagen={altoImagen} onVerGrande={onVerGrande} cargaInmediata revisando={revisando}
      />
    )
  }

  return (
    <div className="flex flex-col gap-3">
      <TarjetaComparacion
        t={t} prefijo={prefijo} numero={numero} mostrarBadgeNew={mostrarBadgeNew}
        altoImagen={altoImagen} onAbrir={onAbrir} onVerGrande={onVerGrande} cargaInmediata
        revisando={revisando} mostrarVeredicto={false}
      />

      <div role="status" aria-label="Veredicto de calidad" data-veredicto={veredicto ?? 'PENDIENTE'} className={`rounded-md border-2 px-3 ${veredicto ? 'py-2' : 'py-1'} ${sello.clase}`}>
        <div className="flex items-center justify-between gap-2">
          {/* Pendiente es lo normal al abrir una hoja: una línea discreta; el sello grande queda para cuando hay veredicto. */}
          <p className={`${veredicto ? 'text-base' : 'text-xs'} font-bold tracking-wide`}>{sello.texto}</p>
          {veredicto && (
            <button type="button" className="btn-secondary visor-no-imprimir text-xs" onClick={() => void quitarRevision()}>
              {veredicto === 'OBSERVACION' ? 'Quitar observación' : 'Quitar revisión'}
            </button>
          )}
        </div>
        {veredicto && (obs.revisado_por || cuando) && (
          <p className="text-xs">Revisó {obs.revisado_por ?? '…'}{cuando ? ` · ${cuando}` : ''}</p>
        )}
        {veredicto === 'OBSERVACION' && obs.texto && <p className="mt-1 text-sm text-[var(--color-text)]">{obs.texto}</p>}
        {veredicto === 'OBSERVACION' && obs.chips.filter((c) => obs.detalles?.[c]).map((c) => (
          <p key={c} className="mt-1 text-sm text-[var(--color-text)]">{c}: {obs.detalles?.[c]}</p>
        ))}
        {veredicto === 'OBSERVACION' && api.textoCajas(obs) && <p className="text-xs">En {api.textoCajas(obs)}</p>}
      </div>

      {/* 2026-12-01: la observación se vuelve una OT real en Garantías (reemplaza a los casos; docs/OT_GARANTIAS.md). */}
      <BotonOTObservacion t={t} prefijo={params.prefijo ?? prefijo} numero={params.numero ?? Number(numero)} />

      {/* Alto mínimo en línea: `.btn-*` fija `min-h-11` sin @layer y una utilidad no lo pisa; con el zoom de la hoja hace falta más para que el dedo acierte. */}
      <div className="visor-no-imprimir flex gap-2">
        <button
          type="button" className="btn-primary flex-[1.3] whitespace-nowrap px-2" style={{ minHeight: '3rem' }}
          aria-pressed={veredicto === 'CONFORME'} disabled={faltan > 0} onClick={() => void conforme()}
        >
          ✓ Sin observaciones
        </button>
        <button
          type="button" className={`btn-secondary flex-1 whitespace-nowrap px-2 ${abierta || veredicto === 'OBSERVACION' ? 'bg-[var(--color-warning-bg)]' : ''}`}
          style={{ minHeight: '3rem' }} aria-expanded={abierta} onClick={abrirObservacion}
        >
          ⚠ Observación
        </button>
        <button
          type="button" className="btn-secondary px-1" style={{ minHeight: '3rem', minWidth: '2.75rem', fontSize: '1.3rem' }}
          aria-label="Tomar foto del producto" onClick={() => abrirCamara('ALLI')}
        >
          📷
        </button>
      </div>
      {faltan > 0 && enCola.length === 0 && (
        <p className="visor-no-imprimir text-sm text-[var(--color-warning)]">
          Faltan {faltan} foto{faltan === 1 ? '' : 's'} de Producto, Manual o Especificaciones para revisar este modelo
          (mínimo {api.MIN_FOTOS_VEREDICTO}).
        </p>
      )}

      {abierta && (
        <div ref={panelRef} role="group" aria-label="Observación" className="section-enter visor-no-imprimir flex flex-col gap-2 rounded-md border border-[var(--color-border)] p-3">
          <ObservacionChips chips={chips} onAlternar={alternar} />
          {/* Una línea y un 📷 por motivo marcado: cada área lee lo suyo y cada foto
           * queda con su motivo. El micrófono del teclado dicta la línea. */}
          {chips.map((chip) => {
            const ultimo = ultimoDetalle(chip)
            return (
              <div key={chip} className="flex flex-col gap-1">
                <div className="flex items-center gap-2">
                  <input
                    aria-label={`Detalle de ${chip}`} placeholder={`${chip}: detalle (opcional)`} maxLength={200}
                    value={detalles[chip] ?? ''} onChange={(e) => setDetalles((d) => ({ ...d, [chip]: e.target.value }))}
                    className="input-field min-w-0 flex-1 text-base"
                  />
                  <button
                    type="button" className="btn-secondary" aria-label={`Foto de evidencia de ${chip}`}
                    onClick={() => abrirCamara('OBS', chip)}
                  >
                    📷
                  </button>
                </div>
                {!detalles[chip] && ultimo && (
                  <button
                    type="button" className="btn-secondary self-start text-xs"
                    onClick={() => setDetalles((d) => ({ ...d, [chip]: ultimo }))}
                  >
                    ↺ {ultimo}
                  </button>
                )}
              </div>
            )
          })}
          {/* Nota general de revisiones anteriores: se conserva mientras tenga texto. */}
          {texto && (
            <textarea
              aria-label="Detalle de la observación" value={texto} onChange={(e) => setTexto(e.target.value)}
              maxLength={500} rows={2} className="input-field w-full text-base"
            />
          )}
          {/* Varias cajas del mismo modelo: en cuántas estaba el problema (solo para los informes). */}
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <label className="flex items-center gap-1">
              Cajas revisadas
              <input
                type="number" inputMode="numeric" min={1} max={999} value={revisadas}
                onChange={(e) => setRevisadas(e.target.value)} className="input-field w-20 text-base"
              />
            </label>
            <label className="flex items-center gap-1">
              Con observación
              <input
                type="number" inputMode="numeric" min={1} max={999} value={conObs}
                onChange={(e) => setConObs(e.target.value)} className="input-field w-20 text-base"
              />
            </label>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary" onClick={() => abrirCamara('OBS')}>📷 Foto de evidencia</button>
            <button type="button" className="btn-secondary" onClick={() => abrirCamara('OBS', undefined, true)}>🎥 Video de evidencia</button>
            <button
              type="button" className="btn-primary" disabled={chips.length === 0 || faltan > 0}
              onClick={() => {
                const elegidos = Object.fromEntries(
                  chips.map((c) => [c, (detalles[c] ?? '').trim()] as const).filter(([, v]) => v),
                )
                recordarDetalles(elegidos)
                revisar('OBSERVACION', chips, texto, { cajas_revisadas: revisadas, cajas_con_observacion: conObs, detalles: elegidos })
              }}
            >
              Guardar observación
            </button>
          </div>
          {chips.length === 0 && <p className="text-xs text-[var(--color-text-muted)]">Elegí al menos un motivo.</p>}
        </div>
      )}

      <MedidasForm t={t} params={params} onError={onError} />

      {enCola.length > 0 && (
        <div className="visor-no-imprimir flex flex-wrap items-center gap-2 text-sm" role="status" aria-label="Fotos en camino">
          {conError ? (
            <>
              <span className="text-[var(--color-danger)]">
                No se pudo subir una foto{conError.error instanceof Error ? `: ${conError.error.message}` : '.'}
              </span>
              <button type="button" className="btn-secondary" onClick={() => subida.reintentar(conError.id)}>Reintentar</button>
              <button type="button" className="btn-secondary" onClick={() => subida.descartar(conError.id)}>Descartar</button>
            </>
          ) : (
            <span className="text-[var(--color-text-muted)]">
              {enCola.some((f) => (f.intentos ?? 0) > 0)
                ? 'Sin buena conexión: reintentando solo. Las fotos están guardadas en el celular.'
                : hayVideoEnCola
                ? `Subiendo ${enCola.length} archivo${enCola.length === 1 ? '' : 's'} (los videos tardan más)…`
                : `Subiendo ${enCola.length} foto${enCola.length === 1 ? '' : 's'}…`}
            </span>
          )}
        </div>
      )}
      {camaraNoSoportada && (
        <p className="visor-no-imprimir text-sm text-[var(--color-text-muted)]">
          No se pudo abrir la cámara integrada -- se usa la cámara del sistema.
        </p>
      )}

      <input
        ref={archivoRef} type="file" accept="image/*" capture="environment" multiple hidden
        onChange={(e) => {
          const files = Array.from(e.target.files ?? [])
          const grupo = grupoArchivo.current
          const motivo = grupo === 'OBS' ? motivoFoto.current : undefined
          e.target.value = ''
          void (async () => {
            // De a una y en orden, cada una reducida antes de entrar a la cola (ver `reducirFoto`).
            for (const file of files) subida.encolar(t.modelo, Math.random().toString(36).slice(2), await reducirFoto(file), grupo, motivo)
          })()
        }}
      />
      {camara && createPortal(
        // Fuera de la columna con `zoom`: si no, la cámara saldría escalada con la hoja.
        <CameraCapture<TipoFuente>
          grupos={GRUPOS_CAMARA} grupoInicial={camara.grupo} escaneable={GRUPOS_CON_ESCANER} empezarEnVideo={camara.video}
          onCerrar={() => setCamara(null)}
          onNoSoportado={() => { setCamara(null); setCamaraNoSoportada(true); archivoRef.current?.click() }}
          onCaptura={({ id, file, grupo, esperaCorregida }) => subida.encolar(t.modelo, id, file, grupo, grupo === 'OBS' ? motivoFoto.current : undefined, esperaCorregida)}
          onCorregida={subida.adjuntarCorregida}
          onVideo={({ id, blob, grupo }) => subida.encolarVideo(t.modelo, id, blob, grupo)}
          estadoPorId={subida.estadoPorId(t.modelo)}
          onReordenar={(id, pasos) => { subida.reordenar(id, pasos).catch((e) => onError(t.modelo, e)) }}
          onBorrar={(id) => { subida.borrar(id).catch((e) => onError(t.modelo, e)) }}
          ficha={<FichaCamara modelo={t.modelo} esNew={t.es_new} />}
          referencias={fotosReferencia}
          modelo={t.modelo}
          descripcion={t.descripcion}
          sinSubir={{ total: subida.cola.length, conError: subida.cola.some((f) => f.estado === 'error') }}
        />,
        document.querySelector('.visor-marco') ?? document.body,
      )}
    </div>
  )
}
