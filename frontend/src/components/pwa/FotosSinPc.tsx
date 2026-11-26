// Etapa 3 del buzón: fotos de un packing con la PC apagada. La lista de modelos es la copia que dejó la PC en
// Supabase; las fotos usan la MISMA cámara y la MISMA cola que la app normal (copia en el celular, reintentos,
// sin duplicar), pero suben a Supabase. Al encender, la PC las verifica y las pasa a la carpeta compartida.
// Sin video (pesa demasiado para el plan gratuito) ni Evidencia (va con su motivo, desde la app normal).
import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { CameraCapture } from '../camera/CameraCapture'
import { describeApiError } from '../feedback/StateViews'
import type { TipoFuente } from '../../api/fotosFuentes'
import { modelosPackings, subirFotoBuzon, type ModeloPacking } from '../../api/supabaseLectura'
import { GRUPOS_CAMARA, GRUPOS_CON_ESCANER } from '../../features/fotos-fuentes/reglasFotos'
import { useSubidaEvidencia } from '../../features/fotos-fuentes/useSubidaEvidencia'

const GRUPOS = GRUPOS_CAMARA.filter((g) => g.valor !== 'OBS').map((g) => ({ ...g, video: false }))

export function FotosSinPc({ token, usuario }: { token: string; usuario: string }) {
  const [modelos, setModelos] = useState<ModeloPacking[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [packing, setPacking] = useState<string>('')
  const [filtro, setFiltro] = useState('')
  const [camara, setCamara] = useState<ModeloPacking | null>(null)
  const [sinCamara, setSinCamara] = useState(false)
  const tokenRef = useRef(token)
  useEffect(() => { tokenRef.current = token }, [token])

  useEffect(() => {
    modelosPackings(token).then(setModelos, (e: unknown) => setError(describeApiError(e)))
  }, [token])

  const packings = useMemo(() => [...new Set((modelos ?? []).map((m) => `${m.prefijo}-${m.numero}`))], [modelos])
  const elegido = packing || packings[0] || ''
  const [prefijo, numero] = [elegido.split('-')[0], Number(elegido.split('-')[1])]
  const subida = useSubidaEvidencia({ modo: 'packing', prefijo, numero }, (item, corregida) => subirFotoBuzon(
    tokenRef.current, usuario,
    { id: item.id, prefijo: item.params.prefijo ?? '', numero: item.params.numero ?? 0, modelo: item.modelo,
      tipo: item.tipo, motivo: item.motivo, file: item.file, corregida },
  ))
  const lista = (modelos ?? []).filter((m) => `${m.prefijo}-${m.numero}` === elegido
    && `${m.modelo} ${m.sku ?? ''} ${m.descripcion ?? ''}`.toLowerCase().includes(filtro.trim().toLowerCase()))
  const errores = subida.cola.filter((f) => f.estado === 'error')

  return (
    <section className="flex flex-col gap-3">
      <p className="text-sm">
        Fotos sin PC: quedan guardadas en internet y la PC las pasa a la carpeta compartida al encender.
        Producto, Manual y Especificaciones (sin video ni evidencia).
      </p>
      {error && <p role="alert" className="text-sm text-[var(--color-danger)]">{error}</p>}
      {subida.cola.length > 0 && (
        <div role="status" className="rounded border border-[var(--color-border)] p-2 text-sm">
          {subida.cola.length} foto{subida.cola.length === 1 ? '' : 's'} por enviar (guardadas en este celular).
          {errores.map((f) => (
            <div key={f.id} className="mt-1 flex flex-wrap items-center gap-2">
              <span className="text-[var(--color-danger)]">{f.modelo}: {describeApiError(f.error)}</span>
              <button type="button" className="btn-secondary text-sm" onClick={() => subida.reintentar(f.id)}>Reintentar</button>
              <button type="button" className="btn-secondary text-sm" onClick={() => subida.descartar(f.id)}>Descartar</button>
            </div>
          ))}
        </div>
      )}
      {sinCamara && <p role="alert" className="text-sm">Este navegador no deja usar la cámara. Prueba con Chrome.</p>}
      {modelos && packings.length === 0 && <p className="text-sm">La PC todavía no copió la lista de packings.</p>}
      {packings.length > 0 && (
        <div className="flex flex-wrap gap-2">
          <label className="flex flex-col gap-1 text-sm">
            Packing
            <select className="input-field" value={elegido} onChange={(e) => setPacking(e.target.value)}>
              {packings.map((p) => <option key={p} value={p}>P{p}</option>)}
            </select>
          </label>
          <label className="flex flex-1 flex-col gap-1 text-sm">
            Filtrar
            <input className="input-field" value={filtro} onChange={(e) => setFiltro(e.target.value)} placeholder="Modelo, SKU o descripción" />
          </label>
        </div>
      )}
      <ul className="flex flex-col gap-1">
        {lista.map((m) => (
          <li key={m.modelo}>
            <button type="button" className="btn-secondary w-full text-left" onClick={() => { setSinCamara(false); setCamara(m) }}>
              <strong>{m.modelo}</strong>{m.es_new ? ' · NEW' : ''}{m.sku ? ` · ${m.sku}` : ''} · {m.descripcion ?? ''}
            </button>
          </li>
        ))}
      </ul>
      {camara && createPortal(
        <CameraCapture<TipoFuente>
          grupos={GRUPOS} grupoInicial="ALLI" escaneable={GRUPOS_CON_ESCANER}
          onCerrar={() => setCamara(null)}
          onNoSoportado={() => { setCamara(null); setSinCamara(true) }}
          onCaptura={({ id, file, grupo, esperaCorregida }) => subida.encolar(camara.modelo, id, file, grupo, undefined, esperaCorregida)}
          onCorregida={subida.adjuntarCorregida}
          estadoPorId={subida.estadoPorId(camara.modelo)}
          descripcion={camara.descripcion}
          modelo={camara.modelo}
          sinSubir={{ total: subida.cola.length, conError: errores.length > 0 }}
        />,
        document.body,
      )}
    </section>
  )
}
