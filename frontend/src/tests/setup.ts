import '@testing-library/jest-dom/vitest'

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

// jsdom no calcula layout real (offsetWidth/clientWidth siempre 0) -- AG
// Grid usa esas medidas para decidir la virtualización HORIZONTAL de
// columnas, y con 0px solo "ve" la primera. Se fija un ancho amplio para que
// las pruebas puedan ver todas las columnas de una grilla pequeña.
Object.defineProperty(HTMLElement.prototype, 'offsetWidth', { configurable: true, value: 2000 })
Object.defineProperty(HTMLElement.prototype, 'offsetHeight', { configurable: true, value: 800 })
Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, value: 2000 })
Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, value: 800 })
