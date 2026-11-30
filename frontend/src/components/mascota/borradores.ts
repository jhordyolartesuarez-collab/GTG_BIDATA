// Fase 7D (docs/MASCOTA.md): un cambio en varios productos queda como BORRADORES (base auxiliar, /api/drafts) y la
// lista de trabajo armada, por el mismo camino que «Enviar a grilla» de Fichas TOGroup. Nunca guarda: la persona
// revisa en la grilla y guarda con la vista previa de siempre. Los borradores son solo del administrador.
import * as productsApi from '../../api/products'
import { getSearchWorkspace, saveLocalChanges, setSearchResults } from '../../features/search/searchWorkspace'
import { buildInitialForm, SINGLE_FIELDS, TEXT_FIELDS } from '../../utils/productForm'
import { parseProductEditSearch } from '../../utils/productRoutes'
import type { Respuesta } from './comandos'

export interface CambioLote { modelo: string; campo: string; valor: string }

const MAX_MODELOS = 50
const ENCONTRADO = new Set(['ENCONTRADO_POR_MODELO', 'ENCONTRADO_POR_SKU'])
const plano = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]/g, '')
/** Etiqueta del editor o nombre lógico -> nombre lógico («Descripción», «L. Negocio», «lnegocio»). */
const NOMBRES = new Map([...SINGLE_FIELDS, ...TEXT_FIELDS].flatMap(([n, e]) => [[plano(n), n], [plano(e), n]]))

/** Qué clave del formulario cambia: un campo del editor, o el valor de la especificación o característica cuya
 * etiqueta es `campo` («Peso» -> valorpunto3 si carac3 es PESO). Nunca el Modelo: es la clave de la fila. */
function claveDe(form: Record<string, string>, campo: string): string | null {
  const k = NOMBRES.get(plano(campo)) ?? campo.trim().toLowerCase()
  if (k !== 'modelo' && k in form) return k
  for (const [clave, etiqueta] of Object.entries(form)) {
    const m = /^(campo|carac)(\d+)$/.exec(clave)
    const valor = m && (m[1] === 'campo' ? `valor${m[2]}` : `valorpunto${m[2]}`)
    if (valor && valor in form && etiqueta && plano(etiqueta) === plano(campo)) return valor
  }
  return null
}

export async function prepararBorradores(cambios: CambioLote[], rol: string | undefined): Promise<Respuesta> {
  if (rol !== 'ADMINISTRADOR') return { texto: 'Los borradores son solo del administrador: no preparé nada.' }
  const porModelo = new Map<string, CambioLote[]>()
  for (const c of cambios) {
    const m = String(c?.modelo ?? '').trim()
    if (m) porModelo.set(m, [...(porModelo.get(m) ?? []), c])
  }
  if (porModelo.size === 0) return { texto: 'No me diste ningún modelo: no preparé nada.' }
  if (porModelo.size > MAX_MODELOS) return { texto: `Son ${porModelo.size} modelos; preparo hasta ${MAX_MODELOS} por vez.` }

  // El editor abierto pisa su borrador al salir: ese modelo se cambia en pantalla (escribir_en_campo).
  const abierto = window.location.pathname === '/productos/editar'
    ? parseProductEditSearch(new URLSearchParams(window.location.search)).modelo : null
  const respuesta = await productsApi.busquedaMasiva({ textoPegado: [...porModelo.keys()].join('\n'), tipo: 'modelo' })
  const listos: typeof respuesta.resultados = []
  const lineas: string[] = []
  const avisos: string[] = []
  for (const r of respuesta.resultados) {
    const pedidos = porModelo.get(r.entrada_original)
    if (!pedidos) continue
    if (!ENCONTRADO.has(r.estado) || !r.producto) { avisos.push(`No encontré «${r.entrada_original}».`); continue }
    const modelo = String(r.producto.modelo)
    if (modelo === abierto) { avisos.push(`«${modelo}» está abierto en el editor: ese cámbialo en la pantalla.`); continue }
    // Sobre el borrador que ya tenga (nunca se pierde lo que la persona dejó a medias), completo con la ficha actual.
    const form = { ...buildInitialForm(r.producto), ...getSearchWorkspace().cambiosLocales[modelo] }
    const hechos: string[] = []
    for (const { campo, valor } of pedidos) {
      const clave = claveDe(form, String(campo ?? ''))
      if (!clave) { avisos.push(`«${modelo}» no tiene el campo «${campo}».`); continue }
      const nuevo = String(valor ?? '')
      if (form[clave] !== nuevo) hechos.push(`${campo} «${form[clave]}» → «${nuevo}»`)
      form[clave] = nuevo
    }
    if (hechos.length === 0) continue
    saveLocalChanges(modelo, form, 'Mascota')
    listos.push(r)
    lineas.push(`${modelo}: ${hechos.join('; ')}`)
  }
  if (listos.length === 0) return { texto: ['No dejé ningún borrador.', ...avisos].join('\n') }
  setSearchResults(listos.map((r) => r.entrada_original).join('\n'), 'modelo', { ...respuesta, resultados: listos })
  return {
    texto: [`Dejé borradores en ${listos.length} modelo${listos.length === 1 ? '' : 's'}, sin guardar:`, ...lineas, ...avisos,
      'La persona los revisa en la grilla y guarda con la vista previa (o los descarta en Buscar productos).'].join('\n'),
    botones: [{ etiqueta: 'Revisar en la grilla', ruta: '/productos-grilla?origen=workspace' }],
  }
}
