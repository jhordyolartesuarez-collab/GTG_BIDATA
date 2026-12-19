import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { TogroupPipelinePage } from './TogroupPipelinePage'
import { advertenciaWorkers } from './togroupPipelineShared'
import { ConfirmProvider } from '../../components/feedback/ConfirmDialog'
import * as api from '../../api/togroupPipeline'
import { importarExcelImportaciones } from '../../api/fotosFuentes'
import * as productsApi from '../../api/products'
import { ApiClientError } from '../../api/client'
import { clearSearchWorkspace, getSearchWorkspace } from '../search/searchWorkspace'
import type { TogroupBatchEstado, TogroupBatchItem, TogroupFuentes } from '../../types/api'

// Regresión (validación controlada 2026-09-02): el botón "Iniciar lote" usaba
// un token de color inexistente (--color-accent) y dejaba la clase
// `button-loading` puesta SIEMPRE en vez de solo mientras crear.isPending --
// esa clase pone `color: transparent !important` de forma incondicional
// (ver styles/index.css), así que el texto del botón quedaba invisible desde
// la carga inicial de la página, no solo mientras se envía.
vi.mock('../../api/togroupPipeline')
vi.mock('../../api/fotosFuentes', async (original) => ({ ...(await original<object>()), importarExcelImportaciones: vi.fn() }))
// Fase 2026-09-09: "Enviar a grilla" reusa productsApi.busquedaMasiva.
vi.mock('../../api/products')
// PackingPrefijoNumero -> RutaConfigCard es admin-only (Tanda 5) -- esta
// pantalla entera ya es admin-only, mock consistente con eso.
vi.mock('../auth/AuthContext', () => ({ useAuth: () => ({ user: { username: 'prueba', role: 'ADMINISTRADOR' } }) }))

function renderPage(ruta?: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(
    <MemoryRouter initialEntries={ruta ? [ruta] : undefined}>
      <QueryClientProvider client={client}>
        <ConfirmProvider>
          <TogroupPipelinePage />
        </ConfirmProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  )
}

const BASE_ESTADO: TogroupBatchEstado = {
  batch_id: 'abc', usuario: 'qa', estado: 'SCRAPEANDO', paso_actual: 'Preparando...',
  modo: 'modelos', packing_prefix: null, packing_numero: null,
  workers_copilot: 1, creado_at: '', actualizado_at: '', error: null, items: [],
}

describe('TogroupPipelinePage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    clearSearchWorkspace()
    sessionStorage.clear()
  })

  it('un aviso de un lote de otras marcas abre esa pestaña, en su packing', async () => {
    vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, modo: 'otras_marcas', packing_prefix: 'P2026', packing_numero: 91 })
    vi.mocked(api.otrasMarcasPackings).mockResolvedValue(['P2026-95', 'P2026-91'].map((id) => (
      { packing_id: id, prefijo: 'P2026', numero: Number(id.slice(-2)), emp: null, proveedor: null, fecha_descarga: null })))
    vi.mocked(api.otrasMarcasLista).mockResolvedValue(
      { packing_id: 'P2026-91', prefijo: 'P2026', numero: 91, modelos: [], sin_fotos: [], de_togroup: 0, con_ficha: 0 })
    renderPage('/administracion/fichas-togroup?batch=abc&item=EJ-1')
    await waitFor(() => expect(screen.getByRole('tab', { name: 'Otras marcas' })).toHaveAttribute('aria-selected', 'true'))
    expect(await screen.findByLabelText('Packing revisado')).toHaveValue('P2026-91')
    expect(screen.queryByRole('button', { name: 'Iniciar lote' })).toBeNull()
  })

  it('el botón "Iniciar lote" es visible (sin button-loading) antes de enviar', async () => {
    renderPage()
    const boton = await screen.findByRole('button', { name: 'Iniciar lote' })
    expect(boton).not.toHaveAttribute('aria-busy', 'true')
  })

  it('agrega button-loading solo mientras se está creando el lote', async () => {
    let resolver: (v: { batch_id: string }) => void = () => {}
    vi.mocked(api.crearLoteModelos).mockReturnValue(
      new Promise((resolve) => {
        resolver = resolve
      }),
    )
    renderPage()
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
    const boton = screen.getByRole('button', { name: 'Iniciar lote' })
    await user.click(boton)
    expect(boton).toHaveAttribute('aria-busy', 'true')
    resolver({ batch_id: 'abc' })
  })

  // Regresión (misma validación 2026-09-02): react-query pausa
  // `refetchInterval` por defecto en cuanto la pestaña pierde el foco
  // (`refetchIntervalInBackground` es `false` por defecto). Un lote real
  // termina en minutos y el requisito explícito es poder cambiar de pestaña
  // mientras corre -- sin `refetchIntervalInBackground: true` la grilla se
  // quedaba mostrando "Pendiente" para siempre aunque el lote ya hubiera
  // terminado del lado del servidor.
  it('sigue consultando el estado del lote aunque la pestaña quede oculta', async () => {
    vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
    vi.mocked(api.estado).mockResolvedValue(BASE_ESTADO)

    renderPage()
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
    await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))
    await waitFor(() => expect(api.estado).toHaveBeenCalledTimes(1))

    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true })
    document.dispatchEvent(new Event('visibilitychange'))

    // refetchInterval real es 3000ms; refetchIntervalInBackground:true es lo
    // único que permite que este segundo llamado ocurra con la pestaña oculta.
    await waitFor(() => expect(api.estado).toHaveBeenCalledTimes(2), { timeout: 4000 })
  }, 6000)

  // Corte 1.1: modo packing debe existir y usar el endpoint de packing, no el
  // de códigos sueltos -- pedido explícito de la Parte 2 del corte.
  it('modo packing manda prefijo y número, no una lista de códigos', async () => {
    vi.mocked(api.crearLotePacking).mockResolvedValue({ batch_id: 'pk1' })
    renderPage()
    const user = userEvent.setup()
    await user.click(screen.getByRole('radio', { name: 'Packing' }))
    await user.type(screen.getByLabelText('Prefijo (ej. P2026)'), 'P2026')
    await user.type(screen.getByLabelText('Número (ej. 55)'), '55')
    await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))
    expect(api.crearLotePacking).toHaveBeenCalledWith('P2026', 55, false, false)
    expect(api.crearLoteModelos).not.toHaveBeenCalled()
  })

  it('"Scrapear de nuevo" fuerza el scraping aunque el packing ya tenga fuentes', async () => {
    vi.mocked(api.crearLotePacking).mockResolvedValue({ batch_id: 'pk1' })
    renderPage()
    const user = userEvent.setup()
    await user.click(screen.getByRole('radio', { name: 'Packing' }))
    await user.type(screen.getByLabelText('Prefijo (ej. P2026)'), 'P2026')
    await user.type(screen.getByLabelText('Número (ej. 55)'), '55')
    await user.click(screen.getByRole('button', { name: 'Scrapear de nuevo' }))
    expect(api.crearLotePacking).toHaveBeenCalledWith('P2026', 55, true, false)
  })

  it('"Armar desde scrapeados" también existe en lista de modelos y no scrapea', async () => {
    vi.mocked(api.armarLoteDesdeModelos).mockResolvedValue({
      batch_id: 'm1', total: 2, listos: 2, omitidos: [], con_problemas: [],
    })
    renderPage()
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501{enter}SKU2')
    await user.click(screen.getByRole('button', { name: 'Armar desde scrapeados' }))
    expect(api.armarLoteDesdeModelos).toHaveBeenCalledWith(['TAC0501', 'SKU2'], false)
    expect(api.crearLoteModelos).not.toHaveBeenCalled()
  })

  // Corte 1.1 (auditoría de alcance): el selector de workers de Copilot se
  // retiró de la interfaz -- prometía un paralelismo que todavía no existe.
  it('no ofrece un selector de workers de Copilot', () => {
    renderPage()
    expect(screen.queryByText(/workers copilot/i)).not.toBeInTheDocument()
  })

  // Corte 1.1: botón para cancelar un lote activo, y no cuando no lo está.
  it('muestra "Cancelar lote" solo mientras el lote está activo', async () => {
    vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
    vi.mocked(api.estado).mockResolvedValue(BASE_ESTADO)

    renderPage()
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
    await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

    expect(await screen.findByRole('button', { name: 'Cancelar lote' })).toBeInTheDocument()
  })

  it('muestra el estado INTERRUMPIDO de un item con su propio ícono', async () => {
    vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
    vi.mocked(api.estado).mockResolvedValue({
      ...BASE_ESTADO,
      estado: 'INTERRUMPIDO',
      items: [{
        codigo_ingresado: 'TAC0501', modelo_resuelto: 'TAC0501', estado: 'INTERRUMPIDO',
        estado_scraping: 'Interrumpido', estado_copilot: '—',
        sku_ingresado: null, descripcion: null,
        especificaciones: null, aplicacion: null, recomendacion: null, observacion: null,
        accesorios: null, empaque: null, medida: null, peso: null,
        pregunta_auditoria: null, observacion_resolucion: null,
        prompt_preparado: false, prompt_version: null, preparado_en: null,
        respuesta_cruda_copilot: null, perfil_copilot: null, copilot_chat_url: null,
        copilot_intentos: 0, copilot_enviado_en: null, copilot_respondido_en: null,
        copilot_error: null, normalizacion_reasoning_aplicada: false,
        normalizacion_etiquetas_aplicada: false,
        copilot_queue_enabled: false, copilot_queued_at: null,
    copilot_envio_registrado: false, auditorias: [],
      }],
    })

    renderPage()
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
    await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

    expect(await screen.findByText(/Interrumpido/)).toBeInTheDocument()
  })

  // Fase 2A: mensaje claro y específico cuando el archivo real no tiene NEW.
  it('muestra el mensaje claro cuando el packing no tiene columna NEW', async () => {
    vi.mocked(api.crearLotePacking).mockRejectedValue(
      new ApiClientError(422, 'TOGROUP_PACKING_SIN_COLUMNA_NEW', 'mensaje crudo que no debe verse'),
    )
    renderPage()
    const user = userEvent.setup()
    await user.click(screen.getByRole('radio', { name: 'Packing' }))
    await user.type(screen.getByLabelText('Prefijo (ej. P2026)'), 'P2026')
    await user.type(screen.getByLabelText('Número (ej. 55)'), '55')
    await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

    expect(await screen.findByText(
      'El archivo de contenedores no contiene la columna NEW requerida para filtrar este packing.',
    )).toBeInTheDocument()
  })

  const ITEM_BASE: TogroupBatchItem = {
    codigo_ingresado: 'TAC0501', modelo_resuelto: 'TAC0501', estado: 'ESPERANDO_COPILOT',
    estado_scraping: 'Encontrado', estado_copilot: 'Esperando',
    sku_ingresado: null, descripcion: null,
    especificaciones: null, aplicacion: null, recomendacion: null, observacion: null,
    accesorios: null, empaque: null, medida: '42x28x22 cm', peso: '1,64 kg',
    pregunta_auditoria: null, observacion_resolucion: null,
    prompt_preparado: true, prompt_version: 'v2', preparado_en: '2026-09-02T00:00:00',
    respuesta_cruda_copilot: null, perfil_copilot: null, copilot_chat_url: null,
    copilot_intentos: 0, copilot_enviado_en: null, copilot_respondido_en: null,
    copilot_error: null, normalizacion_reasoning_aplicada: false,
        normalizacion_etiquetas_aplicada: false,
    copilot_queue_enabled: false, copilot_queued_at: null,
    copilot_envio_registrado: false, auditorias: [],
  }

  const FUENTES_BASE: TogroupFuentes = {
    modelo: 'TAC0501', sku_ingresado: null, descripcion: 'Descripcion real',
    especificaciones: ['Especificacion 1'], medida: '42x28x22 cm', peso: '1,64 kg',
    imagen: {
      encontrada: true, nombre_archivo: 'TAC0501_A.png', ruta_relativa: 'TAC0501_ALLI/TAC0501_A.png',
      observacion: 'OK', tipo: 'png', tamano_bytes: 12345, regla_seleccion: 'MODELO_A.*',
    },
    manual: {
      encontrada: false, nombre_archivo: null, ruta_relativa: null,
      observacion: 'Carpeta de manual no encontrada', tipo: null, tamano_bytes: null,
      cantidad_paginas: null, regla_seleccion: 'MODELO_UNIDO.pdf',
    },
    observaciones: ['Manual: Carpeta de manual no encontrada'],
  }

  // Fase 2A: "Ver fuentes"/"Ver prompt" solo para items en ESPERANDO_COPILOT.
  it('ofrece Ver fuentes/Ver prompt solo para items en ESPERANDO_COPILOT', async () => {
    vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
    vi.mocked(api.estado).mockResolvedValue({
      ...BASE_ESTADO,
      estado: 'ESPERANDO_COPILOT',
      items: [
        ITEM_BASE,
        {
          ...ITEM_BASE, codigo_ingresado: 'PMST02B', modelo_resuelto: 'PMST02B', estado: 'SCRAPEANDO',
          estado_scraping: 'Buscando', estado_copilot: '—',
          prompt_preparado: false, prompt_version: null, preparado_en: null,
        },
      ],
    })

    renderPage()
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
    await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

    const botonesFuentes = await screen.findAllByRole('button', { name: 'Ver fuentes' })
    expect(botonesFuentes).toHaveLength(1)
  })

  it('abre el panel, muestra el prompt y permite copiarlo', async () => {
    vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
    vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_BASE] })
    vi.mocked(api.fuentesDeItem).mockResolvedValue({
      fuentes: FUENTES_BASE, prompt_version: 'v1', preparado_en: '2026-09-02T00:00:00',
    })
    vi.mocked(api.promptDeItem).mockResolvedValue({
      prompt: 'ESPECIFICACIONES:\nEspecificacion 1\n...',
      prompt_version: 'v1', preparado_en: '2026-09-02T00:00:00', fuentes: FUENTES_BASE,
    })

    renderPage()
    const user = userEvent.setup()
    // userEvent.setup() instala su propio stub de navigator.clipboard --
    // el mock propio debe pisarlo DESPUÉS, nunca antes.
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })

    await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
    await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

    await user.click(await screen.findByRole('button', { name: 'Ver prompt' }))
    const dialogo = within(screen.getByRole('dialog'))
    expect(await dialogo.findByText(/ESPECIFICACIONES:/)).toBeInTheDocument()
    // Medida/peso nunca se muestran como si fueran contenido generado del prompt.
    expect(dialogo.queryByText(/42x28x22/)).not.toBeInTheDocument()

    await user.click(dialogo.getByRole('button', { name: 'Copiar prompt' }))
    expect(writeText).toHaveBeenCalledWith('ESPECIFICACIONES:\nEspecificacion 1\n...')
    expect(await dialogo.findByText('Copiado ✓')).toBeInTheDocument()
  })

  it('muestra alertas de archivos faltantes en el panel de fuentes', async () => {
    vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
    vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_BASE] })
    vi.mocked(api.fuentesDeItem).mockResolvedValue({
      fuentes: FUENTES_BASE, prompt_version: 'v1', preparado_en: '2026-09-02T00:00:00',
    })

    renderPage()
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
    await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

    await user.click(await screen.findByRole('button', { name: 'Ver fuentes' }))
    const alertas = await screen.findAllByText(/Carpeta de manual no encontrada/)
    expect(alertas.length).toBeGreaterThan(0)
  })

  // Fase 2B: bridge Selenium de Copilot.
  describe('bridge de Copilot', () => {
    beforeEach(() => {
      vi.mocked(api.copilotEstado).mockResolvedValue({
        configurado: true, navegador_abierto: false, sesion_aparentemente_iniciada: null,
        ejecucion_activa: false, batch_id_activo: null, modelo_activo: null,
        estado_item_activo: null, ultimo_error: null,
        worker_id: 0, coordinador_habilitado: false, coordinador_corriendo: false, coordinador_n_workers: 0,
        cola_lista_para_reanudar: 0, cola_esperando_copilot: 0,
        cola_prompt_version_autorizada: 'v2',
        candado_interproceso_ocupado: false, candado_interproceso_proposito: null,
      })
    })

    it('pide confirmación explícita antes del primer envío a Copilot', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_BASE] })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))
      await user.click(await screen.findByRole('button', { name: 'Enviar a Copilot' }))
      await user.click(await screen.findByRole('button', { name: 'Cancelar' }))

      expect(api.copilotIniciarEnvio).not.toHaveBeenCalled() // el usuario canceló el confirm
    })

    it('envía a Copilot tras confirmar', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_BASE] })
      vi.mocked(api.copilotIniciarEnvio).mockResolvedValue({
        ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT',
        items: [{ ...ITEM_BASE, estado: 'ENVIANDO_COPILOT', estado_copilot: 'Enviando' }],
      })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))
      await user.click(await screen.findByRole('button', { name: 'Enviar a Copilot' }))
      await user.click(await screen.findByRole('button', { name: 'Confirmar' }))

      expect(api.copilotIniciarEnvio).toHaveBeenCalledWith('abc', 'TAC0501')
      expect(await screen.findByText(/Enviando/)).toBeInTheDocument()
    })

    it('deshabilita "Enviar a Copilot" si ya hay una ejecución activa en otro item', async () => {
      vi.mocked(api.copilotEstado).mockResolvedValue({
        configurado: true, navegador_abierto: true, sesion_aparentemente_iniciada: null,
        ejecucion_activa: true, batch_id_activo: 'abc', modelo_activo: 'PMST02B',
        estado_item_activo: 'PROCESANDO_COPILOT', ultimo_error: null,
        worker_id: 0, coordinador_habilitado: false, coordinador_corriendo: false, coordinador_n_workers: 0,
        cola_lista_para_reanudar: 0, cola_esperando_copilot: 0,
        cola_prompt_version_autorizada: 'v2',
        candado_interproceso_ocupado: false, candado_interproceso_proposito: null,
      })
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_BASE] })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

      expect(await screen.findByRole('button', { name: 'Enviar a Copilot' })).toBeDisabled()
    })

    it('encola varios items seleccionados con un solo confirm, sin dispararlos', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({
        ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT',
        items: [ITEM_BASE, { ...ITEM_BASE, codigo_ingresado: 'PMST02B', modelo_resuelto: 'PMST02B' }],
      })
      vi.mocked(api.copilotEncolar).mockResolvedValue({
        resultados: [
          { codigo_ingresado: 'TAC0501', encolado: true, motivo: null },
          { codigo_ingresado: 'PMST02B', encolado: true, motivo: null },
        ],
      })
      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))
      await screen.findAllByRole('button', { name: 'Enviar a Copilot' })

      await user.click(screen.getByRole('checkbox', { name: 'Seleccionar todos los elegibles' }))
      const boton = screen.getByRole('button', { name: 'Encolar 2 seleccionado(s) a Copilot' })
      await user.click(boton)

      // Un solo diálogo con los 2 juntos, no uno por item.
      expect(await screen.findAllByText(/¿Encolar 2 item\(s\) para Copilot\?/)).toHaveLength(1)
      await user.click(screen.getByRole('button', { name: 'Confirmar' }))

      expect(api.copilotEncolar).toHaveBeenCalledWith('abc', ['TAC0501', 'PMST02B'])
      expect(api.copilotIniciarEnvio).not.toHaveBeenCalled() // encolar nunca dispara el envío
      expect(await screen.findByText(/2 de 2 item\(s\) encolados/)).toBeInTheDocument()
    })

    it('muestra la pregunta de auditoría con un formulario de respuesta', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      const itemAuditoria: TogroupBatchItem = {
        ...ITEM_BASE, estado: 'ESPERANDO_AUDITORIA', estado_copilot: 'Auditoría pendiente',
        pregunta_auditoria: '¿110V o 220V?',
        auditorias: [{ id: 1, pregunta: '¿110V o 220V?', respuesta: null, preguntado_en: '', respondido_en: null, estado: 'PENDIENTE' }],
      }
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [itemAuditoria] })
      vi.mocked(api.copilotResponderAuditoria).mockResolvedValue({
        ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT',
        items: [{ ...ITEM_BASE, estado: 'LISTO', estado_copilot: 'Listo' }],
      })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

      expect(await screen.findByText(/¿110V o 220V\?/)).toBeInTheDocument()
      const campo = screen.getByLabelText('Respuesta a la auditoría de TAC0501')
      await user.type(campo, '220V')
      await user.click(screen.getByRole('button', { name: 'Enviar respuesta' }))

      expect(api.copilotResponderAuditoria).toHaveBeenCalledWith('abc', 'TAC0501', '220V')
    })

    it('ESPERANDO_AUDITORIA con conversación asociada también ofrece "chat nuevo" (chat perdido/cerrado, reportado 2026-09-18)', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      const itemAuditoria: TogroupBatchItem = {
        ...ITEM_BASE, estado: 'ESPERANDO_AUDITORIA', estado_copilot: 'Auditoría pendiente',
        pregunta_auditoria: '¿110V o 220V?', copilot_chat_url: 'https://copilot.microsoft.com/chats/abc',
        copilot_error: 'No se pudo reabrir la conversación de Copilot esperada -- no se envió nada.',
      }
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [itemAuditoria] })
      vi.mocked(api.copilotReintentarManual).mockResolvedValue({
        ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT',
        items: [{ ...itemAuditoria, estado: 'ESPERANDO_COPILOT', estado_copilot: 'Esperando', copilot_chat_url: null }],
      })
      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

      // El motivo real (chat no recuperable) queda visible, no solo la
      // pregunta repetida -- antes de este fix quedaba oculto.
      expect(await screen.findByText(/No se pudo reabrir la conversación/)).toBeInTheDocument()
      await user.click(await screen.findByRole('button', { name: 'Reintentar manualmente (chat nuevo)' }))
      await user.click(await screen.findByRole('button', { name: 'Confirmar' }))

      expect(api.copilotReintentarManual).toHaveBeenCalledWith('abc', 'TAC0501')
    })

    it('muestra el error resumido de un item ERROR_REQUIERE_REVISION, sin "Enviar a Copilot" pero con reintento manual', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      const itemError: TogroupBatchItem = {
        ...ITEM_BASE, estado: 'ERROR_REQUIERE_REVISION', estado_copilot: 'Requiere revisión',
        copilot_error: 'Resultado incierto tras enviar/procesar: timeout',
        respuesta_cruda_copilot: null,
      }
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [itemError] })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

      expect(await screen.findByText(/Resultado incierto tras enviar\/procesar/)).toBeInTheDocument()
      // "Enviar a Copilot" (el envío normal) nunca reaparece para un item ya
      // enviado -- la única vía de vuelta es el reintento manual explícito.
      expect(screen.queryByRole('button', { name: 'Enviar a Copilot' })).not.toBeInTheDocument()
      expect(await screen.findByRole('button', { name: 'Reintentar manualmente (chat nuevo)' })).toBeInTheDocument()
    })

    it('reintento manual: pide confirmación explícita y, si se cancela, no llama a la API', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      const itemError: TogroupBatchItem = {
        ...ITEM_BASE, estado: 'ERROR_REQUIERE_REVISION', estado_copilot: 'Requiere revisión',
        copilot_error: 'Resultado incierto tras enviar/procesar: timeout', respuesta_cruda_copilot: null,
      }
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [itemError] })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))
      await user.click(await screen.findByRole('button', { name: 'Reintentar manualmente (chat nuevo)' }))
      await user.click(await screen.findByRole('button', { name: 'Cancelar' }))

      expect(api.copilotReintentarManual).not.toHaveBeenCalled()
    })

    it('reintento manual: tras confirmar, llama a la API con el código correcto', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      const itemError: TogroupBatchItem = {
        ...ITEM_BASE, estado: 'ERROR_REQUIERE_REVISION', estado_copilot: 'Requiere revisión',
        copilot_error: 'Resultado incierto tras enviar/procesar: timeout', respuesta_cruda_copilot: null,
      }
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [itemError] })
      vi.mocked(api.copilotReintentarManual).mockResolvedValue({
        ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT',
        items: [{ ...itemError, estado: 'ESPERANDO_COPILOT', estado_copilot: 'Esperando' }],
      })
      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))
      await user.click(await screen.findByRole('button', { name: 'Reintentar manualmente (chat nuevo)' }))
      await user.click(await screen.findByRole('button', { name: 'Confirmar' }))

      expect(api.copilotReintentarManual).toHaveBeenCalledWith('abc', 'TAC0501')
    })
  })

  // Fase 2026-09-09: precarga en /productos-grilla los campos que Copilot
  // completó para items LISTO, vía el mismo workspace real que "Editar
  // resultados en grilla" (ProductsListPage) -- nunca guarda nada por sí sola.
  describe('Enviar a grilla', () => {
    function producto(modelo: string): import('../../types/api').Product {
      return {
        excel_row: 5, modelo, sku: '24679', descripcion: 'Descripción original', marca: 'TILER',
        codigo_familia: null, familia: null, codigo_subfamilia: null, subfamilia: null,
        l_negocio: 'MAQUINARIA', orden: '1', aplicacion: '', recomendaciones: '', observaciones: '',
        especificaciones: [], caracteristicas: [], n_orden: '1', avance_actual: null,
        vigente_actual: 'VIGENTE', ft_web_actual: 'SI', columnas_originales: {},
      }
    }

    const ITEM_LISTO: TogroupBatchItem = {
      ...ITEM_BASE, estado: 'LISTO', estado_copilot: 'Listo',
      descripcion: 'AMOLADORA ANGULAR', aplicacion: 'Corte de metales',
      recomendacion: 'Usar EPP', observacion: 'Ninguna',
      especificaciones: 'Voltaje;220V;Potencia;1100W',
      copilot_intentos: 1, copilot_envio_registrado: true,
    }

    it('un item LISTO ofrece "Enviar a grilla" y precarga sus campos antes de navegar', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_LISTO] })
      vi.mocked(productsApi.busquedaMasiva).mockResolvedValue({
        total_recibido: 1, total_validas: 1, total_encontrado: 1, total_no_encontrado: 0,
        total_duplicado: 0, total_ambiguo: 0, total_invalida: 0, tiempo_procesamiento_ms: 1,
        resultados: [{
          posicion: 1, entrada_original: 'TAC0501', entrada_normalizada: 'TAC0501',
          estado: 'ENCONTRADO_POR_MODELO', tipo_coincidencia: 'MODELO', producto: producto('TAC0501'), mensaje: null,
        }],
      })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))
      await user.click(await screen.findByRole('button', { name: 'Enviar a grilla' }))

      await waitFor(() => expect(productsApi.busquedaMasiva).toHaveBeenCalledWith(
        { textoPegado: 'TAC0501', tipo: 'modelo' },
      ))
      await waitFor(() => {
        const campos = getSearchWorkspace().cambiosLocales['TAC0501']
        expect(campos).toEqual({
          descripcion: 'AMOLADORA ANGULAR', aplicacion: 'Corte de metales',
          recomendaciones: 'Usar EPP', observaciones: 'Ninguna',
          campo1: 'Voltaje', valor1: '220V', campo2: 'Potencia', valor2: '1100W',
          carac2: 'Medida', valorpunto2: '42x28x22 cm', carac3: 'Peso', valorpunto3: '1,64 kg',
        })
      })
    })

    it('un modelo no encontrado en BD_PRODUCTOS avisa inline con un botón de alta en lote y no se agrega a cambiosLocales', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_LISTO] })
      vi.mocked(productsApi.busquedaMasiva).mockResolvedValue({
        total_recibido: 1, total_validas: 1, total_encontrado: 0, total_no_encontrado: 1,
        total_duplicado: 0, total_ambiguo: 0, total_invalida: 0, tiempo_procesamiento_ms: 1,
        resultados: [{
          posicion: 1, entrada_original: 'TAC0501', entrada_normalizada: 'TAC0501',
          estado: 'NO_ENCONTRADO', tipo_coincidencia: null, producto: null, mensaje: null,
        }],
      })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))
      await user.click(await screen.findByRole('button', { name: 'Enviar a grilla' }))

      const link = await screen.findByRole('link', { name: 'Dar de alta los 1 faltantes (con lo de Copilot)' })
      expect(link).toHaveAttribute('href', '/productos/nuevo-desde-zk?modelo=TAC0501')
      expect(getSearchWorkspace().cambiosLocales['TAC0501']).toBeUndefined()
      // Nada se precargó (0 de 1): el botón a la grilla llevaría a una vista
      // vacía, así que no se ofrece (reportado 2026-09-18, packing 81).
      expect(screen.queryByRole('button', { name: 'Ir a la grilla con los que sí se precargaron' })).toBeNull()
    })

    // T6 del plan de conexión de pantallas: un no encontrado con ZK única
    // igual precarga -- bajo el Modelo de ZK, no el texto buscado, porque es
    // la clave que va a tener la fila cuando CreateFromZkPage cree el
    // producto. Sigue yendo al banner "Alta desde ZK": T6 no salta ese paso.
    it('un no encontrado con ZK única deja sus cambiosLocales bajo el Modelo de ZK', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_LISTO] })
      vi.mocked(productsApi.busquedaMasiva).mockResolvedValue({
        total_recibido: 1, total_validas: 1, total_encontrado: 0, total_no_encontrado: 1,
        total_duplicado: 0, total_ambiguo: 0, total_invalida: 0, tiempo_procesamiento_ms: 1,
        resultados: [{
          posicion: 1, entrada_original: 'TAC0501', entrada_normalizada: 'TAC0501',
          estado: 'NO_ENCONTRADO', tipo_coincidencia: null, producto: null, mensaje: null,
          zk: {
            clasificacion: 'SOLO_EN_ZK_COINCIDENCIA_UNICA',
            mensaje: 'Se encontró en ZK.',
            total_coincidencias: null,
            datos: {
              modelo: 'TAC-0501-ZK', sku: '99999', descripcion: 'AMOLADORA', marca: 'TILER',
              codigo_familia: null, familia: null, codigo_subfamilia: null, subfamilia: null,
              lnegocio: null, orden: null,
            },
          },
        }],
      })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))
      await user.click(await screen.findByRole('button', { name: 'Enviar a grilla' }))

      // Sigue mostrando el banner -- crear el producto sigue siendo un paso aparte.
      const link = await screen.findByRole('link', { name: 'Dar de alta los 1 faltantes (con lo de Copilot)' })
      expect(link).toHaveAttribute('href', '/productos/nuevo-desde-zk?modelo=TAC0501')

      await waitFor(() => {
        expect(getSearchWorkspace().cambiosLocales['TAC-0501-ZK']).toEqual({
          descripcion: 'AMOLADORA ANGULAR', aplicacion: 'Corte de metales',
          recomendaciones: 'Usar EPP', observaciones: 'Ninguna',
          campo1: 'Voltaje', valor1: '220V', campo2: 'Potencia', valor2: '1100W',
          carac2: 'Medida', valorpunto2: '42x28x22 cm', carac3: 'Peso', valorpunto3: '1,64 kg',
        })
      })
      // La entrada tal como se buscó nunca fue clave -- solo el Modelo de ZK.
      expect(getSearchWorkspace().cambiosLocales['TAC0501']).toBeUndefined()
    })

    it('el botón en bloque envía TODOS los items LISTO del lote de una vez', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({
        ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT',
        items: [ITEM_LISTO, { ...ITEM_LISTO, codigo_ingresado: 'PMST02B', modelo_resuelto: 'PMST02B' }],
      })
      vi.mocked(productsApi.busquedaMasiva).mockResolvedValue({
        total_recibido: 2, total_validas: 2, total_encontrado: 2, total_no_encontrado: 0,
        total_duplicado: 0, total_ambiguo: 0, total_invalida: 0, tiempo_procesamiento_ms: 1,
        resultados: [
          { posicion: 1, entrada_original: 'TAC0501', entrada_normalizada: 'TAC0501', estado: 'ENCONTRADO_POR_MODELO', tipo_coincidencia: 'MODELO', producto: producto('TAC0501'), mensaje: null },
          { posicion: 2, entrada_original: 'PMST02B', entrada_normalizada: 'PMST02B', estado: 'ENCONTRADO_POR_MODELO', tipo_coincidencia: 'MODELO', producto: producto('PMST02B'), mensaje: null },
        ],
      })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501\nPMST02B')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))
      await user.click(await screen.findByRole('button', { name: 'Enviar los 2 Listo a grilla' }))

      await waitFor(() => expect(productsApi.busquedaMasiva).toHaveBeenCalledWith(
        { textoPegado: 'TAC0501\nPMST02B', tipo: 'modelo' },
      ))
      await waitFor(() => {
        expect(getSearchWorkspace().cambiosLocales['TAC0501']).toBeTruthy()
        expect(getSearchWorkspace().cambiosLocales['PMST02B']).toBeTruthy()
      })
    })
  })

  // Fase 2B.2: la plantilla se elige POR ITEM y el envío exige la autorizada.
  describe('plantilla por item', () => {
    beforeEach(() => {
      vi.mocked(api.copilotEstado).mockResolvedValue({
        configurado: true, navegador_abierto: false, sesion_aparentemente_iniciada: null,
        ejecucion_activa: false, batch_id_activo: null, modelo_activo: null,
        estado_item_activo: null, ultimo_error: null,
        worker_id: 0, coordinador_habilitado: false, coordinador_corriendo: false, coordinador_n_workers: 0,
        cola_lista_para_reanudar: 0, cola_esperando_copilot: 0,
        cola_prompt_version_autorizada: 'v2',
        candado_interproceso_ocupado: false, candado_interproceso_proposito: null,
      })
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
    })

    const abrirLote = async () => {
      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))
      return user
    }

    it('un item con plantilla vieja no ofrece "Enviar a Copilot", sino prepararlo', async () => {
      const itemV1: TogroupBatchItem = { ...ITEM_BASE, prompt_version: 'v1' }
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [itemV1] })

      await abrirLote()

      expect(await screen.findByRole('button', { name: 'Preparar con plantilla v2' })).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Enviar a Copilot' })).not.toBeInTheDocument()
    })

    it('preparar con la plantilla autorizada no envía nada a Copilot', async () => {
      const itemV1: TogroupBatchItem = { ...ITEM_BASE, prompt_version: 'v1' }
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [itemV1] })
      vi.mocked(api.prepararItemConVersion).mockResolvedValue({
        prompt: 'INICIO DE FUENTES DEL MODELO…', prompt_version: 'v2',
        preparado_en: '2026-09-03T00:00:00', fuentes: FUENTES_BASE,
      })

      const user = await abrirLote()
      await user.click(await screen.findByRole('button', { name: 'Preparar con plantilla v2' }))

      expect(api.prepararItemConVersion).toHaveBeenCalledWith('abc', 'TAC0501', 'v2')
      expect(api.copilotIniciarEnvio).not.toHaveBeenCalled()
    })

    // Tarea 2026-09-15: botón en bloque, mismo criterio por item que el
    // botón individual (`puedePreparar`) -- recorre todos los pendientes de
    // una vez, sin UI de selección nueva.
    it('el botón en bloque prepara todos los pendientes con la plantilla autorizada', async () => {
      const itemsV1: TogroupBatchItem[] = [
        { ...ITEM_BASE, prompt_version: 'v1' },
        { ...ITEM_BASE, codigo_ingresado: 'PMST02B', modelo_resuelto: 'PMST02B', prompt_version: 'v1' },
      ]
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: itemsV1 })
      vi.mocked(api.prepararLoteConVersion).mockResolvedValue({ total: 2, fallidos: 0, codigos_fallidos: [] })

      const user = await abrirLote()
      const boton = await screen.findByRole(
        'button', { name: 'Preparar los 2 pendientes con plantilla v2' },
      )
      await user.click(boton)

      expect(api.prepararLoteConVersion).toHaveBeenCalledWith('abc', ['TAC0501', 'PMST02B'], 'v2')
      expect(api.copilotIniciarEnvio).not.toHaveBeenCalled()
      expect(await screen.findByText('2 de 2 item(s) preparados ✓')).toBeInTheDocument()
    })

    it('sin pendientes, no ofrece el botón en bloque de preparar', async () => {
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_BASE] })

      await abrirLote()

      expect(screen.queryByRole('button', { name: /Preparar los \d+ pendientes/ })).not.toBeInTheDocument()
    })

    it('un item que ya salió a Copilot no ofrece prepararlo ni reenviarlo', async () => {
      const itemEnviado: TogroupBatchItem = {
        ...ITEM_BASE, prompt_version: 'v1', estado: 'ERROR_REQUIERE_REVISION',
        estado_copilot: 'Requiere revisión', copilot_intentos: 1, copilot_envio_registrado: true,
        copilot_error: 'Resultado incierto tras enviar/procesar: timeout',
      }
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [itemEnviado] })

      await abrirLote()

      expect(await screen.findByText(/no se reenvía automáticamente/)).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Preparar con plantilla v2' })).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Enviar a Copilot' })).not.toBeInTheDocument()
    })

    it('el panel de fuentes muestra un prefijo del hash, nunca el hash completo', async () => {
      const hashCompleto = 'a'.repeat(64)
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_BASE] })
      vi.mocked(api.fuentesDeItem).mockResolvedValue({
        fuentes: { ...FUENTES_BASE, imagen: { ...FUENTES_BASE.imagen, sha256: hashCompleto } },
        prompt_version: 'v2', preparado_en: '2026-09-03T00:00:00',
      })

      const user = await abrirLote()
      await user.click(await screen.findByRole('button', { name: 'Ver fuentes' }))

      expect(await screen.findByText(/sha256 aaaaaaaaaaaa…/)).toBeInTheDocument()
      expect(screen.queryByText(new RegExp(hashCompleto))).not.toBeInTheDocument()
    })

    it('el estado del bridge declara qué plantilla acepta la cola', async () => {
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_BASE] })

      renderPage()

      expect(await screen.findByText(/solo plantilla v2/)).toBeInTheDocument()
    })
  })

  // Fase 2026-09-07: indicadores de guardado/restaurar de la plantilla.
  describe('plantilla personalizada -- guardado', () => {
    beforeEach(() => {
      vi.mocked(api.copilotEstado).mockResolvedValue({
        configurado: false, navegador_abierto: false, sesion_aparentemente_iniciada: null,
        ejecucion_activa: false, batch_id_activo: null, modelo_activo: null,
        estado_item_activo: null, ultimo_error: null,
        worker_id: 0, coordinador_habilitado: false, coordinador_corriendo: false, coordinador_n_workers: 0,
        cola_lista_para_reanudar: 0, cola_esperando_copilot: 0,
        cola_prompt_version_autorizada: 'custom',
        candado_interproceso_ocupado: false, candado_interproceso_proposito: null,
      })
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [] })
      vi.mocked(api.plantillaPersonalizada).mockResolvedValue({
        texto: 'plantilla guardada "modelo" "descripcion" "especificaciones"',
        actualizado_at: '2026-09-05T10:00:00', actualizado_por: 'qa', personalizada: true,
      })
    })

    // Hay dos tarjetas de plantilla (general y repuestos): se mira solo la general.
    // Las tarjetas llegan cerradas (2026-12-12): se abre tocando su título.
    async function abrirEditor() {
      fireEvent.click(await screen.findByRole('heading', { name: 'Plantilla de prompt personalizada' }))
      return screen.findByRole('textbox', { name: 'Plantilla de prompt personalizada' })
    }
    async function tarjetaGeneral() {
      return within((await abrirEditor()).closest('details') as HTMLElement)
    }

    it('el botón "Guardar plantilla" arranca deshabilitado sin cambios, y aparece "Guardado"', async () => {
      renderPage()
      const t = await tarjetaGeneral()
      expect(await t.findByText('Guardado')).toBeInTheDocument()
      expect(t.getByRole('button', { name: 'Guardar plantilla' })).toBeDisabled()
      expect(t.queryByRole('button', { name: 'Restaurar cambios no guardados' })).not.toBeInTheDocument()
    })

    it('editar habilita "Guardar plantilla" y muestra "Cambios sin guardar"', async () => {
      renderPage()
      const user = userEvent.setup()
      const editor = await abrirEditor()
      const t = within(editor.closest('details') as HTMLElement)
      await user.type(editor, ' extra')

      expect(await t.findByText('Cambios sin guardar')).toBeInTheDocument()
      expect(t.getByRole('button', { name: 'Guardar plantilla' })).toBeEnabled()
      expect(t.getByRole('button', { name: 'Restaurar cambios no guardados' })).toBeInTheDocument()
    })

    it('"Restaurar cambios no guardados" vuelve al texto persistido sin llamar al backend', async () => {
      renderPage()
      const user = userEvent.setup()
      const editor = await abrirEditor()
      const t = within(editor.closest('details') as HTMLElement)
      await user.type(editor, ' extra')
      await user.click(await t.findByRole('button', { name: 'Restaurar cambios no guardados' }))

      expect(await t.findByText('Guardado')).toBeInTheDocument()
      expect(editor).toHaveValue('plantilla guardada "modelo" "descripcion" "especificaciones"')
      expect(api.guardarPlantillaPersonalizada).not.toHaveBeenCalled()
    })

    it('no permite guardar una plantilla vacía', async () => {
      renderPage()
      const user = userEvent.setup()
      const editor = await abrirEditor()
      const t = within(editor.closest('details') as HTMLElement)
      await user.clear(editor)

      expect(t.getByRole('button', { name: 'Guardar plantilla' })).toBeDisabled()
      expect(api.guardarPlantillaPersonalizada).not.toHaveBeenCalled()
    })

    it('guardar limpia los cambios sin guardar y muestra "Error al guardar" si el backend rechaza', async () => {
      vi.mocked(api.guardarPlantillaPersonalizada).mockRejectedValue(new Error('marcador faltante'))
      renderPage()
      const user = userEvent.setup()
      const editor = await abrirEditor()
      const t = within(editor.closest('details') as HTMLElement)
      await user.type(editor, ' extra')
      await user.click(t.getByRole('button', { name: 'Guardar plantilla' }))

      expect(await t.findByText('Error al guardar')).toBeInTheDocument()
    })
  })

  // Fase 2C: visibilidad del candado interproceso en el panel de Copilot.
  describe('panel de estado de Copilot', () => {
    it('muestra el candado interproceso ocupado sin iniciar ninguna acción', async () => {
      vi.mocked(api.copilotEstado).mockResolvedValue({
        configurado: true, navegador_abierto: true, sesion_aparentemente_iniciada: null,
        ejecucion_activa: true, batch_id_activo: 'abc', modelo_activo: 'TAC0501',
        estado_item_activo: 'PROCESANDO_COPILOT', ultimo_error: null,
        worker_id: 0, coordinador_habilitado: true, coordinador_corriendo: true, coordinador_n_workers: 1,
        cola_lista_para_reanudar: 0, cola_esperando_copilot: 1,
        cola_prompt_version_autorizada: 'custom',
        candado_interproceso_ocupado: true, candado_interproceso_proposito: 'coordinador',
      })
      vi.mocked(api.copilotEstadoWorkers).mockResolvedValue({ workers: [] })
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [] })

      renderPage()

      expect(await screen.findByText(/Candado interproceso ocupado \(coordinador\)/)).toBeInTheDocument()
      expect(api.copilotAbrirPerfil).not.toHaveBeenCalled()
      expect(api.copilotCerrarPerfil).not.toHaveBeenCalled()
      expect(api.copilotIniciarEnvio).not.toHaveBeenCalled()
    })

    it('el botón "Actualizar estado" solo vuelve a consultar, no dispara ninguna acción', async () => {
      vi.mocked(api.copilotEstado).mockResolvedValue({
        configurado: true, navegador_abierto: false, sesion_aparentemente_iniciada: null,
        ejecucion_activa: false, batch_id_activo: null, modelo_activo: null,
        estado_item_activo: null, ultimo_error: null,
        worker_id: 0, coordinador_habilitado: false, coordinador_corriendo: false, coordinador_n_workers: 0,
        cola_lista_para_reanudar: 0, cola_esperando_copilot: 0,
        cola_prompt_version_autorizada: 'custom',
        candado_interproceso_ocupado: false, candado_interproceso_proposito: null,
      })
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [] })

      renderPage()
      const user = userEvent.setup()
      expect(await screen.findByText(/Candado interproceso libre/)).toBeInTheDocument()
      const llamadasPrevias = vi.mocked(api.copilotEstado).mock.calls.length

      await user.click(await screen.findByRole('button', { name: 'Actualizar estado' }))

      await waitFor(() => {
        expect(vi.mocked(api.copilotEstado).mock.calls.length).toBeGreaterThan(llamadasPrevias)
      })
      expect(api.copilotAbrirPerfil).not.toHaveBeenCalled()
      expect(api.copilotCerrarPerfil).not.toHaveBeenCalled()
    })

    // Paralelización: selector 1-5 workers + advertencia progresiva + arranque
    // siempre explícito (nunca dispara solo, exige confirmación).
    it('subir el selector de workers escala la advertencia y arrancar exige confirmar', async () => {
      vi.mocked(api.copilotEstado).mockResolvedValue({
        configurado: true, navegador_abierto: false, sesion_aparentemente_iniciada: null,
        ejecucion_activa: false, batch_id_activo: null, modelo_activo: null,
        estado_item_activo: null, ultimo_error: null,
        worker_id: 0, coordinador_habilitado: false, coordinador_corriendo: false, coordinador_n_workers: 0,
        cola_lista_para_reanudar: 0, cola_esperando_copilot: 0,
        cola_prompt_version_autorizada: 'custom',
        candado_interproceso_ocupado: false, candado_interproceso_proposito: null,
      })
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [] })

      renderPage()
      const user = userEvent.setup()
      const selector = await screen.findByLabelText('Cantidad de workers')

      // Un solo worker: sin advertencia.
      expect(screen.queryByText(/Cada worker abre su propio Chrome/)).not.toBeInTheDocument()

      await user.selectOptions(selector, '2')
      expect(await screen.findByText(/Cada worker abre su propio Chrome/)).toBeInTheDocument()
      expect(screen.queryByText(/No recomendado salvo/)).not.toBeInTheDocument()

      await user.selectOptions(selector, '5')
      expect(await screen.findByText(/No recomendado salvo/)).toBeInTheDocument()

      await user.click(screen.getByRole('button', { name: 'Iniciar 5 worker(s)' }))
      const dialogo = await screen.findByRole('dialog')
      expect(within(dialogo).getByText(/No recomendado salvo/)).toBeInTheDocument()
      await user.click(within(dialogo).getByRole('button', { name: 'Cancelar' }))
      // El usuario canceló el confirm -- nunca se llama al backend.
      expect(api.copilotCoordinadorIniciar).not.toHaveBeenCalled()

      await user.click(screen.getByRole('button', { name: 'Iniciar 5 worker(s)' }))
      await user.click(await screen.findByRole('button', { name: 'Confirmar' }))
      expect(api.copilotCoordinadorIniciar).toHaveBeenCalledWith(5)
    })
  })

  // Reutilización múltiple de fuentes ya guardadas -> un solo lote nuevo
  // (gap encontrado tras la fase de paralelización de workers).
  describe('Modelos con fuentes guardadas -- selección múltiple', () => {
    beforeEach(() => {
      vi.mocked(api.itemsConFuentes).mockResolvedValue([
        {
          batch_id: 'b1', codigo_ingresado: 'TAC0501', modelo_resuelto: 'TAC0501',
          sku_ingresado: null, descripcion: 'Desc A', estado: 'LISTO',
          prompt_version: 'custom', copilot_intentos: 1, preparado_en: '2026-09-01T00:00:00',
        },
        {
          batch_id: 'b2', codigo_ingresado: 'TAC0502', modelo_resuelto: 'TAC0502',
          sku_ingresado: null, descripcion: 'Desc B', estado: 'LISTO',
          prompt_version: 'custom', copilot_intentos: 1, preparado_en: '2026-09-01T00:00:00',
        },
      ])
    })

    it('el botón masivo arranca deshabilitado y junta lo seleccionado en un solo lote', async () => {
      vi.mocked(api.reutilizarFuentesLote).mockResolvedValue({ batch_id: 'nuevo-lote', omitidos: [] })
      renderPage()
      const user = userEvent.setup()

      const botonMasivo = await screen.findByRole('button', { name: /Reutilizar 0 seleccionado/ })
      expect(botonMasivo).toBeDisabled()

      await user.click(screen.getByRole('checkbox', { name: 'Seleccionar todos los modelos con fuentes guardadas' }))
      const botonConDos = screen.getByRole('button', { name: 'Reutilizar 2 seleccionado(s) en un lote nuevo' })
      expect(botonConDos).not.toBeDisabled()

      await user.click(botonConDos)

      await waitFor(() => {
        expect(api.reutilizarFuentesLote).toHaveBeenCalledWith([
          { batch_id: 'b1', codigo_ingresado: 'TAC0501' },
          { batch_id: 'b2', codigo_ingresado: 'TAC0502' },
        ])
      })
      // Individual "Reutilizar sin scrapear" nunca se tocó -- sigue existiendo aparte.
      expect(api.reutilizarFuentes).not.toHaveBeenCalled()
    })

    it('muestra los omitidos sin perder el lote que sí se creó', async () => {
      vi.mocked(api.reutilizarFuentesLote).mockResolvedValue({
        batch_id: 'nuevo-lote',
        omitidos: [{ codigo_ingresado: 'TAC0502', motivo: 'sin fuentes' }],
      })
      renderPage()
      const user = userEvent.setup()

      await user.click(await screen.findByRole('checkbox', { name: 'Seleccionar todos los modelos con fuentes guardadas' }))
      await user.click(screen.getByRole('button', { name: 'Reutilizar 2 seleccionado(s) en un lote nuevo' }))

      expect(await screen.findByText(/1 item\(s\) omitido\(s\): TAC0502: sin fuentes/)).toBeInTheDocument()
    })
  })

  // Fase 2026-09-07: ruta configurable del Excel de packings.
  describe('ruta de Packing', () => {
    beforeEach(() => {
      vi.mocked(api.packingSource).mockResolvedValue({
        ruta: 'C:/Users/Intel/Documents/TOTAL_JADEVER_UI/DESCARGA CONTENEDORES.xlsx',
        existe: true, advertencia: null, actualizado_at: null, actualizado_por: null,
      })
      vi.mocked(api.copilotEstado).mockResolvedValue({
        configurado: false, navegador_abierto: false, sesion_aparentemente_iniciada: null,
        ejecucion_activa: false, batch_id_activo: null, modelo_activo: null,
        estado_item_activo: null, ultimo_error: null,
        worker_id: 0, coordinador_habilitado: false, coordinador_corriendo: false, coordinador_n_workers: 0,
        cola_lista_para_reanudar: 0, cola_esperando_copilot: 0,
        cola_prompt_version_autorizada: 'custom',
        candado_interproceso_ocupado: false, candado_interproceso_proposito: null,
      })
      vi.mocked(api.plantillaPersonalizada).mockResolvedValue({
        texto: '"modelo" "descripcion" "especificaciones"',
        actualizado_at: null, actualizado_por: null, personalizada: false,
      })
      vi.mocked(api.itemsConFuentes).mockResolvedValue([])
    })

    it('el control de ruta está oculto en modo "Lista de modelos" y aparece con "Packing"', async () => {
      renderPage()
      expect(screen.queryByText('Archivo de packings')).not.toBeInTheDocument()

      const user = userEvent.setup()
      await user.click(screen.getByRole('radio', { name: 'Packing' }))

      expect(await screen.findByText('Archivo de packings')).toBeInTheDocument()
      expect(await screen.findByRole('button', { name: 'Cambiar ruta' })).toBeInTheDocument()
    })

    it('sube el Excel de packings desde cualquier equipo y dice qué trajo', async () => {
      vi.mocked(importarExcelImportaciones).mockResolvedValue({
        importado_por: 'JOLARTE', importado_at: '2026-12-19T12:00:00', filas: 10, packings: 412, contenedores: 1, nuevos: 5689,
        cambios: { 'P2026-130': { entran: ['MOD-C'], salen: [], cantidad: [] } },
      })
      renderPage()
      const user = userEvent.setup()
      await user.click(screen.getByRole('radio', { name: 'Packing' }))
      const archivo = new File(['x'], 'DESCARGA CONTENEDORES.xlsx')
      await user.upload(await screen.findByLabelText('Subir Excel'), archivo)

      expect(importarExcelImportaciones).toHaveBeenCalledWith(archivo)
      expect(await screen.findByText(/^Listo:/)).toHaveTextContent('Listo: 412 packings, 5689 productos NEW. Cambió 1 packing.')
    })

    it('guarda una ruta nueva y la sigue mostrando tras "Cambiar ruta" de nuevo', async () => {
      vi.mocked(api.guardarPackingSource).mockResolvedValue({
        ruta: 'D:/contenedores/nuevo.xlsx', existe: true,
        advertencia: null, actualizado_at: '2026-09-07T10:00:00', actualizado_por: 'jolarte',
      })
      renderPage()
      const user = userEvent.setup()
      await user.click(screen.getByRole('radio', { name: 'Packing' }))
      await user.click(await screen.findByRole('button', { name: 'Cambiar ruta' }))
      const input = screen.getByLabelText('Ruta nueva (archivo .xlsx, local o UNC)')
      await user.clear(input)
      await user.type(input, 'D:/contenedores/nuevo.xlsx')
      await user.click(screen.getByRole('button', { name: 'Guardar ruta' }))

      expect(api.guardarPackingSource).toHaveBeenCalledWith('D:/contenedores/nuevo.xlsx')
      expect(await screen.findByText(/D:\/contenedores\/nuevo\.xlsx/)).toBeInTheDocument()
    })

    it('"Cancelar" conserva la ruta anterior sin llamar al backend', async () => {
      renderPage()
      const user = userEvent.setup()
      await user.click(screen.getByRole('radio', { name: 'Packing' }))
      await user.click(await screen.findByRole('button', { name: 'Cambiar ruta' }))
      const input = screen.getByLabelText('Ruta nueva (archivo .xlsx, local o UNC)')
      await user.clear(input)
      await user.type(input, 'D:/otra-ruta.xlsx')
      await user.click(screen.getByRole('button', { name: 'Cancelar' }))

      expect(api.guardarPackingSource).not.toHaveBeenCalled()
      expect(await screen.findByText('C:/Users/Intel/Documents/TOTAL_JADEVER_UI/DESCARGA CONTENEDORES.xlsx')).toBeInTheDocument()
    })

    it('una ruta inválida no reemplaza la vigente', async () => {
      vi.mocked(api.guardarPackingSource).mockRejectedValue(new Error('No existe el archivo indicado'))
      renderPage()
      const user = userEvent.setup()
      await user.click(screen.getByRole('radio', { name: 'Packing' }))
      await user.click(await screen.findByRole('button', { name: 'Cambiar ruta' }))
      const input = screen.getByLabelText('Ruta nueva (archivo .xlsx, local o UNC)')
      await user.clear(input)
      await user.type(input, 'D:/no_existe.xlsx')
      await user.click(screen.getByRole('button', { name: 'Guardar ruta' }))

      expect(await screen.findByText('No existe el archivo indicado')).toBeInTheDocument()
      // La ruta vigente en caché sigue siendo la original -- no se pisó con
      // la inválida que el backend rechazó.
      await user.click(screen.getByRole('button', { name: 'Cancelar' }))
      expect(await screen.findByText('C:/Users/Intel/Documents/TOTAL_JADEVER_UI/DESCARGA CONTENEDORES.xlsx')).toBeInTheDocument()
    })

    it('seleccionar Packing no dispara ningún envío a Copilot', async () => {
      renderPage()
      const user = userEvent.setup()
      await user.click(screen.getByRole('radio', { name: 'Packing' }))
      await screen.findByText('Archivo de packings')

      expect(api.copilotIniciarEnvio).not.toHaveBeenCalled()
      expect(api.guardarPackingSource).not.toHaveBeenCalled()
    })
  })

  // Cierre 2026-09-07: SKU de extremo a extremo, hasta la celda renderizada.
  describe('SKU en la tabla', () => {
    it('SKU real presente: se renderiza el valor resuelto, no el modelo, sin alterar otras columnas', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({
        ...BASE_ESTADO,
        estado: 'ESPERANDO_COPILOT',
        items: [{
          ...ITEM_BASE, codigo_ingresado: 'TG10911576', modelo_resuelto: 'TG10911576',
          sku_ingresado: '24679', descripcion: 'AMOLADORA ANGULAR 4.5" 115MM M14 960W INDUSTRIAL',
        }],
      })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TG10911576')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

      const filas = await screen.findAllByRole('row')
      const fila = filas.find((f) => within(f).queryAllByText('AMOLADORA ANGULAR 4.5" 115MM M14 960W INDUSTRIAL').length > 0)
      expect(fila).toBeTruthy()
      const celdas = within(fila as HTMLElement).getAllByRole('cell')
      // Orden real de columnas (TogroupPipelinePage.tsx): checkbox, Código ingresado, SKU, Modelo, Descripción, ...
      expect(celdas[1]).toHaveTextContent('TG10911576') // Código ingresado
      expect(celdas[2]).toHaveTextContent('24679') // SKU: el valor resuelto
      expect(celdas[2]).not.toHaveTextContent('TG10911576') // nunca el modelo como sustituto
      expect(celdas[2]).not.toHaveTextContent('—')
      expect(celdas[3]).toHaveTextContent('TG10911576') // Modelo: sin alterar
      expect(celdas[4]).toHaveTextContent('AMOLADORA ANGULAR') // Descripción: sin alterar
    })

    it('SKU nulo se muestra como "—", nunca vacío ni sustituido por el modelo', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({
        ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT',
        items: [{ ...ITEM_BASE, codigo_ingresado: 'TAC0501', modelo_resuelto: 'TAC0501', sku_ingresado: null }],
      })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

      const filas = await screen.findAllByRole('row')
      const fila = filas.find((f) => within(f).queryAllByText('TAC0501').length > 0)
      const celdas = within(fila as HTMLElement).getAllByRole('cell')
      expect(celdas[2]).toHaveTextContent('—')
    })

    it('dos filas con el mismo modelo y SKU diferentes no se cruzan (BK-GS800Y-SP-001: 28085 y 28040)', async () => {
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({
        ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT',
        items: [
          { ...ITEM_BASE, codigo_ingresado: '28085', modelo_resuelto: 'BK-GS800Y-SP-001', sku_ingresado: '28085' },
          { ...ITEM_BASE, codigo_ingresado: '28040', modelo_resuelto: 'BK-GS800Y-SP-001', sku_ingresado: '28040' },
        ],
      })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), '28085\n28040')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

      const filas = await screen.findAllByRole('row')
      const fila1 = filas.find((f) => within(f).queryAllByText('28085').length > 0)
      const fila2 = filas.find((f) => within(f).queryAllByText('28040').length > 0)
      expect(fila1).toBeTruthy()
      expect(fila2).toBeTruthy()
      const celdas1 = within(fila1 as HTMLElement).getAllByRole('cell')
      const celdas2 = within(fila2 as HTMLElement).getAllByRole('cell')
      expect(celdas1[2]).toHaveTextContent('28085')
      expect(celdas2[2]).toHaveTextContent('28040')
      expect(celdas1[3]).toHaveTextContent('BK-GS800Y-SP-001')
      expect(celdas2[3]).toHaveTextContent('BK-GS800Y-SP-001')
    })
  })

  // Fase 2026-09-15: la tabla de 19 columnas se veía descuadrada en celular
  // (scroll horizontal forzado). Por debajo de 768px se usa una lista de
  // tarjetas -- mismo array `estadoLote.items`, nunca una query aparte --
  // que tiene que mostrar EXACTAMENTE los mismos datos que la tabla.
  describe('vista mobile (tarjetas)', () => {
    function mockMatchMedia(anchoAngosto: boolean) {
      window.matchMedia = vi.fn().mockImplementation((query: string) => ({
        matches: !anchoAngosto,
        media: query,
        onchange: null,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        addListener: vi.fn(),
        removeListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })) as unknown as typeof window.matchMedia
    }

    afterEach(() => {
      // @ts-expect-error -- limpia el stub para no afectar otros tests del archivo.
      delete window.matchMedia
    })

    const ITEM_COMPLETO: TogroupBatchItem = {
      ...ITEM_BASE, sku_ingresado: '24679', descripcion: 'AMOLADORA ANGULAR',
      especificaciones: 'Voltaje;220V', aplicacion: 'Corte de metales',
      recomendacion: 'Usar EPP', observacion: 'Ninguna', accesorios: 'Disco de corte',
      empaque: 'Caja individual', pregunta_auditoria: '¿110V o 220V?',
      respuesta_cruda_copilot: 'cruda', perfil_copilot: 'gemini-3.5-flash-lite',
    }

    it('no muestra la tabla de escritorio en pantalla angosta, sino la lista de tarjetas', async () => {
      mockMatchMedia(true)
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_COMPLETO] })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

      expect(await screen.findByTestId('togroup-resultados-tarjetas')).toBeInTheDocument()
      expect(screen.queryByRole('table')).not.toBeInTheDocument()
    })

    it('la tarjeta muestra todos los campos que la tabla de escritorio, sin omitir ninguno', async () => {
      mockMatchMedia(true)
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_COMPLETO] })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

      const tarjeta = within(await screen.findByTestId('togroup-resultados-tarjetas'))
      // "TAC0501" aparece dos veces a propósito: Código ingresado y Modelo.
      expect(tarjeta.getAllByText('TAC0501').length).toBe(2)
      expect(tarjeta.getByText('24679')).toBeInTheDocument() // SKU
      expect(tarjeta.getByText('AMOLADORA ANGULAR')).toBeInTheDocument() // Descripción
      expect(tarjeta.getByText('Voltaje;220V')).toBeInTheDocument() // Especificaciones
      expect(tarjeta.getByText('Corte de metales')).toBeInTheDocument() // Aplicación
      expect(tarjeta.getByText('Usar EPP')).toBeInTheDocument() // Recomendación
      expect(tarjeta.getByText('Ninguna')).toBeInTheDocument() // Observación
      expect(tarjeta.getByText('Disco de corte')).toBeInTheDocument() // Accesorios
      expect(tarjeta.getByText('Caja individual')).toBeInTheDocument() // Empaque
      expect(tarjeta.getByText('42x28x22 cm')).toBeInTheDocument() // Medida
      expect(tarjeta.getByText('1,64 kg')).toBeInTheDocument() // Peso
      expect(tarjeta.getByText('Encontrado')).toBeInTheDocument() // Estado scraping
      expect(tarjeta.getByText(/Esperando/)).toBeInTheDocument() // Estado Copilot
      expect(tarjeta.getByRole('button', { name: 'Ver fuentes' })).toBeInTheDocument() // Fuentes
      expect(tarjeta.getByText('Sí')).toBeInTheDocument() // Auditoría pendiente
      expect(tarjeta.getByText('Gemini 3.5 Flash Lite')).toBeInTheDocument() // Escrita por
    })

    it('con Gemini la advertencia de workers habla del límite por minuto, no de Chrome', () => {
      expect(advertenciaWorkers(2, true)).toBeNull()
      expect(advertenciaWorkers(3, true)).toMatch(/por minuto/)
      expect(advertenciaWorkers(3, true)).not.toMatch(/Chrome/)
    })

    it('el lote muestra cuánto avanzó y el paso del envío en curso', async () => {
      vi.mocked(api.copilotEstado).mockResolvedValue({
        configurado: true, navegador_abierto: false, sesion_aparentemente_iniciada: null,
        ejecucion_activa: true, batch_id_activo: 'abc', modelo_activo: 'TAC0502',
        estado_item_activo: 'PROCESANDO_COPILOT', ultimo_error: null, cerebro: 'gemini',
        paso: 'Esperando la respuesta de Gemini (intento 1 de 4)', paso_segundos: 12,
        worker_id: 0, coordinador_habilitado: true, coordinador_corriendo: true, coordinador_n_workers: 1,
        cola_lista_para_reanudar: 0, cola_esperando_copilot: 1,
        cola_prompt_version_autorizada: 'v2',
        candado_interproceso_ocupado: true, candado_interproceso_proposito: null,
      })
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({
        ...BASE_ESTADO, batch_id: 'abc', estado: 'ESPERANDO_COPILOT', items: [
          { ...ITEM_BASE, estado: 'LISTO' },
          { ...ITEM_BASE, codigo_ingresado: 'TAC0502', estado: 'PROCESANDO_COPILOT' },
          { ...ITEM_BASE, codigo_ingresado: 'TAC0503', copilot_queue_enabled: true },
          { ...ITEM_BASE, codigo_ingresado: 'TAC0504' },
        ],
      })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

      expect(await screen.findByText(/1 de 4 listos · 1 en curso · 1 en\s+cola · 1 sin encolar · 0 para revisar/))
        .toBeInTheDocument()
      // En el estado del lote y en la tarjeta de la IA.
      expect(await screen.findAllByText(/TAC0502: Esperando la respuesta de Gemini \(intento 1 de 4\) · desde hace 12 s/))
        .toHaveLength(2)
    })

    it('la casilla de selección y "Enviar a Copilot" en la tarjeta funcionan igual que en la tabla', async () => {
      mockMatchMedia(true)
      vi.mocked(api.copilotEstado).mockResolvedValue({
        configurado: true, navegador_abierto: false, sesion_aparentemente_iniciada: null,
        ejecucion_activa: false, batch_id_activo: null, modelo_activo: null,
        estado_item_activo: null, ultimo_error: null,
        worker_id: 0, coordinador_habilitado: false, coordinador_corriendo: false, coordinador_n_workers: 0,
        cola_lista_para_reanudar: 0, cola_esperando_copilot: 0,
        cola_prompt_version_autorizada: 'v2',
        candado_interproceso_ocupado: false, candado_interproceso_proposito: null,
      })
      vi.mocked(api.crearLoteModelos).mockResolvedValue({ batch_id: 'abc' })
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_BASE] })

      renderPage()
      const user = userEvent.setup()
      await user.type(screen.getByLabelText('Modelos o SKU (uno por línea)'), 'TAC0501')
      await user.click(screen.getByRole('button', { name: 'Iniciar lote' }))

      const tarjeta = within(await screen.findByTestId('togroup-resultados-tarjetas'))
      const casilla = tarjeta.getByRole('checkbox', { name: 'Seleccionar TAC0501 para encolar' })
      await user.click(casilla)
      expect(casilla).toBeChecked()

      await user.click(tarjeta.getByRole('button', { name: 'Enviar a Copilot' }))
      await user.click(await screen.findByRole('button', { name: 'Confirmar' }))
      expect(api.copilotIniciarEnvio).toHaveBeenCalledWith('abc', 'TAC0501')
    })
  })

  // Fase 2026-09-15: hallazgo de la auditoría de conexión de pantallas --
  // la notificación de un item puntual (auditoría pendiente) ahora manda
  // ?item=<codigo> además de ?batch=, para no dejar al usuario buscando a
  // mano cuál fila es en un lote grande.
  describe('?item= en la URL resalta el item puntual', () => {
    it('resalta la fila correcta en la tabla de escritorio', async () => {
      vi.mocked(api.estado).mockResolvedValue({
        ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT',
        items: [ITEM_BASE, { ...ITEM_BASE, codigo_ingresado: 'PMST02B', modelo_resuelto: 'PMST02B' }],
      })

      renderPage('/administracion/fichas-togroup?batch=abc&item=PMST02B')

      const filas = await screen.findAllByRole('row')
      const filaDestacada = filas.find((f) => within(f).queryAllByText('PMST02B').length > 0) as HTMLElement
      const filaNoDestacada = filas.find((f) => within(f).queryAllByText('TAC0501').length > 0) as HTMLElement
      expect(filaDestacada).toHaveClass('bg-[var(--color-info-bg)]')
      expect(filaNoDestacada).not.toHaveClass('bg-[var(--color-info-bg)]')
    })

    it('sin ?item=, ninguna fila queda resaltada', async () => {
      vi.mocked(api.estado).mockResolvedValue({ ...BASE_ESTADO, estado: 'ESPERANDO_COPILOT', items: [ITEM_BASE] })

      renderPage('/administracion/fichas-togroup?batch=abc')

      const filas = await screen.findAllByRole('row')
      for (const fila of filas) expect(fila).not.toHaveClass('bg-[var(--color-info-bg)]')
    })
  })

  // Regresión: confirma que estas dos piezas retiradas en sesiones previas
  // (no en este cierre) siguen sin reintroducirse.
  describe('regresión -- piezas que deben seguir ausentes', () => {
    it('no existe "Reanudar lote existente" en la interfaz', () => {
      renderPage()
      expect(screen.queryByText('Reanudar lote existente')).not.toBeInTheDocument()
    })

    it('V1/V2/V3 no son seleccionables para items nuevos (ni radio, ni option, ni botón)', () => {
      renderPage()
      expect(screen.queryByRole('radio', { name: /v1|v2|v3/i })).not.toBeInTheDocument()
      expect(screen.queryByRole('option', { name: /v1|v2|v3/i })).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /^v1$/i })).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /^v2$/i })).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /^v3$/i })).not.toBeInTheDocument()
    })
  })
})
