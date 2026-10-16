// Reemplaza a ServerUnavailableScreen en el build de Netlify: con la PC apagada se puede seguir consultando
// productos (solo lectura) desde la copia en Supabase. Nada aquí escribe; los cambios esperan a la PC.
import { useState, type FormEvent } from 'react'
import { buscarProductos, iniciarSesionLectura, LecturaError, type Producto } from '../../api/supabaseLectura'

const CAMPOS: [string, string][] = [
  ['modelo', 'Modelo'],
  ['sku', 'SKU'],
  ['descripcion_corta', 'Descripción corta'],
  ['marca', 'Marca'],
  ['familia', 'Familia'],
  ['sub_familia', 'Sub-familia'],
  ['l_negocio', 'L. negocio'],
  ['aplicacion', 'Aplicación'],
  ['recomendaciones', 'Recomendaciones'],
  ['observaciones', 'Observaciones'],
  ['avance', 'Avance'],
  ['vigente', 'Vigente'],
  ['ft_web', 'FT.WEB'],
]

/** Campo1..31/Valor1..31 y Carac1..5/Valor.1..5 como pares "nombre: valor", solo los que tienen algo. */
function pares(p: Producto): [string, string][] {
  const out: [string, string][] = []
  for (let i = 1; i <= 31; i++) if (p[`campo${i}`] || p[`valor${i}`]) out.push([p[`campo${i}`] ?? '', p[`valor${i}`] ?? ''])
  for (let i = 1; i <= 5; i++) if (p[`carac${i}`] || p[`valor_p${i}`]) out.push([p[`carac${i}`] ?? '', p[`valor_p${i}`] ?? ''])
  return out
}

export function ModoLectura({ retrying, onRetry }: { retrying: boolean; onRetry: () => void }) {
  const [token, setToken] = useState<string | null>(null)
  const [texto, setTexto] = useState('')
  const [productos, setProductos] = useState<Producto[] | null>(null)
  const [elegido, setElegido] = useState<Producto | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [ocupado, setOcupado] = useState(false)

  async function correr(accion: () => Promise<void>) {
    setOcupado(true)
    setError(null)
    try {
      await accion()
    } catch (e) {
      if (e instanceof LecturaError && e.sesionVencida) setToken(null)
      setError(e instanceof Error ? e.message : 'Error inesperado.')
    } finally {
      setOcupado(false)
    }
  }

  function entrar(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault()
    const f = new FormData(ev.currentTarget)
    void correr(async () => setToken(await iniciarSesionLectura(String(f.get('usuario')), String(f.get('clave')))))
  }

  function buscar(ev: FormEvent) {
    ev.preventDefault()
    if (!token) return
    void correr(async () => {
      setElegido(null)
      setProductos(await buscarProductos(token, texto))
    })
  }

  return (
    <div className="page-shell min-h-screen bg-[var(--color-bg)] text-[var(--color-text)]">
      <div role="status" className="mb-4 flex flex-wrap items-center gap-3 rounded border border-[var(--color-border)] p-3 text-sm">
        <span>
          La PC de GTG.BIDATA está apagada o no responde. <strong>Modo solo lectura</strong>: puedes consultar
          productos; para guardar cambios espera a que la PC esté encendida.
        </span>
        <button type="button" className="btn-secondary" onClick={onRetry} disabled={retrying} aria-busy={retrying}>
          {retrying ? 'Reintentando…' : 'Reintentar conexión'}
        </button>
      </div>

      {error && (
        <p role="alert" className="mb-3 text-sm text-[var(--color-danger)]">
          {error}
        </p>
      )}

      {!token ? (
        <form onSubmit={entrar} className="flex max-w-sm flex-col gap-3">
          <h1 className="page-title">Consultar productos</h1>
          <label className="flex flex-col gap-1 text-sm">
            Usuario
            <input name="usuario" required autoComplete="username" className="input-field" />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Contraseña
            <input name="clave" type="password" required autoComplete="current-password" className="input-field" />
          </label>
          <button type="submit" className="btn-primary" disabled={ocupado} aria-busy={ocupado}>
            Entrar
          </button>
        </form>
      ) : (
        <>
          <form onSubmit={buscar} className="mb-4 flex gap-2">
            <input
              aria-label="Buscar por modelo, SKU o descripción"
              placeholder="Modelo, SKU o descripción"
              value={texto}
              onChange={(e) => setTexto(e.target.value)}
              className="input-field flex-1"
              autoFocus
            />
            <button type="submit" className="btn-primary" disabled={ocupado} aria-busy={ocupado}>
              Buscar
            </button>
          </form>

          {elegido ? (
            <section>
              <button type="button" className="btn-secondary mb-3" onClick={() => setElegido(null)}>
                Volver a la lista
              </button>
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
                {[...CAMPOS.map(([k, l]) => [l, elegido[k] ?? ''] as [string, string]), ...pares(elegido)]
                  .filter(([, v]) => v)
                  .map(([l, v], i) => (
                    <div key={i} className="contents">
                      <dt className="font-semibold">{l}</dt>
                      <dd className="whitespace-pre-wrap break-words">{v}</dd>
                    </div>
                  ))}
              </dl>
            </section>
          ) : (
            productos && (
              <ul className="flex flex-col gap-1">
                {productos.length === 0 && <li className="text-sm">Sin resultados.</li>}
                {productos.map((p) => (
                  <li key={p.modelo_norm}>
                    <button type="button" className="btn-secondary w-full text-left" onClick={() => setElegido(p)}>
                      <strong>{p.modelo}</strong> · {p.sku} · {p.descripcion_corta}
                    </button>
                  </li>
                ))}
                {productos.length === 50 && <li className="text-xs">Se muestran los primeros 50; afina la búsqueda.</li>}
              </ul>
            )
          )}
        </>
      )}
    </div>
  )
}
