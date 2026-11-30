import { useState } from 'react'
import { tablaComoTsv, trozosDeRespuesta } from './tablas'

/** **negrita** de Gemini como <strong>; el resto, texto tal cual (whitespace-pre-wrap conserva listas y saltos). */
function Texto({ texto }: { texto: string }) {
  return (
    <p className="whitespace-pre-wrap">
      {texto.split(/\*\*(.+?)\*\*/g).map((t, i) => (i % 2 ? <strong key={i}>{t}</strong> : t))}
    </p>
  )
}

function Tabla({ columnas, filas }: { columnas: string[]; filas: string[][] }) {
  const [copiado, setCopiado] = useState(false)
  const copiar = () => {
    void navigator.clipboard?.writeText(tablaComoTsv(columnas, filas)).then(() => {
      setCopiado(true)
      setTimeout(() => setCopiado(false), 2000)
    }).catch(() => undefined)
  }
  return (
    <div className="mascota-tabla">
      <div className="overflow-x-auto">
        <table>
          <thead><tr>{columnas.map((c, i) => <th key={i} scope="col">{c}</th>)}</tr></thead>
          <tbody>{filas.map((f, i) => <tr key={i}>{f.map((c, k) => <td key={k}>{c}</td>)}</tr>)}</tbody>
        </table>
      </div>
      <button type="button" className="mascota-tabla-copiar" onClick={copiar}>
        {copiado ? 'Copiado' : `Copiar para Excel (${filas.length} ${filas.length === 1 ? 'fila' : 'filas'})`}
      </button>
    </div>
  )
}

/** Respuesta del bot: texto con sus tablas Markdown pintadas como tabla (fase 7B). */
export function RespuestaMascota({ texto }: { texto: string }) {
  return (
    <>
      {trozosDeRespuesta(texto).map((t, i) => t.tipo === 'tabla'
        ? <Tabla key={i} columnas={t.columnas} filas={t.filas} />
        : <Texto key={i} texto={t.texto} />)}
    </>
  )
}
