// Mandar un mensaje de un chat, con sus fotos y archivos (docs/CHATS.md). Lo usan el chat del packing y el de una
// solicitud; cada uno dice cómo se manda (`mandar`).
//
// Lo elegido y todavía sin mandar se guarda en el equipo (IndexedDB): sobrevive a cerrar el chat y a recargar. Se sube
// recién al enviar, uno por uno; si algo falla, lo ya subido no se vuelve a subir y reintentar no duplica el mensaje.
import { useEffect, useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import * as api from '../../api/misAvisos'
import type { Adjunto, Cita, ConElMensaje, Tarjeta } from '../../api/misAvisos'
import { ApiClientError } from '../../api/client'
import { borrarOffline, guardarOffline, listarOffline } from '../../features/fotos-fuentes/colaOffline'
import { guardar, leer } from '../../features/fotos-fuentes/mensajesPacking'
import { reducirFoto } from '../../features/fotos-fuentes/reducirFoto'
import type { RespuestaGuardada } from '../../utils/avisos'
import { useAjustesChat } from '../../hooks/useAjustesChat'
import { EXTENSIONES, MAX_ADJUNTOS, MAX_MB, TIPOS_FOTO, nuevoId } from './adjuntos'

const BD = 'gtg-chat-adjuntos'

export interface Pieza {
  id: string
  /** De quién y de qué chat: en un equipo compartido nadie manda lo que otro dejó elegido. */
  clave: string
  archivo: File
  foto: boolean
  creado: number
}

/** Lo que va con el mensaje además de los archivos: a qué responde y la tarjeta. */
interface Aparte { cita?: Cita; tarjeta?: Tarjeta }
function aparteGuardado(clave: string): Aparte {
  try {
    return JSON.parse(leer(clave) || '{}') as Aparte
  } catch {
    return {}
  }
}

export type EnvioChat = ReturnType<typeof useEnvioChat>

export function useEnvioChat({ chat, usuario, texto, setTexto, mandar, alEnviar, completo }: {
  chat: string
  usuario: string | undefined
  texto: string
  setTexto: (cambio: (t: string) => string) => void
  mandar: (texto: string, clienteId: string, con: ConElMensaje) => Promise<unknown>
  alEnviar: () => void
  /** El servidor ya sabe de respuestas, reacciones y tarjetas. */
  completo: boolean
}) {
  const clave = `${usuario} ${chat}`
  // También sobrevive a recargar, como lo tipeado.
  const claveAparte = `chat.aparte.${clave}`
  const [aparte, setAparte] = useState(() => aparteGuardado(claveAparte))
  useEffect(() => guardar(claveAparte, aparte.cita || aparte.tarjeta ? JSON.stringify(aparte) : ''), [claveAparte, aparte])
  /** Sube cada vez que se toca «Responder»: la caja toma el foco. */
  const [foco, setFoco] = useState(0)
  const [piezas, setPiezas] = useState<Pieza[]>([])
  const [aviso, setAviso] = useState('')
  const [avance, setAvance] = useState('')
  // Respuesta escrita en el aviso que no salió: vuelve a la caja y, si se envía tal cual, con su mismo número
  // (el servidor no la duplica si en realidad sí le había llegado).
  const [recuperada, setRecuperada] = useState<RespuestaGuardada | null>(null)
  const subidas = useRef(new Map<string, Adjunto>())
  const intento = useRef({ que: '', clienteId: '' })
  // El servidor sin actualizar todavía no recibe archivos.
  const disponible = useAjustesChat(chat).data?.foto !== undefined

  useEffect(() => {
    let sigue = true
    void listarOffline<Pieza>(BD).then((todas) => {
      const mias = todas.filter((p) => p.clave === clave)
      if (sigue && mias.length > 0) setPiezas((ya) => [...mias.filter((p) => !ya.some((y) => y.id === p.id)), ...ya])
    })
    return () => { sigue = false }
  }, [clave])

  /** `comoArchivo`: llega tal cual (una foto, sin reducir); si no, las fotos se ven en el chat. */
  async function agregar(archivos: Iterable<File>, comoArchivo = false) {
    const avisos: string[] = []
    let quedan = MAX_ADJUNTOS - piezas.length
    for (const original of archivos) {
      if (quedan <= 0) {
        avisos.push(`Un mensaje lleva ${MAX_ADJUNTOS} como máximo. Envíalos y sigue.`)
        break
      }
      const foto = !comoArchivo && TIPOS_FOTO.includes(original.type)
      const archivo = foto ? await reducirFoto(original) : original
      if (!EXTENSIONES.includes(archivo.name.split('.').pop()!.toLowerCase())) avisos.push(`${archivo.name}: ese tipo de archivo no se puede mandar.`)
      else if (archivo.size > MAX_MB * 1024 * 1024) avisos.push(`${archivo.name}: pesa más de ${MAX_MB} MB.`)
      else if (archivo.size === 0) avisos.push(`${archivo.name}: está vacío.`)
      else {
        const pieza = { id: nuevoId(), clave, archivo, foto, creado: Date.now() }
        setPiezas((p) => [...p, pieza])
        void guardarOffline(pieza, BD)
        quedan -= 1
      }
    }
    setAviso(avisos.join(' '))
  }

  function quitar(ids: string[]) {
    setPiezas((p) => p.filter((x) => !ids.includes(x.id)))
    setAviso('')
    for (const id of ids) {
      subidas.current.delete(id)
      void borrarOffline(id, BD)
    }
  }

  async function subir(lista: Pieza[]) {
    const ids: string[] = []
    for (const [i, p] of lista.entries()) {
      let hecha = subidas.current.get(p.id)
      if (!hecha) {
        setAvance(lista.length === 1 ? 'Subiendo…' : `Subiendo ${i + 1} de ${lista.length}…`)
        hecha = await api.subirAdjunto(chat, p.archivo, p.foto)
        subidas.current.set(p.id, hecha)
      }
      ids.push(hecha.id)
    }
    return ids
  }

  const enviar = useMutation({
    mutationFn: async ({ texto: escrito, piezas: lista, aparte: { cita, tarjeta } }: { texto: string; piezas: Pieza[]; aparte: Aparte }) => {
      const ids = await subir(lista)
      const que = JSON.stringify([escrito, ids, cita?.id, tarjeta?.tipo, tarjeta?.clave])
      if (intento.current.que !== que) {
        const deAviso = lista.length === 0 && !cita && !tarjeta && escrito === recuperada?.texto
        intento.current = { que, clienteId: deAviso ? recuperada.clienteId : nuevoId() }
      }
      await mandar(escrito, intento.current.clienteId, {
        adjuntos: ids, responde_a: cita?.id, tarjeta: tarjeta && { tipo: tarjeta.tipo, clave: tarjeta.clave },
      })
    },
    onSuccess: (_, enviado) => {
      setTexto((t) => (t === enviado.texto ? '' : t)) // lo que se siguió escribiendo no se pierde
      setAparte((a) => (a === enviado.aparte ? {} : a))
      setRecuperada(null)
      intento.current = { que: '', clienteId: '' }
      quitar(enviado.piezas.map((p) => p.id))
      alEnviar()
    },
    // El servidor ya no tiene algo que se había subido (pasó más de un día): la próxima se sube otra vez.
    onError: (e) => { if (e instanceof ApiClientError && e.codigo === 'ADJUNTO_INVALIDO') subidas.current.clear() },
    onSettled: () => setAvance(''),
  })
  const puede = (texto.trim().length > 0 || piezas.length > 0 || aparte.tarjeta !== undefined) && !enviar.isPending
  return {
    texto, setTexto, piezas, aviso, avance, disponible, completo, puede, agregar, quitar, foco, ...aparte,
    responder: (cita: Cita) => { setAparte((a) => ({ ...a, cita })); setFoco((f) => f + 1) },
    quitarCita: () => setAparte(({ tarjeta }) => ({ tarjeta })),
    ponerTarjeta: (tarjeta?: Tarjeta) => setAparte(({ cita }) => ({ cita, tarjeta })),
    enviando: enviar.isPending,
    error: enviar.error,
    /** Si hay más del máximo (la cámara dispara rápido), el resto queda en la bandeja para el siguiente. */
    enviar: () => { if (puede) enviar.mutate({ texto, piezas: piezas.slice(0, MAX_ADJUNTOS), aparte }) },
    /** Para `useAvisosDelChat`. */
    alRecuperar: (r: RespuestaGuardada) => {
      setRecuperada(r)
      setTexto((t) => (t.trim() ? `${t}\n${r.texto}` : r.texto))
    },
  }
}
