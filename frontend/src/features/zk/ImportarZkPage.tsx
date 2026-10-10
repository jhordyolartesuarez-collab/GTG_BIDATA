import { useState } from 'react'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { BASE_URL } from '../../api/client'

interface Resultado {
  filas_total_zk: number
  filas_sistemas: number
  filas_total_zk_anterior: number | null
  respaldo_creado: boolean
}

// Sube el Excel del ZK al servidor (cuerpo crudo, como las demás importaciones). El backend valida el
// archivo, respalda el vigente y lo reemplaza; la confirmación exacta IMPORTAR viaja en la URL.
export function ImportarZkPage() {
  useDocumentTitle('Importar ZK')
  const [archivo, setArchivo] = useState<File | null>(null)
  const [confirmar, setConfirmar] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [resultado, setResultado] = useState<Resultado | null>(null)

  async function importar() {
    if (!archivo) return
    setEnviando(true)
    setError(null)
    setResultado(null)
    try {
      const url = new URL('/api/admin/zk/importar', BASE_URL)
      url.searchParams.set('confirmar', confirmar)
      const r = await fetch(url.toString(), {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/octet-stream' },
        body: archivo,
      })
      const cuerpo = await r.json().catch(() => null)
      if (!r.ok) {
        setError(cuerpo?.errors?.[0]?.mensaje ?? `La importación falló (HTTP ${r.status}).`)
      } else {
        setResultado(cuerpo.data as Resultado)
        setConfirmar('')
        setArchivo(null)
      }
    } catch {
      setError('No se pudo contactar con el servidor.')
    } finally {
      setEnviando(false)
    }
  }

  return (
    <div className="space-y-4">
      <header className="page-shell space-y-2">
        <h1 className="page-title">Importar ZK</h1>
        <p className="max-w-3xl text-sm text-[var(--color-text-muted)]">
          Sube el Excel del ZK (hojas TOTAL_ZK y SISTEMAS). Se valida, se respalda el ZK vigente y se
          reemplaza. No modifica BD_PRODUCTOS.
        </p>
      </header>
      <section className="page-shell space-y-3">
        <input
          type="file"
          accept=".xlsx"
          aria-label="Archivo del ZK"
          onChange={(e) => setArchivo(e.target.files?.[0] ?? null)}
        />
        <label className="block text-sm">
          Escribe IMPORTAR para confirmar
          <input
            className="input-field mt-1 block"
            value={confirmar}
            onChange={(e) => setConfirmar(e.target.value)}
            autoComplete="off"
          />
        </label>
        <button
          type="button"
          className="btn-primary"
          disabled={!archivo || confirmar !== 'IMPORTAR' || enviando}
          onClick={importar}
        >
          {enviando ? 'Importando…' : 'Importar ZK'}
        </button>
        {error && (
          <p role="alert" className="rounded-md bg-[var(--color-danger-bg)] p-3 text-sm text-[var(--color-danger)]">
            {error}
          </p>
        )}
        {resultado && (
          <p role="status" className="rounded-md bg-[var(--color-success-bg)] p-3 text-sm text-[var(--color-success)]">
            ZK importado: {resultado.filas_total_zk} filas en TOTAL_ZK
            {resultado.filas_total_zk_anterior != null && ` (antes ${resultado.filas_total_zk_anterior})`} y{' '}
            {resultado.filas_sistemas} en SISTEMAS.{resultado.respaldo_creado && ' Se guardó un respaldo del anterior.'}
          </p>
        )}
      </section>
    </div>
  )
}
