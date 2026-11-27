// Textos y estado compartido del almacén de repuestos.
import { useEffect, useState } from 'react'
import type { BadgeTone } from '../../components/common/StatusBadge'
import type { EstadoSolicitud, Movimiento, Repuesto, TipoMovimiento } from '../../api/almacen'
import { normalizar } from '../fotos-fuentes/busquedaCatalogo'

export const ESTADO_TEXTO: Record<EstadoSolicitud, string> = {
  ENVIADA: 'Por atender',
  APROBADA: 'Aprobada, por entregar',
  RECHAZADA: 'Rechazada',
  ENTREGADA: 'Entregada',
  CANCELADA: 'Cancelada',
}

export function tonoEstado(estado: EstadoSolicitud): BadgeTone {
  return ({ ENVIADA: 'warning', APROBADA: 'info', RECHAZADA: 'danger', ENTREGADA: 'success', CANCELADA: 'neutral' } as const)[estado]
}

export const TIPO_TEXTO: Record<TipoMovimiento, string> = {
  INVENTARIO_INICIAL: 'Inventario inicial',
  INGRESO: 'Ingreso',
  SALIDA: 'Salida',
  AJUSTE: 'Ajuste',
  ANULACION: 'Anulación',
  DEVOLUCION: 'Devolución',
}

export function referenciaTexto(m: { ref_tipo: string | null; ref_numero: string | null; nota: string | null }): string {
  if (m.ref_numero) return m.ref_numero
  return m.nota ? `Nota: ${m.nota}` : '-'
}

// Sin tildes ni mayúsculas, y "zj5132s" encuentra "ZJ5132-S" (se compara también sin guiones ni espacios).
const compactar = (t: string) => t.replace(/[^a-z0-9]/g, '')

export function textoBuscable(r: Repuesto): string {
  return normalizar([r.codigo, r.sku, r.modelo, r.descripcion, r.familia, r.subfamilia, r.marca].filter(Boolean).join(' '))
}

export function coincide(texto: string, palabras: string[]): boolean {
  const compacto = compactar(texto)
  return palabras.every((p) => texto.includes(p) || (compactar(p) !== '' && compacto.includes(compactar(p))))
}

export function ubicacion(r: { estante: string | null; fila: string | null }): string {
  return r.estante || r.fila ? `${r.estante ?? '?'}-${r.fila ?? '?'}` : 'sin ubicación'
}

export function fechaHora(iso: string | null | undefined): string {
  if (!iso) return '-'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('es', { dateStyle: 'short', timeStyle: 'short' })
}

export const hoy = () => new Date().toLocaleDateString('en-CA') // AAAA-MM-DD local

export function cantidadConSigno(m: Pick<Movimiento, 'cantidad'>): string {
  return m.cantidad > 0 ? `+${m.cantidad}` : String(m.cantidad)
}

/** Estado que sobrevive a recargas y reinicios (lo tipeado nunca se pierde). Si el
 * navegador bloquea el almacenamiento, funciona igual, solo sin recordar. */
export function usePersistente<T>(clave: string, inicial: T): [T, (v: T | ((prev: T) => T)) => void] {
  const [valor, setValor] = useState<T>(() => {
    try {
      const guardado = localStorage.getItem(clave)
      return guardado ? (JSON.parse(guardado) as T) : inicial
    } catch {
      return inicial
    }
  })
  useEffect(() => {
    try {
      localStorage.setItem(clave, JSON.stringify(valor))
    } catch {
      /* sin almacenamiento: solo no se recuerda */
    }
  }, [clave, valor])
  return [valor, setValor]
}

export interface ItemCarrito {
  codigo: string
  descripcion: string
  cantidad: number
}

export const CLAVE_CARRITO = 'almacen.carrito'
