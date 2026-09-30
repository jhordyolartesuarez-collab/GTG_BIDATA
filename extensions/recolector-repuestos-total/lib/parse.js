// Lógica PURA del recolector (sin DOM ni chrome.*): se prueba con `node --test`.
// Forma de la fila que produce = las 8 columnas que espera
// FICHAS TOGROUP > Repuestos TOTAL (backend/app/services/repuestos_total_service.py):
// Modelo | Descripción (vacía: se completa desde ZK) | N.º de parte AMS | Unidad |
// Peso (kg) | Fácil de dañar | Equipo (CÓDIGO;Nombre) | Compatibles (modal togroup, celdas con |)

const INICIO_FORMULA = /^[=+\-@]/

export function limpiarCelda(valor) {
  return String(valor ?? '').replace(/[\t\r\n]+/g, ' ').replace(/\s+/g, ' ').trim()
}

/** Un modelo por línea; quita vacíos y repetidos (sin distinguir mayúsculas). */
export function dividirModelos(texto) {
  const vistos = new Set()
  const modelos = []
  const rechazados = []
  for (const linea of String(texto ?? '').split(/\r?\n/)) {
    const m = limpiarCelda(linea)
    if (!m) continue
    if (/\t/.test(linea.trim())) {
      rechazados.push({ modelo: m, motivo: 'La línea trae varias columnas (tabulación); pegá solo el modelo.' })
      continue
    }
    if (INICIO_FORMULA.test(m)) {
      rechazados.push({ modelo: m, motivo: 'Empieza por =, +, - o @: Excel lo tomaría como fórmula.' })
      continue
    }
    const clave = m.toUpperCase()
    if (vistos.has(clave)) continue
    vistos.add(clave)
    modelos.push(m)
  }
  return { modelos, rechazados }
}

/** "0.81", "0,81", "0.81 kg" -> "0.81". Cualquier otra forma (otra unidad, miles,
 * negativo, texto) -> null: no se adivina. */
export function parsearPeso(texto) {
  const m = String(texto ?? '').match(/^\s*(\d+(?:[.,]\d+)?)\s*(?:kg)?\s*$/i)
  return m ? m[1].replace(',', '.') : null
}

/** innerText del modal "Compatible" -> celdas separadas por | (formato que
 * parsea `parsear_modal_compatibles` en el backend). */
export function modalAPipes(innerText) {
  return String(innerText ?? '').split(/[\t\r\n]+/).map(limpiarCelda).filter(Boolean).join('|')
}

/** El primer dato del modal debe ser el N.º de parte que dio AMS; si no, el
 * modal es de otro repuesto y se descarta (nunca se adivina). */
export function validarModal(pipes, numeroParte) {
  let celdas = pipes.split('|').filter(Boolean)
  if (celdas.slice(0, 3).join('|') === 'Número de parte|Número de repuesto|Código') celdas = celdas.slice(3)
  if (celdas.length === 0) return { ok: false, motivo: 'El modal de compatibles vino vacío.' }
  if (celdas[0] !== limpiarCelda(numeroParte)) {
    return { ok: false, motivo: `El modal es del repuesto ${celdas[0]}, no de ${limpiarCelda(numeroParte)}.` }
  }
  const resto = celdas.length - 1
  if (resto === 0 || resto % 2) {
    return { ok: false, motivo: 'El modal no trae tantos números de repuesto como códigos de equipo.' }
  }
  return { ok: true }
}

/** Filas de la tabla "productos aplicables" de AMS (cada una: textos de sus
 * celdas) -> el primer equipo. Ignora una primera celda que sea solo un
 * índice numérico. Devuelve null si no hay código. */
export function elegirEquipo(filas) {
  for (const fila of filas ?? []) {
    let celdas = (fila ?? []).map(limpiarCelda).filter(Boolean)
    if (celdas.length > 1 && /^\d{1,3}$/.test(celdas[0])) celdas = celdas.slice(1)
    if (celdas.length === 0) continue
    return { codigo: celdas[0], nombre: celdas[1] ?? '' }
  }
  return null
}

/** Arma la fila TSV. `ams`: {numeroParte, unidad, peso, facilDanar, equipo:{codigo,nombre}}.
 * `compat`: texto con | o '' (repuesto que no está en togroup). Lanza Error con el motivo. */
export function construirFilaTsv({ modelo, ams, compat }) {
  const m = limpiarCelda(modelo)
  if (!m) throw new Error('Falta el modelo.')
  if (!ams?.numeroParte) throw new Error('AMS no devolvió el número de parte.')
  if (!ams?.equipo?.codigo) throw new Error('AMS no devolvió el equipo del repuesto.')
  const facil = limpiarCelda(ams.facilDanar)
  if (!/^(yes|no|sí|si)$/i.test(facil)) throw new Error(`«Fácil de dañar» de AMS no es Yes/No: «${facil}».`)
  const peso = ams.peso == null ? '' : limpiarCelda(ams.peso)
  const equipo = `${limpiarCelda(ams.equipo.codigo)};${limpiarCelda(ams.equipo.nombre)}`
  const celdas = [m, '', limpiarCelda(ams.numeroParte), limpiarCelda(ams.unidad), peso, facil, equipo, compat ? limpiarCelda(compat) : '']
  const subceldas = celdas.flatMap((c) => c.split('|'))
  if (celdas.some((c) => c.startsWith('"'))) throw new Error('Un valor empieza por comillas: se leería mal al pegarlo.')
  for (const c of subceldas) {
    if (INICIO_FORMULA.test(c)) throw new Error(`Un valor empieza por =, +, - o @ («${c.slice(0, 20)}»): Excel lo tomaría como fórmula.`)
  }
  return celdas.join('\t')
}

/** Lee los 5 campos de solo lectura de AMS, en el orden en que los muestra la
 * página: N.º de parte, Nombre, Unidad, Peso neto, Fácil de dañar. */
export function interpretarCamposAms(ro) {
  const v = (ro ?? []).map(limpiarCelda)
  if (v.length < 5) return { ok: false, motivo: `AMS mostró ${v.length} campos de solo lectura (se esperaban 5).` }
  const [numeroParte, nombre, unidad, peso, facilDanar] = v
  if (!numeroParte) return { ok: false, motivo: 'AMS no encontró el repuesto (N.º de parte vacío).' }
  const pesoNum = parsearPeso(peso)
  if (peso !== '' && pesoNum === null) return { ok: false, motivo: `Peso de AMS no reconocido: «${peso}» (se espera un número en kg).` }
  return { ok: true, ams: { numeroParte, nombre, unidad, peso: pesoNum, pesoOriginal: peso, facilDanar } }
}
