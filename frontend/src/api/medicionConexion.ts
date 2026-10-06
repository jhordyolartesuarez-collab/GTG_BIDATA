// Medición de la conexión DESDE ESTE DISPOSITIVO (Fase 2 de rendimiento,
// docs/RENDIMIENTO_FASE2.md). Separa, para cada petición, el tiempo del
// SERVIDOR (cabecera `Server-Timing: app;dur=…` que pone el backend) del
// tiempo de RED (Internet + Tailscale Funnel + Wi-Fi/datos del celular): red =
// espera total − servidor. Solo GET de lectura: `/api/auth/me` (lo más liviano
// que exige sesión) y el JS principal de la app para estimar la velocidad de
// descarga. `fetch` directo (no `apiRequest`) porque hace falta la cabecera y
// el cronómetro alrededor de la respuesta cruda -- mismo criterio que
// exports.ts/fotosFuentes.ts.
import { BASE_URL } from './client'

export interface ResultadoMedicion {
  muestras: number
  /** Lo que espera cada clic o sondeo hasta que llega la respuesta (ms). */
  esperaMediana: number
  esperaP95: number
  /** Parte de esa espera que pasó dentro del backend (ms). */
  servidorMediana: number | null
  /** El resto: Internet, Funnel, Wi-Fi/datos (ms). */
  redMediana: number | null
  /** DNS/TCP/TLS de la primera conexión, si el navegador la tuvo que abrir. */
  conexionNueva: { dnsMs: number; tcpMs: number; tlsMs: number } | null
  descarga: { kb: number; ms: number; kbPorSegundo: number | null } | null
  fecha: string
}

export function leerServerTiming(valor: string | null): number | null {
  const m = valor?.match(/app;dur=([0-9.]+)/)
  return m ? Number(m[1]) : null
}

function mediana(valores: number[]): number {
  const v = [...valores].sort((a, b) => a - b)
  const medio = Math.floor(v.length / 2)
  return v.length % 2 ? v[medio] : (v[medio - 1] + v[medio]) / 2
}

function p95(valores: number[]): number {
  const v = [...valores].sort((a, b) => a - b)
  return v[Math.min(v.length - 1, Math.round(0.95 * (v.length - 1)))]
}

const redondear = (n: number) => Math.round(n * 10) / 10

function entradaDeRecurso(url: string): PerformanceResourceTiming | undefined {
  if (typeof performance === 'undefined' || typeof performance.getEntriesByName !== 'function') return undefined
  const entradas = performance.getEntriesByName(url, 'resource') as PerformanceResourceTiming[]
  return entradas[entradas.length - 1]
}

export async function medirConexion(
  repeticiones = 10, onProgreso?: (hechas: number, total: number) => void,
): Promise<ResultadoMedicion> {
  const esperas: number[] = []
  const servidor: number[] = []
  let conexionNueva: ResultadoMedicion['conexionNueva'] = null
  const total = repeticiones + 1

  for (let i = 0; i < repeticiones; i++) {
    const url = new URL(`/api/auth/me?medicion=${Date.now()}-${i}`, BASE_URL).toString()
    const t0 = performance.now()
    const resp = await fetch(url, { credentials: 'include', cache: 'no-store' })
    const espera = performance.now() - t0
    await resp.arrayBuffer()
    if (!resp.ok) throw new Error(`El servidor respondió ${resp.status} al medir.`)
    esperas.push(espera)
    const s = leerServerTiming(resp.headers.get('server-timing'))
    if (s !== null) servidor.push(s)
    const e = entradaDeRecurso(url)
    if (e && !conexionNueva && e.connectEnd > e.connectStart) {
      conexionNueva = {
        dnsMs: redondear(e.domainLookupEnd - e.domainLookupStart),
        tcpMs: redondear((e.secureConnectionStart || e.connectEnd) - e.connectStart),
        tlsMs: redondear(e.secureConnectionStart ? e.connectEnd - e.secureConnectionStart : 0),
      }
    }
    onProgreso?.(i + 1, total)
  }

  let descarga: ResultadoMedicion['descarga'] = null
  const script = typeof document !== 'undefined'
    ? document.querySelector<HTMLScriptElement>('script[type="module"][src*="/assets/"]')
    : null
  if (script?.src) {
    // `?medicion=` evita la copia del service worker y del navegador: baja de verdad por la red.
    const url = `${script.src}?medicion=${Date.now()}`
    const t0 = performance.now()
    const resp = await fetch(url, { cache: 'no-store' })
    const tCabecera = performance.now()
    const cuerpo = await resp.arrayBuffer()
    const ms = performance.now() - tCabecera
    const bytes = entradaDeRecurso(url)?.transferSize || cuerpo.byteLength
    descarga = {
      kb: Math.round(bytes / 1024), ms: Math.round(ms + (tCabecera - t0)),
      kbPorSegundo: ms > 0 ? Math.round(bytes / 1024 / (ms / 1000)) : null,
    }
  }
  onProgreso?.(total, total)

  const servidorMediana = servidor.length ? redondear(mediana(servidor)) : null
  const esperaMediana = redondear(mediana(esperas))
  return {
    muestras: esperas.length,
    esperaMediana,
    esperaP95: redondear(p95(esperas)),
    servidorMediana,
    redMediana: servidorMediana !== null ? redondear(Math.max(0, esperaMediana - servidorMediana)) : null,
    conexionNueva,
    descarga,
    fecha: new Date().toISOString(),
  }
}

/** Texto para copiar y enviar a quien mantiene el sistema. */
export function resumenTexto(r: ResultadoMedicion, quien: string): string {
  const lineas = [
    `Medición de conexión GTG.BIDATA — ${quien} — ${new Date(r.fecha).toLocaleString('es')}`,
    `Navegador: ${typeof navigator !== 'undefined' ? navigator.userAgent : '-'}`,
    `Espera por clic: mediana ${r.esperaMediana} ms, p95 ${r.esperaP95} ms (${r.muestras} muestras)`,
    `  servidor ${r.servidorMediana ?? '-'} ms + red ${r.redMediana ?? '-'} ms`,
  ]
  if (r.conexionNueva) {
    lineas.push(`Conexión nueva: DNS ${r.conexionNueva.dnsMs} ms, TCP ${r.conexionNueva.tcpMs} ms, TLS ${r.conexionNueva.tlsMs} ms`)
  }
  if (r.descarga) lineas.push(`Descarga: ${r.descarga.kb} KB en ${r.descarga.ms} ms (${r.descarga.kbPorSegundo ?? '-'} KB/s)`)
  return lineas.join('\n')
}
