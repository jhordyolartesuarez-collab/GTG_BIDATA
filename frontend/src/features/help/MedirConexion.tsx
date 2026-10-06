import { useState } from 'react'
import { medirConexion, resumenTexto, type ResultadoMedicion } from '../../api/medicionConexion'
import { useAuth } from '../auth/AuthContext'

/** "¿Va lento?" -- mide desde ESTE celular/PC cuánto de cada espera es del
 * servidor y cuánto de la red (Fase 2 de rendimiento, docs/RENDIMIENTO_FASE2.md).
 * Solo lee; el resultado se copia para enviarlo a quien mantiene el sistema. */
export function MedirConexion() {
  const { user } = useAuth()
  const [progreso, setProgreso] = useState<number | null>(null)
  const [resultado, setResultado] = useState<ResultadoMedicion | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [copiado, setCopiado] = useState(false)

  async function medir() {
    setError(null)
    setResultado(null)
    setCopiado(false)
    setProgreso(0)
    try {
      setResultado(await medirConexion(10, (hechas, total) => setProgreso(Math.round((hechas / total) * 100))))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo medir la conexión.')
    } finally {
      setProgreso(null)
    }
  }

  async function copiar() {
    if (!resultado) return
    try {
      await navigator.clipboard.writeText(resumenTexto(resultado, user?.username ?? '-'))
      setCopiado(true)
    } catch {
      setError('No se pudo copiar. Haz una captura de pantalla del resultado.')
    }
  }

  const masRed = resultado?.redMediana != null && resultado.servidorMediana != null
    && resultado.redMediana > resultado.servidorMediana

  return (
    <section className="card-surface space-y-3 p-4" aria-label="Medir mi conexión">
      <div>
        <h2 className="text-lg font-semibold">¿El sistema va lento?</h2>
        <p className="text-sm text-[var(--color-text-muted)]">
          Mide desde este equipo cuánto tarda cada clic y qué parte es del servidor y qué parte de la red. Tarda unos segundos y no cambia nada.
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-primary" onClick={medir} disabled={progreso !== null}>
          {progreso !== null ? `Midiendo… ${progreso}%` : 'Medir mi conexión'}
        </button>
        {resultado && (
          <button type="button" className="btn-secondary" onClick={copiar}>
            {copiado ? 'Copiado ✓' : 'Copiar resultado'}
          </button>
        )}
      </div>
      {error && <p role="alert" className="text-sm text-[var(--color-danger)]">{error}</p>}
      {resultado && (
        <div className="space-y-1 text-sm" data-testid="resultado-medicion">
          <p>
            Cada clic espera <strong>{resultado.esperaMediana} ms</strong> (a veces hasta {resultado.esperaP95} ms):{' '}
            {resultado.servidorMediana != null
              ? <>servidor <strong>{resultado.servidorMediana} ms</strong> + red <strong>{resultado.redMediana} ms</strong>.</>
              : 'el servidor no informó su tiempo.'}
          </p>
          {resultado.servidorMediana != null && (
            <p className="text-[var(--color-text-muted)]">
              {masRed ? 'La mayor parte de la espera es la red (Internet / Wi-Fi / datos).' : 'La mayor parte de la espera es el servidor.'}
            </p>
          )}
          {resultado.conexionNueva && (
            <p className="text-[var(--color-text-muted)]">
              Conexión nueva: DNS {resultado.conexionNueva.dnsMs} ms · TCP {resultado.conexionNueva.tcpMs} ms · TLS {resultado.conexionNueva.tlsMs} ms
            </p>
          )}
          {resultado.descarga && (
            <p className="text-[var(--color-text-muted)]">
              Descarga: {resultado.descarga.kb} KB en {resultado.descarga.ms} ms
              {resultado.descarga.kbPorSegundo != null && ` (${resultado.descarga.kbPorSegundo} KB/s)`}
            </p>
          )}
        </div>
      )}
    </section>
  )
}
