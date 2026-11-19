// Textos editados en la vista previa de un informe (2026-10-07): qué cambió la
// persona respecto del texto original, y dónde se recuerdan en este dispositivo
// (por packing y tipo de informe) para no perderlos al cerrar la vista previa.
// Nunca se guardan en el servidor: solo viajan al pedir el PDF.
import type { AreaInforme, ModeloEditado, ModeloInforme, TextosInforme, VistaPreviaInforme } from '../../api/fotosFuentes'

export type CampoModelo = 'encabezado' | 'etiqueta' | 'notas'

/** Mismos nombres que el menú de descarga del visor. */
export function tituloInforme(areas: AreaInforme[]): string {
  if (!areas.length) return 'Informe completo'
  if (areas.length === 1 && areas[0] === 'ID') return 'Informe ID (marketing)'
  return `Informe ${areas.join(' y ')}`
}

export const claveTextos = (prefijo: string, numero: number, areas: AreaInforme[]) =>
  `fotos-fuentes:informe-textos:${prefijo}-${numero}:${areas.length ? areas.join(',') : 'completo'}`

const esTexto = (v: unknown): v is string => typeof v === 'string'

/** Lo guardado en este equipo, solo si tiene la forma esperada (lo demás se descarta). */
export function leerTextosGuardados(clave: string): TextosInforme {
  let datos: unknown
  try {
    const crudo = localStorage.getItem(clave)
    datos = crudo ? JSON.parse(crudo) : null
  } catch {
    return {}
  }
  if (!datos || typeof datos !== 'object' || Array.isArray(datos)) return {}
  const d = datos as Record<string, unknown>
  const textos: TextosInforme = {}
  if (esTexto(d.titulo)) textos.titulo = d.titulo
  if (esTexto(d.subtitulo)) textos.subtitulo = d.subtitulo
  if (d.modelos && typeof d.modelos === 'object' && !Array.isArray(d.modelos)) {
    const modelos: NonNullable<TextosInforme['modelos']> = {}
    for (const [modelo, campos] of Object.entries(d.modelos as Record<string, unknown>)) {
      if (!campos || typeof campos !== 'object') continue
      const c = campos as Record<string, unknown>
      const limpio: ModeloEditado = {}
      if (esTexto(c.encabezado)) limpio.encabezado = c.encabezado
      if (esTexto(c.etiqueta)) limpio.etiqueta = c.etiqueta
      if (Array.isArray(c.notas) && c.notas.every(esTexto)) limpio.notas = c.notas
      if (c.quitado === true) limpio.quitado = true
      if (Array.isArray(c.fotos_quitadas) && c.fotos_quitadas.length && c.fotos_quitadas.every(esTexto)) limpio.fotos_quitadas = c.fotos_quitadas
      if (Object.keys(limpio).length) modelos[modelo] = limpio
    }
    if (Object.keys(modelos).length) textos.modelos = modelos
  }
  return textos
}

export function guardarTextos(clave: string, textos: TextosInforme): void {
  try {
    if (hayCambios(textos)) localStorage.setItem(clave, JSON.stringify(textos))
    else localStorage.removeItem(clave)
  } catch {
    // Sin almacenamiento solo se pierde el recuerdo de lo editado en este dispositivo.
  }
}

export const hayCambios = (t: TextosInforme) =>
  t.titulo !== undefined || t.subtitulo !== undefined || Object.keys(t.modelos ?? {}).length > 0

const igualesNotas = (a: string[], b: string[]) => a.length === b.length && a.every((x, i) => x === b[i])

/** Notas del cuadro de texto, una por línea, tal cual se escriben (así el cuadro
 * no se "come" el Enter mientras se escribe); las vacías no viajan (`paraEnviar`). */
export const notasDelTexto = (texto: string): string[] => texto.split('\n')

/** Lo que se manda al servidor: sin notas vacías. */
export function paraEnviar(textos: TextosInforme): TextosInforme {
  if (!textos.modelos) return textos
  const modelos = Object.fromEntries(Object.entries(textos.modelos).map(([modelo, campos]) => [
    modelo, campos.notas ? { ...campos, notas: campos.notas.filter((n) => n.trim()) } : campos,
  ]))
  return { ...textos, modelos }
}

/** Cambia lo editado de un modelo; un modelo sin nada editado deja de contar. */
function conModelo(textos: TextosInforme, modelo: string, cambio: (actual: ModeloEditado) => void): TextosInforme {
  const modelos = { ...(textos.modelos ?? {}) }
  const actual = { ...(modelos[modelo] ?? {}) }
  cambio(actual)
  if (Object.keys(actual).length) modelos[modelo] = actual
  else delete modelos[modelo]
  const resto: TextosInforme = { ...textos }
  delete resto.modelos
  return Object.keys(modelos).length ? { ...resto, modelos } : resto
}

/** Cambia un campo de un modelo; si vuelve a ser igual al original, deja de contar como editado. */
export function conCampo(
  textos: TextosInforme, m: ModeloInforme, campo: CampoModelo, valor: string | string[],
): TextosInforme {
  const original = campo === 'encabezado' ? m.encabezado_original : campo === 'etiqueta' ? m.etiqueta_original : m.notas_originales
  const igual = Array.isArray(valor) ? igualesNotas(valor, original as string[]) : valor === original
  return conModelo(textos, m.modelo, (actual) => {
    if (igual) delete actual[campo]
    else if (campo === 'notas') actual.notas = valor as string[]
    else actual[campo] = valor as string
  })
}

/** Saca el modelo entero de este PDF (o lo vuelve a poner). */
export const conQuitado = (textos: TextosInforme, modelo: string, quitado: boolean) => conModelo(textos, modelo, (actual) => {
  if (quitado) actual.quitado = true
  else delete actual.quitado
})

/** Las fotos del modelo que no van en este PDF (`[]` = vuelven todas); el servidor reacomoda las demás. */
export const conFotosQuitadas = (textos: TextosInforme, modelo: string, claves: string[]) => conModelo(textos, modelo, (actual) => {
  if (claves.length) actual.fotos_quitadas = [...new Set(claves)]
  else delete actual.fotos_quitadas
})

export const fotosQuitadas = (textos: TextosInforme, modelo: string): string[] => textos.modelos?.[modelo]?.fotos_quitadas ?? []

export const modelosQuitados = (textos: TextosInforme): string[] =>
  Object.entries(textos.modelos ?? {}).filter(([, c]) => c.quitado).map(([modelo]) => modelo)

export function conPortada(
  textos: TextosInforme, vista: VistaPreviaInforme, campo: 'titulo' | 'subtitulo', valor: string,
): TextosInforme {
  const original = campo === 'titulo' ? vista.portada.titulo_original : vista.portada.subtitulo_original
  const siguiente = { ...textos }
  if (valor === original) delete siguiente[campo]
  else siguiente[campo] = valor
  return siguiente
}

/** El valor que se ve en cada campo: lo editado o, si no, el original. */
export function valorModelo(textos: TextosInforme, m: ModeloInforme, campo: CampoModelo): string {
  const editado = textos.modelos?.[m.modelo]?.[campo]
  if (campo === 'notas') return ((editado as string[] | undefined) ?? m.notas_originales).join('\n')
  return (editado as string | undefined) ?? (campo === 'encabezado' ? m.encabezado_original : m.etiqueta_original)
}

export const campoEditado = (textos: TextosInforme, modelo: string, campo: CampoModelo) =>
  textos.modelos?.[modelo]?.[campo] !== undefined
