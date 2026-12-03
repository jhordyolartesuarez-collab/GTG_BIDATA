// Lo que pasa mientras miras un chat: el mensaje nuevo entra, la reacción salta y los ✓✓ se vuelven dorados.
import { useLayoutEffect, useRef, type RefObject } from 'react'
import { DURA, animar } from '../../utils/movimiento'
import type { Leidos } from '../../api/misAvisos'
import type { MensajeDeChat } from './Burbuja'

const emojis = (m: MensajeDeChat) => new Set(m.reacciones?.map((r) => r.emoji))

export function useVidaDelChat(caja: RefObject<HTMLElement | null>, mensajes: MensajeDeChat[], yo: string | undefined, leidos: Leidos | undefined) {
  const vistos = useRef<Map<number, Set<string>> | null>(null)
  const dorados = useRef<Set<string>>(new Set())

  useLayoutEffect(() => {
    const c = caja.current
    if (!c || mensajes.length === 0) return
    const antes = vistos.current
    vistos.current = new Map(mensajes.map((m) => [m.id, emojis(m)]))
    const conDorado = new Set<string>()
    for (const marca of c.querySelectorAll<HTMLElement>('.chat-leido')) {
      const id = marca.closest<HTMLElement>('[data-id]')?.dataset.id
      if (!id) continue
      conDorado.add(id)
      if (antes && !dorados.current.has(id)) animar(marca, [{ transform: 'scale(0.4)', opacity: 0.2 }, { transform: 'scale(1.7)', offset: 0.5 }, {}])
    }
    dorados.current = conDorado
    if (!antes) return // al abrir no se mueve nada: es leer, no enterarse
    const ultimo = Math.max(...antes.keys())
    for (const m of mensajes) {
      const previas = antes.get(m.id)
      // Los de antes del último que había son historia que se terminó de cargar.
      if (!previas && m.id < ultimo) continue
      const el = c.querySelector(`[data-id="${m.id}"]`)
      if (!el) continue
      if (!previas) {
        animar(el, [{ opacity: 0, transform: m.usuario === yo ? 'translate(-60px, 72px) scale(0.8)' : 'translateX(-60px) scale(0.8)' }, {}])
        continue
      }
      m.reacciones?.forEach((r, i) => {
        const boton = previas.has(r.emoji) ? null : el.querySelectorAll('.chat-reacciones button')[i]
        if (boton) animar(boton, [{ transform: 'translateY(8px) scale(0)' }, { transform: 'translateY(-22px) scale(2) rotate(-14deg)', offset: 0.45 }, {}], DURA * 1.2)
      })
    }
  }, [caja, mensajes, yo, leidos])
}
