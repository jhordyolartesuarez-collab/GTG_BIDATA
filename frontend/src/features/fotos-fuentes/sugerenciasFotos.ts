import type { ChipObservacion } from '../../api/fotosFuentes'

const POR_CHIP: Record<ChipObservacion, string[]> = {
  'Accesorio faltante (CCA)': [
    'Todos los accesorios que SÍ vinieron, extendidos',
    'Interior de la caja vacía',
    'Lista de contenido o manual donde figura el accesorio',
  ],
  'Caja Rota (CCA)': [
    'Las caras de la caja con el daño',
    'Primer plano del daño',
    'Etiqueta de la caja (modelo/lote)',
  ],
  'Observación de caja (CCA)': [
    'La caja completa mostrando la doble cinta o la parte chancada',
    'Primer plano del detalle',
  ],
  'Cambio de descripción (BIDATA)': [
    'Placa o etiqueta técnica legible',
    'Producto completo',
    'Caja con el nombre comercial',
  ],
  'Agregar a la web (ID)': [
    'Primer plano de lo que la web no muestra',
    'Producto completo con ese detalle a la vista',
  ],
  'Diferencia de Diseño (ID)': [
    'Producto completo, frente y lateral, en el mismo ángulo que la referencia',
    'Primer plano de la diferencia',
  ],
}

const GENERICAS = ['Producto completo', 'Placa o etiqueta', 'Accesorios']

/** Fotos que conviene tomar según los motivos marcados (sin repetir líneas). */
export function sugerenciasParaChips(chips: ChipObservacion[]): string[] {
  if (chips.length === 0) return GENERICAS
  return [...new Set(chips.flatMap((c) => POR_CHIP[c] ?? []))]
}
