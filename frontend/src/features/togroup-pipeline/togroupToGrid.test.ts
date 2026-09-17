import { describe, it, expect } from 'vitest'
import { mapearTogroupItemAGrilla } from './togroupToGrid'
import type { TogroupBatchItem } from '../../types/api'

const ITEM_BASE: TogroupBatchItem = {
  codigo_ingresado: 'TAC0501', modelo_resuelto: 'TAC0501', estado: 'LISTO',
  estado_scraping: 'Encontrado', estado_copilot: 'Listo',
  sku_ingresado: null, descripcion: null,
  especificaciones: null, aplicacion: null, recomendacion: null, observacion: null,
  accesorios: null, empaque: null, medida: null, peso: null,
  pregunta_auditoria: null, observacion_resolucion: null,
  prompt_preparado: true, prompt_version: 'custom', preparado_en: '2026-09-09T00:00:00',
  respuesta_cruda_copilot: null, perfil_copilot: null, copilot_chat_url: null,
  copilot_intentos: 1, copilot_enviado_en: null, copilot_respondido_en: null,
  copilot_error: null, normalizacion_reasoning_aplicada: false,
  normalizacion_etiquetas_aplicada: false,
  copilot_queue_enabled: false, copilot_queued_at: null,
  copilot_envio_registrado: true, auditorias: [],
}

describe('mapearTogroupItemAGrilla', () => {
  it('mapea descripcion/aplicacion/recomendacion(es)/observacion(es) con el plural de la grilla', () => {
    const campos = mapearTogroupItemAGrilla({
      ...ITEM_BASE, descripcion: 'AMOLADORA ANGULAR', aplicacion: 'Corte de metales',
      recomendacion: 'Usar EPP', observacion: 'Sin observaciones',
    })
    expect(campos).toEqual({
      descripcion: 'AMOLADORA ANGULAR', aplicacion: 'Corte de metales',
      recomendaciones: 'Usar EPP', observaciones: 'Sin observaciones',
    })
  })

  it('reparte "Campo;Valor;Campo;Valor" en pares campoN/valorN', () => {
    const campos = mapearTogroupItemAGrilla({
      ...ITEM_BASE, especificaciones: 'Tipo;Taladro percutor;Voltaje;220V;Potencia;1100W',
    })
    expect(campos.campo1).toBe('Tipo')
    expect(campos.valor1).toBe('Taladro percutor')
    expect(campos.campo2).toBe('Voltaje')
    expect(campos.valor2).toBe('220V')
    expect(campos.campo3).toBe('Potencia')
    expect(campos.valor3).toBe('1100W')
  })

  it('descarta un token final sin par (número impar de tokens)', () => {
    const campos = mapearTogroupItemAGrilla({
      ...ITEM_BASE, especificaciones: 'Tipo;Taladro percutor;Voltaje',
    })
    expect(campos.campo1).toBe('Tipo')
    expect(campos.valor1).toBe('Taladro percutor')
    expect(campos.campo2).toBeUndefined()
    expect(campos.valor2).toBeUndefined()
  })

  it('corta en 31 pares aunque vengan más tokens', () => {
    const tokens: string[] = []
    for (let i = 1; i <= 40; i++) tokens.push(`Campo${i}`, `Valor${i}`)
    const campos = mapearTogroupItemAGrilla({ ...ITEM_BASE, especificaciones: tokens.join(';') })
    expect(campos.campo31).toBe('Campo31')
    expect(campos.valor31).toBe('Valor31')
    expect(campos.campo32).toBeUndefined()
  })

  it('mapea accesorios/medida/peso/empaque a Carac1-4/Valor.1-4 (convención confirmada 2026-09-17)', () => {
    const campos = mapearTogroupItemAGrilla({
      ...ITEM_BASE, accesorios: 'Batería y cargador', empaque: 'Caja individual',
      medida: '42x28x22 cm', peso: '1,64 kg',
    })
    expect(campos.carac1).toBe('Accesorio')
    expect(campos.valorpunto1).toBe('Batería y cargador')
    expect(campos.carac2).toBe('Medida')
    expect(campos.valorpunto2).toBe('42x28x22 cm')
    expect(campos.carac3).toBe('Peso')
    expect(campos.valorpunto3).toBe('1,64 kg')
    expect(campos.carac4).toBe('Empaque')
    expect(campos.valorpunto4).toBe('Caja individual')
  })

  it('campos ausentes/vacíos no se incluyen (nunca sobrescribe con string vacío)', () => {
    const campos = mapearTogroupItemAGrilla(ITEM_BASE)
    expect(campos).toEqual({})
  })
})
