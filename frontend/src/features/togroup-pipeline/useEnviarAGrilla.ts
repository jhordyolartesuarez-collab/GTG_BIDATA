import { useMutation } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import * as productsApi from '../../api/products'
import { saveLocalChanges, setSearchResults } from '../search/searchWorkspace'
import { mapearTogroupItemAGrilla } from './togroupToGrid'
import type { TogroupBatchItem } from '../../types/api'

/** Fase 2026-09-09: "Enviar a grilla" -- precarga en /productos-grilla los
 * campos que la IA ya completó, vía el MISMO mecanismo real que "Editar
 * resultados en grilla" de ProductsListPage (busquedaMasiva + workspace).
 * Nunca guarda nada: solo precarga `cambiosLocales`, el guardado real lo
 * sigue haciendo el usuario desde la grilla (safe_save_service). */
export function useEnviarAGrilla() {
  const navigate = useNavigate()
  return useMutation({
    mutationFn: async (items: TogroupBatchItem[]) => {
      const modelos = items.map((it) => it.modelo_resuelto ?? it.codigo_ingresado)
      const resultado = await productsApi.busquedaMasiva({ textoPegado: modelos.join('\n'), tipo: 'modelo' })
      const porModelo = new Map(items.map((it) => [it.modelo_resuelto ?? it.codigo_ingresado, it]))
      const sinCargar: string[] = []
      for (const r of resultado.resultados) {
        const item = porModelo.get(r.entrada_original)
        const encontrado = r.estado === 'ENCONTRADO_POR_MODELO' || r.estado === 'ENCONTRADO_POR_SKU'
        if (encontrado && r.producto && item) {
          saveLocalChanges(String(r.producto.modelo), mapearTogroupItemAGrilla(item), 'Fichas TOGroup')
        } else {
          // No está en BD_PRODUCTOS todavía, pero si ZK lo resuelve sin
          // ambigüedad, precargamos igual bajo el Modelo de ZK (T6) -- es la
          // clave que va a tener la fila cuando CreateFromZkPage la cree, así
          // que "Alta desde ZK" ya llega con lo de Copilot puesto. Sigue
          // yendo a `sinCargar`: falta el paso de creación, esto no lo salta.
          if (item && r.zk?.clasificacion === 'SOLO_EN_ZK_COINCIDENCIA_UNICA' && r.zk.datos?.modelo) {
            saveLocalChanges(r.zk.datos.modelo, mapearTogroupItemAGrilla(item), 'Fichas TOGroup')
          }
          sinCargar.push(r.entrada_original)
        }
      }
      setSearchResults(resultado.resultados.map((r) => r.entrada_original).join('\n'), 'modelo', resultado)
      return { total: items.length, sinCargar }
    },
    onSuccess: (res) => {
      // Fase 2026-09-10: si TODOS los modelos se precargaron, directo a la
      // grilla (cero fricción extra). Si falta alguno, nos quedamos en esta
      // página y lo mostramos inline con un link por modelo a "Alta desde
      // ZK" (ver banner más abajo) en vez del window.alert genérico de
      // antes -- el usuario sigue pudiendo ir a la grilla con los que sí
      // cargaron desde ese mismo banner.
      if (res.sinCargar.length === 0) navigate('/productos-grilla?origen=workspace')
    },
  })
}
