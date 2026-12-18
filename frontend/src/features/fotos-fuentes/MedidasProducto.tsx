// Medidas y peso del modelo -> Excel del packing y Excel de importaciones (lo hace el servidor al guardar).
// Lo propuesto de otro packing no se guarda hasta que calidad lo confirma o lo corrige.
//
// 2026-12-12: un producto puede venir en varias cajas (p. ej. un Fender en 4). Cada una lleva su nombre, sus fotos,
// sus medidas y su peso; el peso del producto es la suma. Las fotos van al grupo Producto como siempre
// (cuentan para la revisión y salen en los informes): la caja solo recuerda cuáles son suyas.
import { useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import type { CapturaParams, EstadoCaptura, TarjetaCatalogo } from '../../api/fotosFuentes'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { useGuardadoSolo } from './useGuardadoSolo'

interface Valores { peso: string; medidas: string }
interface Caja extends Valores { id: string; nombre: string }

const RE_PESO = /^(\d+([.,]\d+)?)?$/
const RE_MEDIDAS = /^(\d+([.,]\d+)?(\s*[xX×*]\s*\d+([.,]\d+)?){2})?$/
/** Vacío o completo. A medio escribir ("40 x 30") no se envía; las reglas las decide el servidor. */
const sePuedeGuardar = (v: Valores) => RE_PESO.test(v.peso.trim()) && RE_MEDIDAS.test(v.medidas.trim())

const cajaNueva = (v: Partial<Caja> = {}): Caja => ({ id: Math.random().toString(36).slice(2, 10), nombre: '', peso: '', medidas: '', ...v })

function Campos({ valor, cambiar, salir }: { valor: Valores; cambiar: (v: Valores) => void; salir: () => void }) {
  const campo = (clave: keyof Valores) => ({
    type: 'text', className: 'input-field text-base', value: valor[clave], onBlur: salir,
    onChange: (e: { target: { value: string } }) => cambiar({ ...valor, [clave]: e.target.value }),
  })
  // `minmax(0,…)` y `min-w-0`: un campo de texto trae su propio ancho y, sin esto, el peso se salía de la hoja.
  return (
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
  )
}

export function MedidasProducto({ t, params, onError, onFotoCaja, urlFoto }: {
  t: TarjetaCatalogo
  params: CapturaParams
  onError: (modelo: string, error: unknown, que?: string) => void
  /** Abrir la cámara para la foto de ESA caja. */
  onFotoCaja: (caja: string) => void
  /** Miniatura de la foto `i` de Producto. */
  urlFoto: (i: number) => string
}) {
  const qc = useQueryClient()
  const confirm = useConfirm()
  // Sin medir en este packing pero sí en otro: se propone esa medida.
  const previa = t.medidas?.registrado_por ? null : t.medidas_previas
  const alGuardar = (estado: EstadoCaptura) =>
    qc.setQueriesData<{ tarjetas: TarjetaCatalogo[] }>({ queryKey: ['fotos-fuentes-catalogo-packing'] }, (c) =>
      c && { ...c, tarjetas: c.tarjetas.map((y) => (y.modelo === t.modelo ? { ...y, medidas: estado.medidas } : y)) })

  const una = useGuardadoSolo<Valores, EstadoCaptura>({
    clave: `medidas-${t.modelo}`, completo: sePuedeGuardar, alGuardar,
    mandar: (x) => api.guardarMedidas(params, t.modelo, { peso_kg: x.peso, medidas: x.medidas }),
    alFallar: (error) => onError(t.modelo, error, 'las medidas'),
  })
  const varias = useGuardadoSolo<Caja[], EstadoCaptura>({
    clave: `medidas-${t.modelo}`, completo: (cajas) => cajas.every(sePuedeGuardar), alGuardar,
    mandar: async (cajas) => {
      // `peso_kg` y `medidas` son las de la primera: un servidor sin actualizar guarda eso y no borra nada.
      const estado = await api.guardarMedidas(params, t.modelo, {
        peso_kg: cajas[0]?.peso ?? '', medidas: cajas[0]?.medidas ?? '',
        cajas: cajas.map((c) => ({ id: c.id, nombre: c.nombre, peso_kg: c.peso, medidas: c.medidas })),
      })
      if (cajas.length > 0 && !estado.medidas?.cajas) throw new Error('Falta reiniciar el servidor para medir por cajas.')
      return estado
    },
    alFallar: (error) => {
      if (!t.medidas?.cajas) varias.setBorrador(null)
      onError(t.modelo, error, 'las cajas')
    },
  })

  const v = una.borrador ?? {
    peso: String(t.medidas?.peso_kg ?? previa?.peso_kg ?? ''), medidas: t.medidas?.medidas ?? previa?.medidas ?? '',
  }
  const cajas = varias.borrador ?? t.medidas?.cajas?.map((c): Caja => ({
    id: c.id, nombre: c.nombre, peso: String(c.peso_kg ?? ''), medidas: c.medidas ?? '',
  })) ?? []

  const cambiarYa = (nuevas: Caja[]) => { varias.setBorrador(nuevas); varias.enviar(nuevas) }
  const cambiarCaja = (id: string, con: Partial<Caja>) => varias.setBorrador(cajas.map((c) => (c.id === id ? { ...c, ...con } : c)))
  const quitarCaja = async (c: Caja, n: number) => {
    const ok = await confirm(`Se borran las medidas y el peso de la caja ${n}. Sus fotos se quedan en Producto.`, { textoConfirmar: 'Quitar caja', tono: 'danger' })
    if (ok) cambiarYa(cajas.filter((x) => x.id !== c.id))
  }
  const volverAUna = async () => {
    const ok = await confirm(`Se borran las medidas y el peso de las ${cajas.length} cajas. Las fotos se quedan en Producto.`, { textoConfirmar: 'Es una sola caja', tono: 'danger' })
    if (ok) cambiarYa([])
  }

  const pesos = cajas.map((c) => Number(c.peso.replace(',', '.')))
  const total = cajas.length > 0 && cajas.every((c) => c.peso.trim()) && pesos.every(Number.isFinite)
    ? pesos.reduce((a, b) => a + b, 0).toLocaleString('es', { maximumFractionDigits: 3 }) : null
  const medido = cajas.length > 0 ? cajas.every((c) => c.peso.trim() && c.medidas.trim()) : Boolean(t.medidas?.registrado_por)

  return (
    <details className="visor-no-imprimir rounded-md border border-[var(--color-border)] p-3" open={Boolean(t.medidas?.registrado_por || previa || cajas.length)}>
      <summary className="cursor-pointer text-sm font-semibold">
        Medidas y peso{cajas.length > 0 && ` · 📦 ${cajas.length} cajas`}{medido && ' ✓'}
      </summary>
      {cajas.length === 0 ? (
        <>
          {previa && !una.borrador && (
            <p className="mt-2 flex flex-wrap items-center gap-2 text-xs text-[var(--color-info)]">
              Ya medido en {previa.origen}{previa.registrado_por ? ` (${previa.registrado_por})` : ''}. Confírmalo o corrígelo.
              <button type="button" className="btn-secondary text-xs" disabled={una.guardando} onClick={() => una.enviar(v)}>✓ Confirmar</button>
            </p>
          )}
          <Campos valor={v} cambiar={una.setBorrador} salir={() => una.enviar(una.borrador)} />
          {una.aviso}
          <button
            type="button" className="btn-secondary mt-2 w-full text-sm" disabled={una.guardando || !sePuedeGuardar(v)}
            onClick={() => cambiarYa([cajaNueva(v), cajaNueva()])}
          >
            📦 Viene en varias cajas
          </button>
        </>
      ) : (
        <>
          <ol className="mt-2 space-y-2">
            {cajas.map((c, i) => {
              const fotos = (t.medidas?.cajas?.find((x) => x.id === c.id)?.fotos ?? [])
                .map((version) => t.llegada_vs?.indexOf(version) ?? -1).filter((x) => x >= 0)
              return (
                <li key={c.id} aria-label={`Caja ${i + 1}`} className="rounded-md bg-[var(--color-neutral-bg)] p-2">
                  <div className="flex items-center gap-2">
                    <span className="whitespace-nowrap text-sm font-semibold">Caja {i + 1}</span>
                    <input
                      aria-label={`Qué trae la caja ${i + 1}`} placeholder="¿Qué trae?" maxLength={60} value={c.nombre}
                      className="input-field min-w-0 flex-1 text-base"
                      onChange={(e) => cambiarCaja(c.id, { nombre: e.target.value })} onBlur={() => varias.enviar(varias.borrador)}
                    />
                    <button type="button" className="btn-secondary px-2" aria-label={`Foto de la caja ${i + 1}`} onClick={() => onFotoCaja(c.id)}>📷</button>
                    {cajas.length > 1 && (
                      <button type="button" className="btn-secondary px-2" aria-label={`Quitar la caja ${i + 1}`} onClick={() => void quitarCaja(c, i + 1)}>✕</button>
                    )}
                  </div>
                  <Campos valor={c} cambiar={(x) => cambiarCaja(c.id, x)} salir={() => varias.enviar(varias.borrador)} />
                  {fotos.length > 0 && (
                    <div className="mt-2 flex gap-1 overflow-x-auto">
                      {fotos.map((x) => (
                        <img key={x} src={urlFoto(x)} alt={`Foto de la caja ${i + 1}`} loading="lazy" className="h-14 w-14 shrink-0 rounded object-cover" />
                      ))}
                    </div>
                  )}
                </li>
              )
            })}
          </ol>
          {total && <p className="mt-2 text-sm font-semibold">Peso total: {total} kg</p>}
          {varias.aviso}
          <div className="mt-2 flex flex-wrap gap-2">
            <button type="button" className="btn-secondary flex-1 whitespace-nowrap text-sm" onClick={() => cambiarYa([...cajas, cajaNueva()])}>+ Agregar caja</button>
            <button type="button" className="btn-secondary flex-1 whitespace-nowrap text-sm" onClick={() => void volverAUna()}>Es una sola caja</button>
          </div>
        </>
      )}
    </details>
  )
}
