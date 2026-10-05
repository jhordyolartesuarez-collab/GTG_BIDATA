// Las reglas de cada tipo de foto de fuentes, en un solo lugar: las usa la cámara de la
// hoja de revisión y la de la captura del modelo, y se ven sobre la imagen en vivo y en el
// desplegable de tipos para que quien fotografía sepa qué se espera de cada uno.
import type { TipoFuente } from '../../api/fotosFuentes'
import type { GrupoCamara } from '../../components/camera/CameraCapture'

/** Producto, Manual y Especificaciones van en el desplegable; Evidencia aparte (queda a un toque). */
export const GRUPOS_CAMARA: GrupoCamara<TipoFuente>[] = [
  {
    valor: 'ALLI', etiqueta: 'Producto', enMenu: true, video: true,
    regla: 'Producto en buen estado, sin observaciones. Foto o video.',
    consejos: [
      'La primera foto es el producto completo.',
      'Elige Foto o Video con el selector de abajo (el video se graba aquí mismo).',
      '¿Ves un daño, algo que falta o una diferencia? Eso va en Evidencia, no en Producto.',
    ],
  },
  {
    valor: 'MAN', etiqueta: 'Manual', enMenu: true, exigeHoja: true,
    regla: 'Solo hojas legibles, una por una y en orden.',
    consejos: [
      'Pon la hoja sobre una superficie lisa y de otro color.',
      'Que se vean las 4 esquinas y que la hoja llene la pantalla.',
      'Espera el aviso verde «Hoja lista» y no muevas el celular: la foto se endereza sola.',
      'Si ya tienes el manual en PDF, impórtalo desde la captura del modelo.',
    ],
  },
  {
    valor: 'ESPEC', etiqueta: 'Especificaciones', enMenu: true,
    regla: 'Opcional. Recomendado: fotos de las etiquetas del producto.',
    consejos: [
      'Etiqueta del producto: modelo, voltaje, potencia y número de serie.',
      'Etiqueta de la caja.',
      'Placa, grabado o tabla impresa, si el producto la tiene.',
      'Una etiqueta que se lee evita dudas al armar la ficha.',
    ],
  },
  {
    valor: 'OBS', etiqueta: 'Evidencia',
    regla: 'Solo lo que muestra la observación: el daño, lo que falta o la diferencia.',
    consejos: [
      'Primer plano del problema y, aparte, una foto que muestre dónde está en el producto o la caja.',
      'Cada foto queda con el motivo de la observación.',
    ],
  },
]

export const GRUPOS_CON_ESCANER: TipoFuente[] = ['MAN', 'ESPEC']

/** La frase que recomienda las etiquetas cuando todavía no hay ninguna foto de Especificaciones. */
export const RECOMENDACION_ETIQUETAS = 'Recomendado: foto de la etiqueta del producto (Especificaciones).'
