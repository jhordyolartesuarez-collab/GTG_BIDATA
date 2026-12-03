import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen } from '@testing-library/react'
import { MutationObserver as Mutacion } from '@tanstack/react-query'
import { useRef } from 'react'
import { ListaViva } from '../components/common/ListaViva'
import { Numero } from '../components/common/Numero'
import { PantallaInterna } from '../components/common/PantallaInterna'
import { queryClient } from '../app/queryClient'
import { useAlIrse } from '../hooks/useAlIrse'
import { CLAVE_ANIMACIONES, anotarRuta, entrarPagina, instalarMovimiento, leerAnimaciones, movimientoReducido, ponerAnimaciones, puedeMoverse } from './movimiento'

/** jsdom no anima: se apunta qué se pidió y se termina a mano. */
let pedidas: { el: Element; cuadros: Keyframe[]; fin: () => void }[] = []

function conAnimaciones() {
  pedidas = []
  Element.prototype.animate = function (this: Element, cuadros) {
    const a = { onfinish: null as (() => void) | null, oncancel: null }
    pedidas.push({ el: this, cuadros: cuadros as Keyframe[], fin: () => a.onfinish?.() })
    return a as unknown as Animation
  }
}

beforeEach(conAnimaciones)
afterEach(() => {
  Reflect.deleteProperty(Element.prototype, 'animate')
  localStorage.removeItem(CLAVE_ANIMACIONES)
  ponerAnimaciones('siempre')
  vi.unstubAllGlobals()
})

describe('ajuste «Animaciones»', () => {
  it('de fábrica se mueve aunque el equipo pida menos movimiento; «como el equipo» y «apagadas» no', () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true }))
    expect(leerAnimaciones()).toBe('siempre')
    ponerAnimaciones('siempre')
    expect(movimientoReducido()).toBe(false)
    ponerAnimaciones('sistema')
    expect(movimientoReducido()).toBe(true)
    vi.stubGlobal('matchMedia', () => ({ matches: false }))
    ponerAnimaciones('sistema')
    expect(puedeMoverse()).toBe(true)
    ponerAnimaciones('apagadas')
    expect(puedeMoverse()).toBe(false)
  })

  it('apagadas: los números salen completos y no se pide ninguna animación', () => {
    ponerAnimaciones('apagadas')
    render(<ListaViva><li><Numero n={1234} /></li></ListaViva>)
    expect(screen.getByText((1234).toLocaleString('es'))).toBeInTheDocument()
    expect(pedidas).toHaveLength(0)
  })
})

describe('cambio de pantalla', () => {
  const desdeDonde = (ruta: string, idx: number) => {
    window.history.replaceState({ idx }, '')
    anotarRuta(ruta)
    pedidas = []
    const marco = document.createElement('main')
    const el = document.createElement('div')
    marco.append(el)
    entrarPagina(el, ruta)
    return pedidas[0]?.cuadros[0].transform
  }

  it('avanza desde la derecha; volver atrás o subir un nivel entra desde la izquierda', () => {
    desdeDonde('/buscar', 1)
    expect(desdeDonde('/historial', 2)).toContain('translateX(100%)')
    expect(desdeDonde('/historial/abc', 3)).toContain('translateX(100%)')
    expect(desdeDonde('/historial', 4)).toContain('translateX(-100%)') // enlace «Volver»
    expect(desdeDonde('/buscar', 1)).toContain('translateX(-100%)') // botón atrás
  })

  it('la grilla y la ficha no se deslizan', () => {
    expect(desdeDonde('/productos-grilla', 9)).toBeUndefined()
    expect(desdeDonde('/ficha', 10)).toBeUndefined()
  })
})

describe('pantalla interna (abrir un packing)', () => {
  const ver = (ruta: string, dentro = false) => {
    const contenido = <PantallaInterna key={ruta} ruta={ruta}>{ruta}</PantallaInterna>
    return dentro ? <PantallaInterna key="lista" ruta={ruta}>{contenido}</PantallaInterna> : contenido
  }
  const movidas = async () => {
    await Promise.resolve()
    return pedidas.filter((p) => String(p.cuadros[0].transform).startsWith('translateX')).map((p) => [p.el.textContent, p.cuadros[0].transform])
  }

  it('al llegar no se mueve; al abrir entra desde la derecha y al volver desde la izquierda', async () => {
    window.history.replaceState({ idx: 1 }, '')
    anotarRuta('/fotos-fuentes')
    const { rerender } = render(ver('/packing'))
    expect(await movidas()).toEqual([])
    rerender(ver('/packing/P-1'))
    expect(await movidas()).toEqual([['/packing/P-1', 'translateX(100%) scale(0.9)']])
    pedidas = []
    rerender(ver('/packing'))
    expect(await movidas()).toEqual([['/packing', 'translateX(-100%) scale(0.9)']])
  })

  it('con una dentro de otra se mueve solo la de afuera', async () => {
    anotarRuta('/otra')
    anotarRuta('/fotos-fuentes')
    const { rerender } = render(ver('/packing/P-1/captura'))
    await movidas()
    rerender(ver('/packing/P-1', true))
    expect(await movidas()).toHaveLength(1)
  })
})

describe('ListaViva', () => {
  const lista = (ids: string[]) => <ListaViva>{ids.map((i) => <li key={i}>{i}</li>)}</ListaViva>

  it('entra en cascada; lo que se quita sale y después desaparece', () => {
    const { rerender } = render(lista(['a', 'b', 'c']))
    expect(pedidas.map((p) => p.el.textContent)).toEqual(['a', 'b', 'c'])
    pedidas = []
    rerender(lista(['a', 'c']))
    const seVa = pedidas.find((p) => p.el.textContent === 'b')!
    expect(seVa.el).toHaveAttribute('aria-hidden', 'true')
    act(() => seVa.fin())
    expect(screen.queryByText('b')).not.toBeInTheDocument()
    expect(screen.getAllByRole('listitem').map((x) => x.textContent)).toEqual(['a', 'c'])
  })

  it('si cambia la lista entera (un filtro) no despide nada', () => {
    const { rerender } = render(lista(['a', 'b', 'c', 'd', 'e']))
    pedidas = []
    rerender(lista(['x', 'y']))
    expect(pedidas).toHaveLength(0)
    expect(screen.queryByText('a')).not.toBeInTheDocument()
  })
})

describe('lo que se cierra', () => {
  function Ventana() {
    const ref = useRef<HTMLDivElement>(null)
    useAlIrse(ref)
    return <div ref={ref} className="dropdown-enter">menú</div>
  }

  it('vuelve un momento sin poder tocarse y se quita al terminar', async () => {
    const medida = vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 100, 50))
    const { rerender } = render(<div><Ventana /></div>)
    rerender(<div />)
    await Promise.resolve()
    const copia = screen.getByText('menú')
    expect(copia.inert).toBe(true)
    pedidas.find((p) => p.el === copia)!.fin()
    expect(screen.queryByText('menú')).not.toBeInTheDocument()
    medida.mockRestore()
  })
})

describe('✓ de lo guardado', () => {
  it('solo donde se pide, y nunca si la respuesta dice que no quedó guardado', async () => {
    const medida = vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 100, 50))
    instalarMovimiento()
    render(<button type="button">Guardar</button>)
    const guardar = async (meta: Record<string, unknown> | undefined, respuesta: unknown) => {
      document.querySelectorAll('.visto-bueno').forEach((x) => x.remove())
      screen.getByRole('button').click()
      await new Mutacion(queryClient, { mutationFn: async () => respuesta, meta }).mutate()
      return document.querySelectorAll('.visto-bueno').length
    }
    const completo = (r: { status: string }) => r.status === 'COMPLETED'
    expect(await guardar(undefined, {})).toBe(0)
    expect(await guardar({ visto: true }, {})).toBe(1)
    expect(await guardar({ visto: completo }, { status: 'UNCERTAIN_REQUIRES_RECONCILIACION' })).toBe(0)
    expect(await guardar({ visto: completo }, { status: 'COMPLETED' })).toBe(1)
    document.querySelectorAll('.visto-bueno').forEach((x) => x.remove())
    medida.mockRestore()
  })
})
