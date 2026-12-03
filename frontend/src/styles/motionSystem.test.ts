import { describe, it, expect } from 'vitest'
// `?raw` (soportado nativamente por Vite/Vitest, sin tipos de Node ni
// dependencia nueva): importa el CSS como string para comprobar invariantes
// ESTÁTICAS del sistema de movimiento (docs/GTG_BIDATA_MOTION_SYSTEM.md)
// directamente sobre el archivo de estilos -- no tiene sentido probarlas
// renderizando un componente porque son propiedades del CSS en sí.
import indexCss from './index.css?raw'
import gridCss from '../components/grid/ProductExcelGrid.css?raw'
import technicalSheetCss from '../components/technical-sheet/TechnicalSheetDocument.css?raw'

describe('sistema de movimiento -- invariantes estáticas del CSS', () => {
  it('con el movimiento reducido se neutralizan animaciones y transiciones globalmente', () => {
    expect(indexCss).toMatch(/:root\[data-movimiento='reducido'\] \{/)
    // La decisión es una sola (utils/movimiento.ts): una media query suelta volvería a ignorar el ajuste.
    expect(indexCss).not.toMatch(/@media \(prefers-reduced-motion/)
    expect(indexCss).toMatch(/animation-duration: 0\.001ms !important/)
    expect(indexCss).toMatch(/transition-duration: 0\.001ms !important/)
  })

  it('la rueda de Mahoraga es la única excepción: gira aun con el movimiento reducido', () => {
    const bloque = indexCss.slice(indexCss.indexOf(":root[data-movimiento='reducido']"))
    expect(bloque).toMatch(/\.mahoraga-wheel\s*\{\s*animation-duration: var\(--mahoraga-duracion\) !important;/)
  })

  it('la transición genérica de botón/enlace/input queda anulada dentro de AG Grid (.ag-root-wrapper)', () => {
    expect(indexCss).toMatch(/\.ag-root-wrapper [\s\S]{0,300}transition: none/)
  })

  it('ProductExcelGrid.css nunca anima transform ni usa blur en las clases de estado de celda o en el contenedor', () => {
    expect(gridCss).not.toMatch(/backdrop-filter/)
    expect(gridCss).not.toMatch(/\btransform\s*:/)
    // .bd-grid-container es el contenedor general de la grilla -- su bloque
    // no debe llevar animation/transform (solo borde/radio/overflow).
    const containerBlock = gridCss.match(/\.bd-grid-container\s*\{[^}]*\}/)?.[0] ?? ''
    expect(containerBlock).not.toMatch(/animation|transform/)
  })

  it('TechnicalSheetDocument.css (ficha técnica comercial) sigue sin blur ni backdrop-filter', () => {
    expect(technicalSheetCss).not.toMatch(/backdrop-filter/)
    expect(technicalSheetCss).not.toMatch(/blur\(/)
  })

  it('material vidrio: sin blur en tarjetas, tablas ni barra lateral (batería: solo en lo que flota)', () => {
    const bloque = (re: RegExp) => indexCss.match(re)?.[0] ?? ''
    expect(bloque(/\.card-surface\s*\{[^}]*\}/)).not.toMatch(/backdrop-filter/)
    expect(bloque(/\.table-shell\s*\{[^}]*\}/)).not.toMatch(/backdrop-filter/)
    expect(bloque(/\n\.glass-surface\s*\{[^}]*\}/)).not.toMatch(/backdrop-filter/)
  })

  it('card-surface centraliza el patrón repetido -- existe una única definición', () => {
    const matches = indexCss.match(/\.card-surface\s*\{/g) ?? []
    expect(matches.length).toBe(1)
  })
})
