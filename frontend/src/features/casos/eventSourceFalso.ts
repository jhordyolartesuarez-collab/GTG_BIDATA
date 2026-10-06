// EventSource de mentira para las pruebas del tiempo real de casos: guarda
// cada conexión abierta y deja disparar open/eventos/errores a mano.
type Oyente = (e: MessageEvent<string>) => void

export class EventSourceFalso {
  static CONNECTING = 0
  static OPEN = 1
  static CLOSED = 2
  static abiertas: EventSourceFalso[] = []

  readonly url: string
  readyState = EventSourceFalso.CONNECTING
  onopen: (() => void) | null = null
  onerror: (() => void) | null = null
  private oyentes: Record<string, Oyente[]> = {}

  constructor(url: string) {
    this.url = url
    EventSourceFalso.abiertas.push(this)
  }

  addEventListener(tipo: string, oyente: Oyente) {
    ;(this.oyentes[tipo] ??= []).push(oyente)
  }

  close() {
    this.readyState = EventSourceFalso.CLOSED
  }

  abrir() {
    this.readyState = EventSourceFalso.OPEN
    this.onopen?.()
  }

  emitir(tipo: string, datos: unknown) {
    for (const o of this.oyentes[tipo] ?? []) o(new MessageEvent(tipo, { data: JSON.stringify(datos) }))
  }

  /** `cerrada`: el servidor cortó y el navegador no reintenta solo. */
  fallar(cerrada = false) {
    this.readyState = cerrada ? EventSourceFalso.CLOSED : EventSourceFalso.CONNECTING
    this.onerror?.()
  }

  static ultima(): EventSourceFalso {
    return EventSourceFalso.abiertas[EventSourceFalso.abiertas.length - 1]
  }

  static instalar() {
    EventSourceFalso.abiertas = []
    ;(globalThis as unknown as { EventSource: unknown }).EventSource = EventSourceFalso
  }
}
