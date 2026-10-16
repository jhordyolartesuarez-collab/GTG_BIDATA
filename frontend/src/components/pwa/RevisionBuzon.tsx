// Etapa 2 del buzón: con la PC apagada se puede dejar el veredicto de calidad de un modelo del packing.
// Queda PENDIENTE en Supabase; al encender, la PC lo valida y lo aplica (o lo rechaza con el motivo).
// Lo tipeado sobrevive a recargas (borrador local) y reintentar no duplica (mismo clienteId).
import { useEffect, useState, type FormEvent } from 'react'
import type { ChipObservacion } from '../../api/fotosFuentes'
import { enviarVeredicto, misEnvios, type Envio, type Veredicto } from '../../api/supabaseLectura'
import { ObservacionChips } from '../../features/fotos-fuentes/ObservacionChips'

const CLAVE = 'gtg-buzon-borrador'
type Borrador = Veredicto & { clienteId: string }

const nuevo = (b?: Partial<Borrador>): Borrador => ({
  prefijo: b?.prefijo ?? String(new Date().getFullYear()), numero: b?.numero ?? 0, modelo: '',
  veredicto: 'CONFORME', chips: [], texto: '', clienteId: crypto.randomUUID(),
})

function leer(): Borrador {
  try {
    const b = JSON.parse(localStorage.getItem(CLAVE) ?? 'null') as Borrador | null
    return b?.clienteId ? b : nuevo()
  } catch {
    return nuevo()
  }
}

const ESTADO: Record<Envio['estado'], string> = { PENDIENTE: 'Pendiente (espera a la PC)', APLICADO: 'Aplicado ✓', RECHAZADO: 'Rechazado' }

export function RevisionBuzon({ token, correr }: { token: string; correr: (accion: () => Promise<void>) => Promise<void> }) {
  const [b, setB] = useState<Borrador>(leer)
  const [envios, setEnvios] = useState<Envio[] | null>(null)
  const [aviso, setAviso] = useState<string | null>(null)
  useEffect(() => {
    try { localStorage.setItem(CLAVE, JSON.stringify(b)) } catch { /* sin almacenamiento: solo se pierde al recargar */ }
  }, [b])

  const actualizar = () => correr(async () => setEnvios(await misEnvios(token)))
  useEffect(() => { void actualizar() }, [token]) // eslint-disable-line react-hooks/exhaustive-deps

  function enviar(ev: FormEvent) {
    ev.preventDefault()
    setAviso(null)
    const { clienteId, ...v } = b
    void correr(async () => {
      await enviarVeredicto(token, { ...v, modelo: v.modelo.trim().toUpperCase(), chips: v.veredicto === 'OBSERVACION' ? v.chips : [] }, clienteId)
      setAviso(`Enviado: ${v.modelo.trim().toUpperCase()}. Se aplica cuando la PC esté encendida.`)
      setB(nuevo(b))
      setEnvios(await misEnvios(token))
    })
  }

  const alternar = (chip: ChipObservacion) =>
    setB({ ...b, chips: b.chips.includes(chip) ? b.chips.filter((c) => c !== chip) : [...b.chips, chip] })

  return (
    <section className="flex flex-col gap-4">
      <form onSubmit={enviar} className="flex max-w-xl flex-col gap-3">
        <p className="text-sm">Revisión de calidad sin PC: queda pendiente y la PC la aplica al encender.</p>
        <div className="flex flex-wrap gap-2">
          <label className="flex flex-col gap-1 text-sm">
            Packing (año)
            <input className="input-field w-24" required inputMode="numeric" value={b.prefijo}
              onChange={(e) => setB({ ...b, prefijo: e.target.value.trim() })} />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            N.º packing
            <input className="input-field w-24" required type="number" min={1} value={b.numero || ''}
              onChange={(e) => setB({ ...b, numero: Number(e.target.value) })} />
          </label>
          <label className="flex flex-1 flex-col gap-1 text-sm">
            Modelo
            <input className="input-field" required value={b.modelo} onChange={(e) => setB({ ...b, modelo: e.target.value })} />
          </label>
        </div>
        <div className="flex gap-2" role="radiogroup" aria-label="Veredicto">
          {(['CONFORME', 'OBSERVACION'] as const).map((v) => (
            <button key={v} type="button" role="radio" aria-checked={b.veredicto === v}
              className={b.veredicto === v ? 'btn-primary' : 'btn-secondary'} onClick={() => setB({ ...b, veredicto: v })}>
              {v === 'CONFORME' ? '✓ Conforme' : '⚠ Observación'}
            </button>
          ))}
        </div>
        {b.veredicto === 'OBSERVACION' && (
          <>
            <ObservacionChips chips={b.chips as ChipObservacion[]} onAlternar={alternar} />
            <label className="flex flex-col gap-1 text-sm">
              Nota (opcional)
              <textarea className="input-field" rows={2} maxLength={500} value={b.texto}
                onChange={(e) => setB({ ...b, texto: e.target.value })} />
            </label>
          </>
        )}
        <button type="submit" className="btn-primary self-start" disabled={b.veredicto === 'OBSERVACION' && b.chips.length === 0}>
          Enviar revisión
        </button>
        {aviso && <p role="status" className="text-sm">{aviso}</p>}
      </form>

      <div>
        <div className="mb-2 flex items-center gap-2">
          <h2 className="font-semibold">Mis envíos</h2>
          <button type="button" className="btn-secondary text-sm" onClick={() => void actualizar()}>Actualizar</button>
        </div>
        <ul className="flex flex-col gap-1 text-sm">
          {envios?.length === 0 && <li>Todavía no enviaste nada.</li>}
          {envios?.map((e) => (
            <li key={e.id} className="rounded border border-[var(--color-border)] p-2">
              <strong>{e.payload.modelo}</strong> · P{e.payload.prefijo}-{e.payload.numero} ·{' '}
              {e.tipo === 'FOTO' ? 'Foto' : e.payload.veredicto === 'CONFORME' ? 'Conforme' : 'Observación'} ·{' '}
              {ESTADO[e.estado]}{e.motivo ? `: ${e.motivo}` : ''}
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}
