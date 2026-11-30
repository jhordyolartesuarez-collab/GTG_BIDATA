import { describe, it, expect } from 'vitest'
import { useState } from 'react'
import { act, render, screen } from '@testing-library/react'
import { deshacerEscritos, escribirEnCampo, type Escrito } from './pantalla'

/** Lo que la mascota escribe tiene que llegar al estado de React, no solo al DOM (si no, al guardar se perdería). */
function Formulario() {
  const [peso, setPeso] = useState('1')
  const [linea, setLinea] = useState('a')
  const [web, setWeb] = useState(false)
  return (
    <main id="contenido">
      <label htmlFor="peso">Peso</label><input id="peso" value={peso} onChange={(e) => setPeso(e.target.value)} />
      <label htmlFor="linea">Línea</label>
      <select id="linea" value={linea} onChange={(e) => setLinea(e.target.value)}><option value="a">Audio</option><option value="t">TV</option></select>
      <label><input type="checkbox" checked={web} onChange={(e) => setWeb(e.target.checked)} /> En la web</label>
      <output>{`${peso}|${linea}|${web}`}</output>
    </main>
  )
}

describe('manos de la mascota con React de verdad', () => {
  it('lo escrito por la mascota actualiza el estado de los campos controlados', () => {
    render(<Formulario />)
    act(() => { escribirEnCampo('peso', '2.5') })
    act(() => { escribirEnCampo('línea', 'tv') })
    act(() => { escribirEnCampo('en la web', 'sí') })
    expect(screen.getByRole('status').textContent).toBe('2.5|t|true')
  })

  it('deshace lo que escribió, salvo lo que la persona cambió después', () => {
    render(<Formulario />)
    const escritos: Escrito[] = []
    act(() => { escribirEnCampo('peso', '2.5', (e) => escritos.push(e)) })
    act(() => { escribirEnCampo('línea', 'tv', (e) => escritos.push(e)) })
    act(() => { escribirEnCampo('en la web', 'sí', (e) => escritos.push(e)) })
    act(() => { escribirEnCampo('peso', '2.5', (e) => escritos.push(e)) }) // ya estaba: no se anota
    expect(escritos.map((e) => [e.nombre, e.antes, e.despues])).toEqual([['Peso', '1', '2.5'], ['Línea', 'a', 't'], ['En la web', 'no', 'sí']])
    act(() => { escribirEnCampo('línea', 'audio') }) // la persona (o alguien) la cambió después
    let dicho = ''
    act(() => { dicho = deshacerEscritos(escritos) })
    expect(screen.getByRole('status').textContent).toBe('1|a|false')
    expect(dicho).toBe('Dejé como estaba: «En la web», «Peso». No toqué «Línea» (lo cambiaste después).')
  })
})
