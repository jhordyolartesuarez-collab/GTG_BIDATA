// Foto, color, fondo, letra, nombre, fijar y silencio de un chat. Solo lo ve quien lo cambia (docs/CHATS.md).
import { useRef, useState, type CSSProperties } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/misAvisos'
import type { AjustesChat, ClaseImagen, ColorChat, LetraChat, Personalizacion } from '../../api/misAvisos'
import { reducirFoto } from '../../features/fotos-fuentes/reducirFoto'
import { useRecibirAjustes } from '../../hooks/useAjustesChat'
import { SilenciarChat } from '../common/SilenciarChat'
import { describeApiError } from '../feedback/StateViews'
import { TIPOS_FOTO } from './adjuntos'
import { AvatarDelChat } from './AvatarDelChat'
import { IconoChat } from './IconoChat'
import { COLORES, FONDOS, LETRAS, colorDe, colorDePersona, estiloDelChat, type TipoChat } from './tema'

const claves = <T extends string>(o: Record<T, unknown>) => Object.keys(o) as T[]
const DE_SIEMPRE: Personalizacion = { nombre: null, color: null, fondo: null, letra: null, fijado: false }

export function PersonalizarChat({ tipo, chat, titulo, ajustes, onCerrar }: {
  tipo: TipoChat; chat: string; titulo: string; ajustes: AjustesChat; onCerrar: () => void
}) {
  const qc = useQueryClient()
  const recibir = useRecibirAjustes(chat)
  const [nombre, setNombre] = useState(ajustes.nombre ?? '')
  const cambiar = useMutation({
    mutationFn: (cambios: Partial<Personalizacion>) => api.personalizar(chat, cambios),
    // Se ve al tocarlo; si el servidor lo rechaza, vuelve a como estaba.
    onMutate: (cambios) => qc.setQueryData<AjustesChat>(['mis-avisos', 'chat', chat], (a) => a && { ...a, ...cambios }),
    onSuccess: recibir,
    onError: () => void qc.invalidateQueries({ queryKey: ['mis-avisos', 'chat', chat] }),
  })
  // Sin archivo, la quita.
  const imagen = useMutation({
    mutationFn: async ({ clase, archivo }: { clase: ClaseImagen; archivo?: File }) =>
      archivo ? api.subirImagen(chat, clase, await reducirFoto(archivo)) : api.quitarImagen(chat, clase),
    onSuccess: recibir,
  })
  const archivo = useRef<HTMLInputElement>(null)
  const [eligiendo, setEligiendo] = useState<ClaseImagen>('FOTO')
  const elegir = (clase: ClaseImagen) => { setEligiendo(clase); archivo.current?.click() }
  const deSiempre = () => {
    setNombre('')
    if (ajustes.foto) imagen.mutate({ clase: 'FOTO' })
    if (ajustes.foto_fondo) imagen.mutate({ clase: 'FONDO' })
    cambiar.mutate(DE_SIEMPRE)
  }
  const { fondo, variables } = estiloDelChat(tipo, ajustes)
  const conFotos = ajustes.foto !== undefined // el servidor ya recibe fotos
  const completo = ajustes.fijado !== undefined // el servidor ya guarda la personalización
  const letra = ajustes.letra ?? 'normal'
  const guardarNombre = () => {
    if (nombre.trim() !== (ajustes.nombre ?? '')) cambiar.mutate({ nombre: nombre.trim() || null })
  }
  return (
    <section className="chat-ajustes" aria-label="Personalizar chat" style={variables}
      onKeyDown={(e) => { if (e.key === 'Escape') onCerrar() }}>
      <header className="chat-cab">
        <button type="button" className="chat-boton" aria-label="Volver al chat" autoFocus onClick={onCerrar}><IconoChat nombre="atras" /></button>
        <div className="chat-cab-titulo"><h2>Personalizar chat</h2><small>Solo tú ves estos cambios</small></div>
      </header>
      <div className="chat-ajustes-cuerpo">
        {completo ? (
          <>
            <div className="chat-pared chat-muestra" data-fondo={fondo} aria-hidden="true">
              <div className="chat-mensajes">
                <div className="chat-burbuja primera" style={{ marginLeft: 0 }}>
                  <span className="chat-persona" style={{ '--u': colorDePersona('ANA') } as CSSProperties}>ANA</span>
                  Llegó la caja abierta<span className="chat-hora">9:30</span>
                </div>
                <div className="chat-burbuja yo primera">Ya la reviso<span className="chat-hora">9:31 ✓</span></div>
              </div>
            </div>
            {conFotos && (
              <div className="chat-fila">
                <AvatarDelChat tipo={tipo} ajustes={ajustes} />
                <span className="flex-1">Foto del chat</span>
                <button type="button" className="btn-secondary" disabled={imagen.isPending} onClick={() => elegir('FOTO')}>{ajustes.foto ? 'Cambiar' : 'Elegir'}</button>
                {ajustes.foto && <button type="button" className="btn-secondary" disabled={imagen.isPending} onClick={() => imagen.mutate({ clase: 'FOTO' })}>Quitar</button>}
              </div>
            )}
            <input ref={archivo} type="file" hidden accept={TIPOS_FOTO.join(',')} aria-label="Elegir la foto"
              onChange={(e) => {
                const elegida = e.target.files?.[0]
                e.target.value = ''
                if (elegida) imagen.mutate({ clase: eligiendo, archivo: elegida })
              }} />
            <fieldset>
              <legend>Color</legend>
              <div className="chat-opciones" style={{ gridTemplateColumns: 'repeat(4, 1fr)' }}>
                {claves<ColorChat>(COLORES).map((c) => (
                  <button key={c} type="button" className="chat-color" aria-pressed={colorDe(tipo, ajustes.color) === COLORES[c].valor}
                    style={{ '--x': COLORES[c].valor } as CSSProperties} onClick={() => cambiar.mutate({ color: c })}>
                    <i aria-hidden="true" />{COLORES[c].nombre}
                  </button>
                ))}
              </div>
            </fieldset>
            <fieldset>
              <legend>Fondo</legend>
              <div className="chat-opciones">
                {claves(FONDOS).map((f) => (
                  <button key={f} type="button" className="chat-fondo" data-fondo={f} aria-pressed={fondo === f} onClick={() => cambiar.mutate({ fondo: f })}>
                    <span>{FONDOS[f]}</span>
                  </button>
                ))}
                {conFotos && (
                  <button type="button" className="chat-fondo" data-fondo={ajustes.foto_fondo ? 'foto' : 'liso'} aria-pressed={fondo === 'foto'}
                    onClick={() => (ajustes.foto_fondo ? cambiar.mutate({ fondo: 'foto' }) : elegir('FONDO'))}>
                    {!ajustes.foto_fondo && <i aria-hidden="true">＋</i>}
                    <span>Mi foto</span>
                  </button>
                )}
              </div>
              {ajustes.foto_fondo && (
                <div className="mt-2 flex gap-2">
                  <button type="button" className="btn-secondary" disabled={imagen.isPending} onClick={() => elegir('FONDO')}>Cambiar mi foto de fondo</button>
                  <button type="button" className="btn-secondary" disabled={imagen.isPending} onClick={() => imagen.mutate({ clase: 'FONDO' })}>Quitar</button>
                </div>
              )}
              {imagen.isPending && <p role="status" className="mt-2 text-sm">Guardando la foto…</p>}
            </fieldset>
            <fieldset>
              <legend>Tamaño de letra</legend>
              <div className="chat-opciones">
                {claves<LetraChat>(LETRAS).map((l) => (
                  <button key={l} type="button" className="chat-letra" aria-pressed={letra === l} style={{ fontSize: LETRAS[l].tam }} onClick={() => cambiar.mutate({ letra: l })}>
                    {LETRAS[l].nombre}
                  </button>
                ))}
              </div>
            </fieldset>
            <form onSubmit={(e) => { e.preventDefault(); guardarNombre() }}>
              <label>
                <span className="chat-rotulo">Nombre para mí</span>
                <input type="text" maxLength={40} placeholder={titulo} value={nombre} onChange={(e) => setNombre(e.target.value)} onBlur={guardarNombre} />
              </label>
            </form>
            <label className="chat-fila">
              📌 Fijar arriba en la lista
              <input type="checkbox" className="h-5 w-5" checked={ajustes.fijado} onChange={(e) => cambiar.mutate({ fijado: e.target.checked })} />
            </label>
          </>
        ) : (
          <p>Los colores, los fondos y el nombre estarán listos cuando se actualice el servidor.</p>
        )}
        <div className="chat-fila">
          <span>Avisos en el celular</span>
          <SilenciarChat chat={chat} />
        </div>
        {completo && (
          <button type="button" className="btn-secondary" onClick={deSiempre}>Volver a lo de siempre</button>
        )}
        {(cambiar.error ?? imagen.error) && (
          <p role="alert" className="text-sm text-[var(--color-danger)]">{describeApiError(cambiar.error ?? imagen.error)}</p>
        )}
      </div>
    </section>
  )
}
