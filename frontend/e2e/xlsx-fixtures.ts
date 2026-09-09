import { execFileSync } from 'node:child_process'
import path from 'node:path'

/**
 * Prepara archivos `.xlsx` para el spec de reimportación.
 *
 * Se apoya en el intérprete del backend por el mismo motivo que
 * `limpiar-usuario-e2e.ts`: editar un OOXML desde Node exigiría reimplementar
 * lo que `openpyxl` ya hace bien, y el archivo tiene que quedar EXACTAMENTE
 * como lo dejaría el Excel del usuario. Estas funciones no tocan el XLSM
 * productivo ni ZK: solo el archivo descargado por el navegador y, en un caso,
 * la base auxiliar de pruebas.
 */

const backendDir = path.resolve(import.meta.dirname, '../../backend')
const python = path.join(backendDir, '.venv', 'Scripts', 'python.exe')

function ejecutar(cuerpo: string): void {
  execFileSync(python, ['-c', `import sys\nsys.path.insert(0, ${JSON.stringify(backendDir)})\n${cuerpo}`], {
    stdio: 'inherit',
  })
}

export interface CambioCelda {
  fila: number
  encabezado: string
  /** `null` vacía la celda, que es lo que el sistema lee como borrado. */
  valor: string | null
}

/** Copia `origen` en `destino` aplicando cambios por (fila, encabezado).
 *
 * Fuerza `data_type = "s"`: sin eso `openpyxl` convertiría en FÓRMULA
 * cualquier valor que empiece por `=`, y el archivo dejaría de parecerse al
 * que produce Excel al escribir texto. */
export function editarXlsx(origen: string, destino: string, cambios: CambioCelda[]): void {
  // Los cambios viajan como JSON y se leen con `json.loads`, no como literal
  // de Python: `JSON.stringify` escribe `null`, que en Python es un NameError.
  // Vaciar una celda es justo el caso que hay que poder expresar.
  ejecutar(`
import json
import openpyxl
wb = openpyxl.load_workbook(${JSON.stringify(origen)})
ws = wb["PRODUCTOS"]
encabezados = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
for cambio in json.loads(${JSON.stringify(JSON.stringify(cambios))}):
    celda = ws.cell(cambio["fila"], encabezados.index(cambio["encabezado"]) + 1)
    celda.value = cambio["valor"]
    if cambio["valor"] is not None:
        celda.data_type = "s"
wb.save(${JSON.stringify(destino)})
wb.close()
`)
}

/** El `export_id` que lleva la metadata del archivo descargado. */
export function leerExportId(archivo: string): string {
  const salida = execFileSync(
    python,
    [
      '-c',
      `import sys\nsys.path.insert(0, ${JSON.stringify(backendDir)})\n` +
        `import openpyxl\nfrom app.services import export_service\n` +
        `wb = openpyxl.load_workbook(${JSON.stringify(archivo)})\n` +
        `print(export_service.leer_manifiesto(wb["GTG_METADATA"])["export_id"])`,
    ],
    { encoding: 'utf-8' },
  )
  return salida.trim()
}

/**
 * Mueve el valor **A** (el exportado) de una celda en la base auxiliar.
 *
 * Es la forma de provocar un conflicto REAL de tres vías sin tocar el XLSM
 * productivo: equivale a "producción cambió después de que exportaste", que es
 * exactamente lo que se quiere probar. El mismo truco que usa
 * `test_import_xlsx.py`, aquí sobre la base local de pruebas.
 */
export function moverValorExportado(exportId: string, posicion: number, columna: string, valor: string): void {
  ejecutar(`
import json
from app.core.config import get_settings
from app.services import history_db
settings = get_settings()
with history_db.session(settings.META_DB_PATH) as conn:
    fila = conn.execute(
        "SELECT valores_json FROM export_rows WHERE export_id = ? AND posicion = ?",
        (${JSON.stringify(exportId)}, ${posicion}),
    ).fetchone()
    valores = json.loads(fila["valores_json"])
    valores[${JSON.stringify(columna)}] = ${JSON.stringify(valor)}
    conn.execute(
        "UPDATE export_rows SET valores_json = ? WHERE export_id = ? AND posicion = ?",
        (json.dumps(valores, ensure_ascii=False, sort_keys=True), ${JSON.stringify(exportId)}, ${posicion}),
    )
`)
}
