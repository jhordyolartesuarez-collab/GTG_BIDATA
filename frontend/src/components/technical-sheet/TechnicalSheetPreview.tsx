// Vista previa de ficha técnica -- componente reutilizable único para
// Editar, ProductExcelGrid, Agregar, Híbrido y Auditoría (sección 13 del
// encargo: "No crees versiones independientes para Editar, Agregar e
// Híbrido"). Usa exclusivamente datos ya en memoria del cliente -- nunca
// dispara auditoría previa, dry-run, guardado ni PDF.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import * as imagesApi from '../../api/images'
import {
  evaluateEspecificacionesIssues,
  technicalSheetDataEquals,
  type TechnicalSheetData,
} from '../../utils/technicalSheetMapping'
import { TechnicalSheetDocument } from './TechnicalSheetDocument'
import { CeldaActivaContext } from './celdaActiva'
import { PreviewToolbar, type ModoPreview, type VistaSeleccionada } from './PreviewToolbar'
import { PreviewProductSelector } from './PreviewProductSelector'
import { PreviewReviewOverlay } from './PreviewReviewOverlay'
import { useZoom, SHEET_WIDTH_PX, SHEET_HEIGHT_PX } from './useZoom'
import { usePinchZoom } from './usePinchZoom'
import { useInitialMobileFit } from './useInitialMobileFit'
import { useElementSize } from './useElementSize'
import { usePantallaAngosta } from '../../hooks/usePantallaAngosta'
import { useVentanaApaisadaBaja } from './useVentanaApaisadaBaja'
import { buildTechnicalSheetUrl } from '../../utils/productRoutes'

/** Handlers de "Editar en ficha" (sección 3 del encargo). El llamador
 * (ProductEditPage/EditGridPage/HybridPage) los conecta a la MISMA fuente de
 * verdad que ya usa su editor/grilla -- nunca un estado nuevo. Ausente en
 * `TechnicalSheetPreviewProduct.edicion` = solo lectura (auditoría,
 * historial, ficha pública), como hasta ahora. */
export interface TechnicalSheetFieldEditHandlers {
  onEditField: (logical: string, value: string) => void
  onRestoreField: (logical: string) => void
  onRestoreFields: (logicals: string[]) => void
  onUndo?: () => void
  onRedo?: () => void
  canUndo?: boolean
  canRedo?: boolean
  cambiosPendientes: number
}

export interface TechnicalSheetPreviewProduct {
  id: string
  etiqueta: string
  actual: TechnicalSheetData
  /** Ausente = no hay cambios propuestos todavía disponibles para este
   * producto (p. ej. Agregar antes de terminar de completar la fila). */
  propuesta?: TechnicalSheetData
  errores?: string[]
  advertencias?: string[]
  edicion?: TechnicalSheetFieldEditHandlers
}

export interface TechnicalSheetPreviewProps {
  productos: TechnicalSheetPreviewProduct[]
  indiceInicial?: number
  vistaInicial?: VistaSeleccionada
  /** REVISION por defecto. La pestaña propia arranca en FICHA_LIMPIA porque
   * ahí el usuario ya viene a leer el documento, no a auditarlo. */
  modoInicial?: ModoPreview
  onClose: () => void
  /** Navegación "ir al campo" -- lo maneja el llamador (grilla/formulario),
   * este componente nunca conoce ProductExcelGrid ni el formulario. */
  onFocusField?: (productoId: string, numeroEspecificacion: number) => void
}

export function TechnicalSheetPreview({
  productos,
  indiceInicial = 0,
  vistaInicial = 'ACTUAL',
  modoInicial = 'REVISION',
  onClose,
  onFocusField,
}: TechnicalSheetPreviewProps) {
  const [indice, setIndice] = useState(Math.min(indiceInicial, Math.max(productos.length - 1, 0)))
  const [vista, setVista] = useState<VistaSeleccionada>(vistaInicial)
  const [fullscreen, setFullscreen] = useState(false)
  const [modo, setModo] = useState<ModoPreview>(modoInicial)
  const [revisionActiva, setRevisionActiva] = useState(true)
  const [highlightNumero, setHighlightNumero] = useState<number | null>(null)
  // "Editar en ficha" (sección 3 del encargo): apagado por defecto (regla 3),
  // y solo puede editarse la PROPUESTA (regla 1) -- activarlo fuerza esa
  // vista si hace falta.
  const [modoEdicion, setModoEdicion] = useState(false)
  const pendingScrollRef = useRef<number | null>(null)
  const [focusToken, setFocusToken] = useState(0)

  const dialogRef = useRef<HTMLDivElement>(null)
  // Cerrar con un campo editable todavía enfocado (borrador sin comprometer,
  // p. ej. Escape a mitad de escribir): se fuerza el blur primero para que el
  // valor se confirme antes de cerrar -- nunca se pierde en silencio.
  const handleClose = useCallback(() => {
    const active = document.activeElement
    if (active instanceof HTMLElement && dialogRef.current?.contains(active)) active.blur()
    onClose()
  }, [onClose])
  useFocusTrap(dialogRef, handleClose)

  const producto = productos[indice]
  const tieneCambios = !!producto?.propuesta
  // Si el producto actual no tiene propuesta pero `vista` quedó en PROPUESTA
  // (p. ej. justo al cambiar de producto), se muestra ACTUAL -- derivado en
  // el render, sin un efecto que dispare un setState adicional.
  const vistaEfectiva: VistaSeleccionada = vista === 'PROPUESTA' && !producto?.propuesta ? 'ACTUAL' : vista
  const data: TechnicalSheetData | undefined =
    vistaEfectiva === 'PROPUESTA' && producto?.propuesta ? producto.propuesta : producto?.actual

  const { ref: viewportRef, size: viewportSize } = useElementSize<HTMLDivElement>()
  const { zoom, zoomIn, zoomOut, zoomTo100, fitToWidth, fitToPage, setZoomClamped, canZoomIn, canZoomOut } =
    useZoom(viewportSize.width, viewportSize.height)
  const { isPinching } = usePinchZoom(viewportRef, zoom, setZoomClamped)

  // Mismo corte móvil que PreviewToolbar (<640px). Ver useInitialMobileFit.ts
  // para el porqué del fitToWidth inicial (la columna de la imagen queda
  // fuera de pantalla al 100% en un celular en portrait).
  const esMobil = usePantallaAngosta(640)

  // Ventana ancha y baja (celular en landscape, o una ventana de escritorio
  // poco alta): apilar toolbar + documento + avisos en 3 franjas deja al
  // documento sin alto util (reportado por Jhordy sobre e7ff935 en
  // landscape real). Layout de dos columnas en su lugar -- ver el render
  // más abajo. La barra usa su variante de escritorio (envuelve en varias
  // filas) DENTRO de la columna angosta: ahí envolver es barato porque la
  // columna scrollea sola y no le quita alto al documento, a diferencia de
  // la barra apilada arriba del documento (esa sí necesita ser compacta).
  const apaisadoBajo = useVentanaApaisadaBaja()
  const toolbarCompacto = !apaisadoBajo && esMobil
  // Escritorio/tablet usa el mismo layout de dos columnas que el landscape
  // (pedido de Jhordy 2026-11-04): herramientas a un lado, ficha al otro, sin
  // el vacío que dejaba la hoja apilada debajo de la barra. Solo el celular
  // en vertical sigue apilado (ahí no entra una columna lateral).
  const dosColumnas = apaisadoBajo || !esMobil

  // Celda seleccionada de "Editar en ficha" + contenedor de su barra de
  // edición (ver InlineEditableField: el campo se dibuja ahí por portal).
  const [seleccionId, setSeleccionId] = useState<string | null>(null)
  const [barraEdicion, setBarraEdicion] = useState<HTMLDivElement | null>(null)
  const celdaActiva = useMemo(
    () => ({ seleccionId, seleccionar: setSeleccionId, barra: barraEdicion }),
    [seleccionId, barraEdicion],
  )

  // El ajuste inicial también corre en landscape apaisado bajo: ese caso NO
  // es "esMobil" (ancho >=640px), pero la columna del documento igual queda
  // más angosta que los ~794px de la hoja al 100% -- sin esto abre recortada
  // y con scroll horizontal (reportado sobre esta misma sesión de pruebas).
  useInitialMobileFit(esMobil || apaisadoBajo, viewportSize.width, fitToWidth)

  const { ref: sheetRef, size: sheetSize } = useElementSize<HTMLDivElement>()
  const overflowsA4 = sheetSize.height > SHEET_HEIGHT_PX + 1

  const sku = (data?.sku ?? '').trim()
  const imageStatusQuery = useQuery({
    queryKey: ['product-image-status', sku, data?.lNegocio ?? ''],
    queryFn: ({ signal }) => imagesApi.obtenerEstadoImagen(sku, data?.lNegocio || undefined, signal),
    enabled: sku !== '',
    staleTime: 60_000,
  })

  const especificacionesIssues = useMemo(
    () => (data ? evaluateEspecificacionesIssues(data.especificaciones) : []),
    [data],
  )

  const sinDiferencias =
    vistaEfectiva === 'PROPUESTA' && producto?.propuesta
      ? technicalSheetDataEquals(producto.actual, producto.propuesta)
      : false

  // Nueva pestaña: solo para datos YA guardados. La pestaña nueva vuelve a
  // pedir el producto a la API con la misma sesión (ruta protegida, nada
  // sensible en la URL -- solo el Modelo, que ya viaja en la URL del editor);
  // los cambios sin guardar viven únicamente en la memoria de esta pestaña y
  // no se exportan a ningún almacenamiento, por eso ahí el botón se explica
  // en vez de mentir.
  const motivoNuevaPestanaDeshabilitada =
    vistaEfectiva === 'PROPUESTA'
      ? 'La ficha propuesta contiene cambios sin guardar, que no viajan a otra pestaña. Usa "Pantalla completa".'
      : !data?.modelo?.trim()
        ? 'El producto todavía no tiene Modelo, así que no puede abrirse por su cuenta.'
        : undefined

  const handleToggleModoEdicion = useCallback(() => {
    setModoEdicion((activo) => {
      const next = !activo
      if (next) setVista('PROPUESTA') // regla 1: solo PROPUESTA es editable
      return next
    })
  }, [])

  const editable = modoEdicion && vistaEfectiva === 'PROPUESTA' && !!producto?.edicion

  const abrirEnNuevaPestana = useCallback(() => {
    const modelo = data?.modelo?.trim()
    if (!modelo) return
    // `noopener` corta window.opener en la pestaña nueva (evita que pueda
    // redirigir a esta); `noreferrer` no añade nada aquí porque es el mismo
    // origen, pero tampoco estorba.
    window.open(buildTechnicalSheetUrl(modelo), '_blank', 'noopener,noreferrer')
  }, [data?.modelo])

  const handleFocusEspecificacion = useCallback(
    (numero: number) => {
      if (!producto) return
      setRevisionActiva(true)
      pendingScrollRef.current = numero
      setFocusToken((t) => t + 1)
      onFocusField?.(producto.id, numero)
    },
    [producto, onFocusField],
  )

  // Se desplaza a la fila exacta y la resalta temporalmente DESPUÉS de que
  // revisionActiva=true ya se refleje en el DOM (si estaba apagada, la fila
  // de una pareja incompleta ni siquiera existe hasta ese re-render).
  useEffect(() => {
    if (focusToken === 0 || pendingScrollRef.current == null) return
    const numero = pendingScrollRef.current
    pendingScrollRef.current = null
    const raf = requestAnimationFrame(() => {
      document.getElementById(`ts-espec-row-${numero}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    })
    setHighlightNumero(numero)
    const t = window.setTimeout(() => setHighlightNumero((n) => (n === numero ? null : n)), 1600)
    return () => {
      cancelAnimationFrame(raf)
      window.clearTimeout(t)
    }
  }, [focusToken])

  if (!producto || !data) return null

  // Tarjetas externas del encabezado: solo en modo revisión. En ficha
  // limpia devuelven su altura al documento, sin dejar de existir.
  const cabecera = modo === 'REVISION' && (
    <>
      <div className="flex items-center justify-between border-b border-[var(--color-border)] bg-[var(--color-warning-bg)] px-3 py-1 text-xs font-medium text-[var(--color-warning)]">
        <span>VISTA PREVIA — DATOS AÚN NO GUARDADOS</span>
      </div>

      <PreviewProductSelector
        opciones={productos.map((p) => ({ id: p.id, etiqueta: p.etiqueta }))}
        indiceActual={indice}
        onSelect={setIndice}
      />
    </>
  )

  const barra = (
    <PreviewToolbar
      esMobil={toolbarCompacto}
      vista={vistaEfectiva}
      onVistaChange={setVista}
      tieneCambios={tieneCambios}
      modo={modo}
      onModoChange={setModo}
      zoom={zoom}
      onZoomIn={zoomIn}
      onZoomOut={zoomOut}
      onZoomTo100={zoomTo100}
      onFitToWidth={fitToWidth}
      onFitToPage={fitToPage}
      canZoomIn={canZoomIn}
      canZoomOut={canZoomOut}
      fullscreen={fullscreen}
      onToggleFullscreen={() => setFullscreen((f) => !f)}
      onOpenInNewTab={abrirEnNuevaPestana}
      motivoNuevaPestanaDeshabilitada={motivoNuevaPestanaDeshabilitada}
      onClose={handleClose}
      edicionDisponible={!!producto.edicion}
      modoEdicion={modoEdicion}
      onToggleModoEdicion={handleToggleModoEdicion}
      cambiosPendientes={producto.edicion?.cambiosPendientes}
      onUndo={producto.edicion?.onUndo}
      onRedo={producto.edicion?.onRedo}
      canUndo={producto.edicion?.canUndo}
      canRedo={producto.edicion?.canRedo}
    />
  )

  // overflow-auto da el pan nativo del visor (arrastre/scroll táctil); el
  // pinch-to-zoom lo intercepta `usePinchZoom` sobre `viewportRef` y lo
  // mapea al `zoom` de arriba (ver ese hook: el zoom nativo de página no se
  // nota en un modal `fixed inset-0` en celular real). `transition` solo
  // suaviza el zoom disparado por los botones -- el pinch en curso no la
  // necesita (ver el estilo en línea de abajo).
  const documento = (
    <div ref={viewportRef} className="min-w-0 flex-1 overflow-auto bg-[var(--color-neutral-bg)] p-4">
      <div
        className="mx-auto"
        style={{
          width: SHEET_WIDTH_PX * zoom,
          height: sheetSize.height * zoom,
          transition: isPinching ? 'none' : 'width 150ms ease, height 150ms ease',
        }}
      >
        <div
          style={{
            transform: `scale(${zoom})`,
            transformOrigin: 'top left',
            width: SHEET_WIDTH_PX,
            transition: isPinching ? 'none' : 'transform 150ms ease',
          }}
        >
          <TechnicalSheetDocument
            data={data}
            ref={sheetRef}
            especificacionesIssues={especificacionesIssues}
            revisionActiva={revisionActiva}
            highlightNumero={highlightNumero}
            editable={editable}
            original={producto.actual}
            onEditField={producto.edicion?.onEditField}
            onRestoreField={producto.edicion?.onRestoreField}
            onRestoreFields={producto.edicion?.onRestoreFields}
            leftColumnExtra={
              producto.edicion && !editable ? (
                <button
                  type="button"
                  onClick={handleToggleModoEdicion}
                  className="mt-3 w-full rounded border border-dashed border-[var(--color-border)] py-2 text-xs font-medium text-[var(--color-text-muted)] transition-colors hover:border-[var(--color-accent-gold)] hover:text-[var(--color-accent-gold)]"
                >
                  + Editar en ficha
                </button>
              ) : undefined
            }
          />
        </div>
      </div>
    </div>
  )

  const avisos =
    modo === 'REVISION' ? (
      <PreviewReviewOverlay
        especificacionesIssues={especificacionesIssues}
        imageStatus={imageStatusQuery.data?.status}
        imageAdvertencia={imageStatusQuery.data?.advertencia}
        overflowsA4={overflowsA4}
        sinDiferencias={sinDiferencias}
        errores={producto.errores}
        advertencias={producto.advertencias}
        onFocusEspecificacion={handleFocusEspecificacion}
        revisionActiva={revisionActiva}
        onToggleRevision={setRevisionActiva}
      />
    ) : (
      // En ficha limpia el panel de avisos se oculta, pero nunca en
      // silencio: si hay incidencias se dice cuántas y cómo volver a verlas.
      especificacionesIssues.length > 0 && (
        <button
          type="button"
          onClick={() => setModo('REVISION')}
          className="border-t border-[var(--color-border)] bg-[var(--color-warning-bg)] px-3 py-1.5 text-left text-xs font-medium text-[var(--color-warning)] underline"
        >
          {especificacionesIssues.length} incidencia(s) de Campo/Valor — volver al modo revisión para verlas
        </button>
      )
    )

  return (
    <CeldaActivaContext.Provider value={celdaActiva}>
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Vista previa de ficha técnica -- ${producto.etiqueta}`}
      ref={dialogRef}
      data-quieto=""
      className={`modal-enter fixed inset-0 z-40 flex flex-col bg-[var(--color-bg)] ${fullscreen ? '' : 'sm:inset-4 sm:rounded-lg sm:border sm:border-[var(--color-border)] sm:shadow-2xl'}`}
    >
      {dosColumnas ? (
        // Ventana ancha y baja: dos columnas en vez de 3 franjas apiladas --
        // ver el comentario junto a `apaisadoBajo` de arriba. La izquierda
        // (angosta, scrollea sola) agrupa todo lo que NO es el documento; la
        // derecha es el documento a toda la altura disponible.
        <div className="flex min-h-0 flex-1 overflow-hidden">
          <div className="flex w-64 shrink-0 flex-col overflow-y-auto border-r border-[var(--color-border)] lg:w-80">
            {cabecera}
            {barra}
            {editable && (
              <section aria-label="Campo seleccionado" className="border-b border-[var(--color-border)] p-3">
                <div
                  ref={setBarraEdicion}
                  className="empty:before:text-xs empty:before:text-[var(--color-text-muted)] empty:before:content-['Haz_clic_en_un_campo_de_la_ficha_para_verlo_y_editarlo_completo_aquí.']"
                />
                <p className="mt-2 text-[11px] leading-snug text-[var(--color-text-muted)]">
                  Enter: confirma y pasa al siguiente · Shift+Enter: anterior · Ctrl+Enter en textos largos · Esc:
                  descarta lo escrito
                </p>
              </section>
            )}
            {avisos}
          </div>
          {documento}
        </div>
      ) : (
        <>
          {cabecera}
          {barra}
          {documento}
          {avisos}
        </>
      )}
    </div>
    </CeldaActivaContext.Provider>
  )
}
