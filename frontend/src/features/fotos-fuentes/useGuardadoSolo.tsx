// Formularios que se guardan solos (2026-12-12): al dejar de escribir o al salir del campo. Si el guardado
// falla, lo escrito sigue a la vista con su «Reintentar» y nunca se reintenta solo.
import { useEffect, useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { girarMahoraga } from '../../components/feedback/mahoraga'

const ESPERA_GUARDADO_MS = 800

export function useGuardadoSolo<T, R>({ clave, completo, mandar, alGuardar, alFallar }: {
  clave: string
  /** Lo que está a medio escribir no se envía. */
  completo: (valor: T) => boolean
  mandar: (valor: T) => Promise<R>
  alGuardar: (respuesta: R) => void
  alFallar: (error: unknown) => void
}) {
  const [borrador, setBorrador] = useState<T | null>(null)
  const enviado = useRef<string | null>(null) // salir del campo y la espera no mandan lo mismo dos veces
  const guardar = useMutation({
    meta: { visto: true },
    scope: { id: clave }, // de a una y en orden: la última escrita es la que queda
    mutationFn: mandar,
    onSuccess: (r: R, valor: T) => {
      alGuardar(r)
      setBorrador((b) => (b && JSON.stringify(b) !== JSON.stringify(valor) ? b : null)) // lo escrito mientras tanto se queda
      girarMahoraga({ discreta: true })
    },
    onError: alFallar,
    onSettled: () => { enviado.current = null },
  })
  const enviar = (valor: T | null) => {
    if (!valor || !completo(valor) || enviado.current === JSON.stringify(valor)) return
    enviado.current = JSON.stringify(valor)
    guardar.mutate(valor)
  }
  useEffect(() => {
    if (!borrador) return
    const espera = setTimeout(() => enviar(borrador), ESPERA_GUARDADO_MS)
    return () => clearTimeout(espera)
    // Solo lo escrito arma la espera: si el guardado falla no se reintenta solo.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [borrador])

  const aviso = (
    <p className="mt-1 text-xs text-[var(--color-text-muted)]" role="status">
      {guardar.isPending ? 'Guardando…'
        : borrador && !completo(borrador) ? 'Se guarda solo al completar largo x ancho x alto.'
        : guardar.isError && borrador ? (
          <span className="text-[var(--color-danger)]">
            No se guardó. <button type="button" className="underline" onClick={() => enviar(borrador)}>Reintentar</button>
          </span>
        ) : guardar.isSuccess && !borrador ? 'Guardado ✓' : 'Se guarda solo.'}
    </p>
  )
  return { borrador, setBorrador, enviar, aviso, guardando: guardar.isPending }
}
