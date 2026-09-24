import '@testing-library/jest-dom/vitest'
import { vi } from 'vitest'

// Borradores en el servidor (2026-09-19): sin este mock, cada saveLocalChanges
// de una prueba mandaba un POST real a lo que hubiera escuchando en el origen
// de jsdom (llegaba al backend productivo en los logs). Ninguna prueba debe
// tocar la red; la sincronizacion en si se prueba en searchWorkspace.test.ts.
vi.mock('../api/drafts', () => ({
  listarBorradores: vi.fn(() => Promise.resolve({ borradores: [], version: '' })),
  guardarBorrador: vi.fn(() => Promise.resolve({ ok: true })),
  descartarBorrador: vi.fn(() => Promise.resolve({ ok: true })),
}))

// AG Grid mide el contenedor con ResizeObserver -- jsdom no lo implementa.
// Polyfill mínimo (sin librería nueva) solo para que la grilla pueda montarse
// en pruebas; no se usa fuera de tests.
if (typeof globalThis.ResizeObserver === 'undefined') {
  class ResizeObserverStub {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  globalThis.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver
}

// jsdom no implementa Element.scrollIntoView -- TogroupResultadosLista lo usa
// para llevar a la vista el item resaltado por `?item=` en la URL.
if (typeof Element.prototype.scrollIntoView === 'undefined') {
  Element.prototype.scrollIntoView = function scrollIntoView() {}
}

// jsdom no implementa EventSource -- TogroupPipelinePage lo usa para el push
// SSE del lote. Sin este stub, el efecto que lo abre lanza sin capturar
// (ReferenceError) y tira abajo cualquier prueba que monte esa página,
// incluidas las que no tienen nada que ver con el stream.
if (typeof globalThis.EventSource === 'undefined') {
  class EventSourceStub {
    onmessage: ((ev: MessageEvent) => void) | null = null
    onerror: ((ev: Event) => void) | null = null
    close() {}
  }
  globalThis.EventSource = EventSourceStub as unknown as typeof EventSource
}

// jsdom no calcula layout real (offsetWidth/clientWidth siempre 0) -- AG
// Grid usa esas medidas para decidir la virtualización HORIZONTAL de
// columnas, y con 0px solo "ve" la primera. Se fija un ancho amplio para que
// las pruebas puedan ver todas las columnas de una grilla pequeña.
Object.defineProperty(HTMLElement.prototype, 'offsetWidth', { configurable: true, value: 2000 })
Object.defineProperty(HTMLElement.prototype, 'offsetHeight', { configurable: true, value: 800 })
Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, value: 2000 })
Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, value: 800 })

// jsdom no implementa Service Worker/Push -- `NotificationBell` calcula
// `PUSH_SOPORTADO` UNA sola vez al importar el módulo, así que el stub tiene
// que existir antes de que cualquier archivo de prueba lo importe (por eso
// va acá, no en un `beforeEach` de ese test file: `vi.resetModules()` ahí
// filtraba estado de módulos hacia OTROS archivos de prueba en la misma
// corrida -- confirmado reproduciendo una falla real en LoginFlow.test.tsx).
// `getSubscription` resuelve `null` (sin suscripción activa) por defecto.
if (typeof navigator.serviceWorker === 'undefined') {
  Object.defineProperty(navigator, 'serviceWorker', {
    configurable: true,
    value: { ready: Promise.resolve({ pushManager: { getSubscription: () => Promise.resolve(null) } }) },
  })
}
if (typeof (globalThis as { PushManager?: unknown }).PushManager === 'undefined') {
  Object.defineProperty(globalThis, 'PushManager', { configurable: true, value: function PushManager() {} })
}

// jsdom refleja el atributo `open` de <dialog> pero no implementa
// showModal()/close() (ConfirmDialog.tsx depende de los dos). Polyfill
// minimo -- showModal solo marca open, close lo desmarca y dispara 'close'
// (que ConfirmDialog usa para detectar Escape); un listener global de
// Escape cierra el <dialog> abierto mas al frente, imitando el
// comportamiento real de un dialog modal en el navegador.
if (typeof HTMLDialogElement !== 'undefined' && typeof HTMLDialogElement.prototype.showModal !== 'function') {
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    if (!this.open) return
    this.open = false
    this.dispatchEvent(new Event('close'))
  }
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return
    const abiertos = document.querySelectorAll('dialog[open]')
    const ultimo = abiertos[abiertos.length - 1] as HTMLDialogElement | undefined
    ultimo?.close()
  })
}
