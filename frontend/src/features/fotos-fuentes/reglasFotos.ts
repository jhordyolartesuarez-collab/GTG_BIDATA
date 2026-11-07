// Las reglas de cada tipo de foto de fuentes, en un solo lugar: las usa la cámara de la
// hoja de revisión y la de la captura del modelo, y se ven sobre la imagen en vivo y en el
// desplegable de tipos para que quien fotografía sepa qué se espera de cada uno.
import type { TipoFuente } from '../../api/fotosFuentes'
import type { GrupoCamara } from '../../components/camera/CameraCapture'

/** Producto, Manual y Especificaciones van en el desplegable; Evidencia aparte (queda a un toque). */
export const GRUPOS_CAMARA: GrupoCamara<TipoFuente>[] = [
  {
    valor: 'ALLI', etiqueta: 'Producto', enMenu: true, video: true,
    // Orden pedido por el usuario (2026-10-16): primero la caja, después el producto.
    regla: '1 Modelo en la caja · 2 Caja como llegó · 3 Producto como viene · 4 Modelo, accesorios y etiquetas',
    consejos: [
      '1. El modelo impreso en la caja.',
      '2. La caja tal como se recibió.',
      '3. El producto tal como viene dentro.',
      '4. El modelo del producto, sus accesorios y la etiqueta de cada uno.',
      'Foto o Video con el selector de abajo (el video se graba aquí mismo, con sonido).',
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
    valor: 'OBS', etiqueta: 'Evidencia', video: true,
    regla: 'Solo lo que muestra la observación: el daño, lo que falta o la diferencia.',
    consejos: [
      'Primer plano del problema y, aparte, una foto que muestre dónde está en el producto o la caja.',
      'Cada foto queda con el motivo de la observación.',
      'Un ruido, una pieza suelta o algo que no funciona: mejor en Video, con el selector de abajo.',
    ],
  },
]

export const GRUPOS_CON_ESCANER: TipoFuente[] = ['MAN', 'ESPEC']

/** La frase que recomienda las etiquetas cuando todavía no hay ninguna foto de Especificaciones. */
export const RECOMENDACION_ETIQUETAS = 'Recomendado: foto de la etiqueta del producto (Especificaciones).'
