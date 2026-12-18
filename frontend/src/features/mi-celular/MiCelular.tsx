// «Es mi celular» (2026-12-12, docs/DEVICE_AUTHORIZATION.md): como GitHub, cada persona marca su celular y desde ahí
// confirma que es ella quien entra con su usuario en otro dispositivo. Las reglas están en `mi_celular_service`.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/miCelular'
import type { IngresoPorConfirmar, MiCelular } from '../../api/miCelular'
import { ApiClientError } from '../../api/client'
import { describeApiError } from '../../components/feedback/StateViews'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { alIrse } from '../../utils/movimiento'
import { RUTA_CAMBIO_PASSWORD } from '../auth/rutas'

const claveNoEsMio = (usuario: string) => `mi-celular:no-es-mio:${usuario}`
const mensaje = (e: unknown) => (e instanceof ApiClientError && e.status === 400 ? e.message : describeApiError(e))

function useMiCelular(username: string) {
  const qc = useQueryClient()
  const CLAVE = ['mi-celular', username]
  // Un servidor sin reiniciar responde 404: no se muestra nada y no se insiste.
  const query = useQuery({
    queryKey: CLAVE, queryFn: ({ signal }) => api.verMiCelular(signal), retry: false, staleTime: 60_000, refetchOnWindowFocus: 'always',
    refetchInterval: (q) => (q.state.data?.es_este ? 5_000 : false), // solo el celular marcado espera pedidos
  })
  const accion = useMutation({
    meta: { visto: true },
    mutationFn: (hacer: () => Promise<MiCelular>) => hacer(),
    onSuccess: (datos) => qc.setQueryData(CLAVE, datos),
    onError: () => void qc.invalidateQueries({ queryKey: CLAVE }),
  })
  return { datos: query.data, accion }
}

function PedidoIngreso({ pedido, ocupado, error, onResponder }: {
  pedido: IngresoPorConfirmar
  ocupado: boolean
  error: unknown
  onResponder: (aceptar: boolean, numero?: string) => void
}) {
  const [numero, setNumero] = useState('')
  const desde = [pedido.tipo, pedido.navegador, pedido.sistema_operativo].filter((x) => x && x !== 'Desconocido').join(' · ')
  return (
    // Sin cerrar con Escape ni «atrás»: hay que responder una de las dos cosas.
    <dialog ref={(el) => { if (!el) return; if (!el.open) el.showModal(); return () => alIrse(el) }} onCancel={(e) => e.preventDefault()}
      aria-labelledby="pedido-ingreso" className="card-surface w-[calc(100%-2rem)] max-w-sm backdrop:bg-black/40">
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); onResponder(true, numero) }}>
        <h2 id="pedido-ingreso" className="text-lg font-semibold">¿Eres tú quien está entrando?</h2>
        <p className="text-sm">
          Alguien escribió tu usuario y tu contraseña en otro dispositivo{desde ? `: ${desde}` : ''}
          {' '}({new Date(pedido.creado_at).toLocaleTimeString('es', { hour: '2-digit', minute: '2-digit' })}).
        </p>
        <label className="block text-sm font-medium">
          Número que muestra la otra pantalla
          <input value={numero} onChange={(e) => setNumero(e.target.value.replace(/\D/g, ''))} inputMode="numeric" maxLength={2}
            autoComplete="off" className="input-field mt-1 w-full text-center text-2xl tracking-widest" />
        </label>
        {error != null && <p role="alert" className="text-sm text-[var(--color-danger)]">{mensaje(error)}</p>}
        <button type="submit" className="btn-primary w-full" disabled={ocupado || numero.length !== 2}>Sí, soy yo</button>
        <button type="button" className="btn-danger w-full" disabled={ocupado} onClick={() => onResponder(false)}>No fui yo</button>
      </form>
    </dialog>
  )
}

/** En toda la app: en un celular sin responder pregunta si es suyo; en el marcado, pide confirmar los ingresos. */
export function MiCelularAvisos({ username }: { username: string }) {
  const { datos, accion } = useMiCelular(username)
  const [noEsMio, setNoEsMio] = useState(() => {
    try { return localStorage.getItem(claveNoEsMio(username)) !== null } catch { return false }
  })
  const [alerta, setAlerta] = useState(false)
  if (!datos) return null

  const pedido = datos.pendientes[0]
  if (pedido) {
    return (
      <PedidoIngreso key={pedido.id} pedido={pedido} ocupado={accion.isPending} error={accion.error}
        onResponder={(aceptar, numero) => accion.mutate(() => api.responderIngreso(pedido.id, aceptar, numero), {
          onSuccess: () => setAlerta(!aceptar),
        })} />
    )
  }
  if (alerta) {
    return (
      <div role="alert" className="flex flex-wrap items-center gap-2 bg-[var(--color-danger-bg)] px-4 py-2 text-sm text-[var(--color-danger)]">
        <span className="min-w-0 flex-1 basis-56">No dejamos entrar a ese dispositivo. Alguien sabe tu contraseña: cámbiala ahora.</span>
        <Link to={RUTA_CAMBIO_PASSWORD} className="btn-primary" onClick={() => setAlerta(false)}>Cambiar contraseña</Link>
      </div>
    )
  }
  if (!datos.es_celular || datos.celular || noEsMio) return null
  return (
    <section aria-label="Es mi celular" className="border-b border-[var(--color-border)] bg-[var(--color-info-bg)] px-4 py-3 text-sm">
      <p className="font-semibold">📱 ¿Este es tu celular?</p>
      <p className="mt-1">Si lo marcas, cuando alguien entre con tu usuario desde otro dispositivo te preguntará aquí si eres tú.</p>
      {accion.isError && <p role="alert" className="mt-1 text-[var(--color-danger)]">{mensaje(accion.error)}</p>}
      <div className="mt-2 flex flex-wrap gap-2">
        <button type="button" className="btn-primary" disabled={accion.isPending} onClick={() => accion.mutate(api.marcarMiCelular)}>Sí, es mi celular</button>
        <button type="button" className="btn-secondary" onClick={() => {
          setNoEsMio(true)
          try { localStorage.setItem(claveNoEsMio(username), '1') } catch { /* sin almacenamiento: vuelve a preguntar */ }
        }}>No es mío</button>
      </div>
    </section>
  )
}

/** En «Cuenta»: ver cuál es mi celular, marcar este o quitarlo. */
export function MiCelularCuenta({ username }: { username: string }) {
  const { datos, accion } = useMiCelular(username)
  const confirm = useConfirm()
  if (!datos) return null
  const quitar = async () => {
    if (await confirm('Para entrar con tu usuario desde otro dispositivo bastará la contraseña, sin confirmar aquí.', { textoConfirmar: 'Quitar', tono: 'danger' })) {
      accion.mutate(api.quitarMiCelular)
    }
  }
  return (
    <section aria-labelledby="mi-celular" className="card-surface space-y-2 text-sm">
      <h2 id="mi-celular" className="font-semibold">📱 Mi celular</h2>
      <p className="text-[var(--color-text-muted)]">
        {datos.es_este ? 'Es este. Aquí se te pregunta si eres tú cuando alguien entra con tu usuario desde otro dispositivo.'
          : datos.celular ? `Es «${datos.celular.nombre ?? 'otro celular'}». Para cambiarlo, quítalo desde ese celular; si ya no lo tienes, pide a JOLARTE que lo quite en Dispositivos.`
          : datos.es_celular ? 'Márcalo y podrás confirmar desde aquí cada ingreso con tu usuario en otro dispositivo.'
          : 'Abre esta pantalla en tu celular para marcarlo: ahí confirmarás cada ingreso con tu usuario en otro dispositivo.'}
      </p>
      {accion.isError && <p role="alert" className="text-[var(--color-danger)]">{mensaje(accion.error)}</p>}
      {datos.es_este && <button type="button" className="btn-secondary" disabled={accion.isPending} onClick={() => void quitar()}>Quitar mi celular</button>}
      {datos.es_celular && !datos.celular && (
        <button type="button" className="btn-primary" disabled={accion.isPending} onClick={() => accion.mutate(api.marcarMiCelular)}>Es mi celular</button>
      )}
    </section>
  )
}
