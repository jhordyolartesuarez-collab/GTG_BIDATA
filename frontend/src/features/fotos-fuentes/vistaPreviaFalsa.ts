// Datos de prueba de la vista previa de un informe (solo para las pruebas):
// la forma exacta que devuelve `POST .../informe-marketing/vista-previa`.
import type { AreaInforme, HojaInforme, TextoHoja, VistaPreviaInforme } from '../../api/fotosFuentes'

const texto = (clave: TextoHoja['clave'], valor: string, extra: Partial<TextoHoja> = {}): TextoHoja => ({
  clave, texto: valor, x: 160, y: 300, anchor: 'ls', tam: 29, color: '#000000', nota: null, ...extra,
})

export function vistaFalsa(areas: AreaInforme[] = [], cambios: {
  titulo?: string; subtitulo?: string; encabezado?: string; etiqueta?: string; notas?: string[]
} = {}, extra: Partial<VistaPreviaInforme> = {}): VistaPreviaInforme {
  const subtituloOriginal = areas.length ? `Packing 1 – observaciones ${areas.join(' y ')}` : 'Packing 1'
  const notasOriginales = ['Nota: Caja golpeada - (CCA)']
  const notas = cambios.notas ?? notasOriginales
  const encabezado = cambios.encabezado ?? 'Modelo: MOD-A - SKU: 24001'
  const etiqueta = cambios.etiqueta ?? 'PRODUCTO NUEVO'
  const hoja1: HojaInforme = {
    indice: 1, modelo: 'MOD-A', parte: 1, partes: 1, notas_recortadas: false,
    textos: [
      texto('titulo', cambios.titulo ?? 'PRODUCTO NUEVO & OBSERVACIONES – ÁREA DE MARKETING', { anchor: 'ms', x: 877 }),
      texto('subtitulo', cambios.subtitulo ?? subtituloOriginal, { anchor: 'ms', x: 877, tam: 33 }),
      texto('encabezado', encabezado),
      ...(etiqueta ? [texto('etiqueta', etiqueta, { x: 700 })] : []),
      ...notas.filter((n) => n.trim()).map((n, i) => texto('nota', n, { y: 1000 + i * 35, nota: i })),
      texto('pie', 'P2026-1 · 1 de 2', { anchor: 'ms', x: 877, y: 1204, color: '#8c8c8c', tam: 21 }),
      texto('parcial', 'INFORME PARCIAL', { anchor: 'rs', x: 1594, y: 56, color: '#92400e', tam: 23 }),
    ],
    fotos: [{ tipo: 'ALLI', indice: 0, v: '111', clave: 'ALLI:0:111', x: 160, y: 320, w: 470, h: 400 }],
  }
  const hoja2: HojaInforme = {
    indice: 2, modelo: 'MOD-B', parte: 1, partes: 1, notas_recortadas: false,
    textos: [texto('encabezado', 'Modelo: MOD-B - SKU: 24002'), texto('nota', 'Nota: pendiente de revisión', { nota: 0 })],
    fotos: [],
  }
  return {
    ancho: 1754, alto: 1240, parcial: true, nombre: 'Informe_marketing_P2026-1_PARCIAL.pdf', areas,
    portada: {
      titulo: cambios.titulo ?? 'PRODUCTO NUEVO & OBSERVACIONES – ÁREA DE MARKETING',
      titulo_original: 'PRODUCTO NUEVO & OBSERVACIONES – ÁREA DE MARKETING',
      subtitulo: cambios.subtitulo ?? subtituloOriginal, subtitulo_original: subtituloOriginal,
    },
    modelos: [
      {
        modelo: 'MOD-A', sku: '24001', encabezado, encabezado_original: 'Modelo: MOD-A - SKU: 24001',
        etiqueta, etiqueta_original: 'PRODUCTO NUEVO', notas, notas_originales: notasOriginales,
      },
      {
        modelo: 'MOD-B', sku: '24002', encabezado: 'Modelo: MOD-B - SKU: 24002', encabezado_original: 'Modelo: MOD-B - SKU: 24002',
        etiqueta: 'PRODUCTO NUEVO', etiqueta_original: 'PRODUCTO NUEVO',
        notas: ['Nota: pendiente de revisión'], notas_originales: ['Nota: pendiente de revisión'],
      },
    ],
    paginas: [hoja1, hoja2],
    ...extra,
  }
}
