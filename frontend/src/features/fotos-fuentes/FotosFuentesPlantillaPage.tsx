// Fase 7 (2026-09-23): la plantilla de fotos-fuentes en su PROPIA ventana
// (`window.open` desde SelectorPacking) -- sin AppShell (ver
// `ProtectedRouteSinShell` en el router). Reusa CapturaPanel (misma captura)
// y TarjetaComparacion (misma tarjeta Referencia vs Llegó) -- nada duplicado.
//
// Tanda D (2026-09-24) le agregó mecánicas de visor de PDF; 2026-09-25, pedido
// de Jhordy: "hazla tal cual un PDF en Google Drive es, con todas las
// herramientas": marco gris oscuro + barra oscura, cada modelo es una HOJA
// blanca con sombra apilada en scroll vertical continuo, barra al pie con
// "Página N / M" + zoom, panel de miniaturas y teclado. Abrir una hoja (clic
// o Enter) entra al modelo con CapturaPanel completo; Esc vuelve a las hojas
// en la misma posición de scroll.
//
// El zoom es `zoom` CSS sobre la columna de hojas (escala texto, imágenes,
// separaciones -- y, a diferencia de `transform`, también el layout, así que
// el scroll siempre mide lo que se ve), con el mismo `useZoom`/`usePinchZoom`
// de la ficha técnica. La hoja tiene un tamaño nominal fijo (HOJA_*_PX) como
// una página de PDF -- de ahí salen "ajustar al ancho" y "ajustar a la página".
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { CapturaPanel } from './FotosFuentesPage'
import { CatalogoErrorBlock, useResumenCatalogo } from './CatalogoPackingGrid'
import { HojaRevision } from './HojaRevision'
import { ChatPacking } from './ChatPacking'
import { esRechazoDeLaFoto, useSubidaEvidencia } from './useSubidaEvidencia'
import { hojasDeUrl, indicesQueCoinciden, pasaHojas } from './busquedaCatalogo'
import {
  AtajosDialog, BuscadorVisor, Icono, MenuDescargar, MenuMas, PanelMiniaturas, PildoraVisor, type FiltroHojas,
} from './VisorPackingControles'
import { useZoom } from '../../components/technical-sheet/useZoom'
import { usePinchZoom } from '../../components/technical-sheet/usePinchZoom'
import { useElementSize } from '../../components/technical-sheet/useElementSize'
import { useInitialMobileFit } from '../../components/technical-sheet/useInitialMobileFit'
import { useVentanaApaisadaBaja } from '../../components/technical-sheet/useVentanaApaisadaBaja'
import { VisorImagen, type ItemVisor } from '../../components/images/VisorImagen'
import { LoadingBlock } from '../../components/feedback/StateViews'
import { usePantallaAngosta } from '../../hooks/usePantallaAngosta'
import {
  descargarExcelPesosMedidas, descargarInformePacking, opcionesPesoInforme, type AreaInforme, type CalidadInforme,
  type CapturaParams, type OpcionPesoInforme, type Repuestos,
} from '../../api/fotosFuentes'
import { ElegirPesoInforme } from './ElegirPesoInforme'
import { VistaPreviaInforme } from './VistaPreviaInforme'
import { tituloInforme } from './informeTextos'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useAuth } from '../auth/AuthContext'
import { conversaEnPackings } from '../../components/chat/tema'

// Tamaño nominal de una hoja a zoom 100% (px CSS) y margen del área de
// scroll. Con `aspect-ratio` la hoja NUNCA es más baja que esto, pero crece si
// el contenido no entra. En celular (o ventana apaisada baja) la hoja es más
// angosta: ajustada al ancho de 390px, una de 640px quedaba al ~54% con el
// texto ilegible sin acercar.
const HOJA_ANCHO_PX = 640
const HOJA_ANCHO_COMPACTA_PX = 420
const RELACION_HOJA = 760 / 640
const MARGEN_PX = 16
const MARGEN_COMPACTO_PX = 8
// "Página actual" = la hoja que cruza una franja delgada al 10% desde arriba
// del área -- una hoja recién saltada (arriba de todo) siempre la cruza.
const FRANJA_PAGINA = '-10% 0px -89% 0px'
// Tras un salto explícito (barra del pie/miniatura/teclado) se ignora al observador
// este rato: cerca del final del scroll, o con hojas chicas, la franja puede
// caer en OTRA hoja distinta a la pedida.
const IGNORAR_OBSERVADOR_MS = 500

type Destino = 'anterior' | 'siguiente' | 'inicio' | 'fin'
const DESTINO_POR_TECLA: Record<string, Destino> = {
  ArrowLeft: 'anterior', PageUp: 'anterior', ArrowRight: 'siguiente', PageDown: 'siguiente', Home: 'inicio', End: 'fin',
}

// Campos que si tienen el foco, las flechas/Escape son del CAMPO (escribir,
// mover el cursor), nunca de la navegación entre modelos.
function elFocoEstaEnUnCampo(): boolean {
  const activo = document.activeElement
  return activo instanceof HTMLInputElement || activo instanceof HTMLTextAreaElement || activo instanceof HTMLSelectElement
}

// Revisión 2026-09-24 (bug encontrado por bd-mejorada-f4): CameraCapture es
// un modal (`aria-modal="true"`) -- `useFocusTrap` ahí corta Escape, pero NO
// las flechas. Sin esta guardia, ←/→ físicas (teclado, control Bluetooth,
// disparador de selfie-stick) cambiaban de modelo con la cámara abierta,
// desmontando CapturaPanel y arriesgando tomas/subidas en curso. Cubre la
// cámara, la vista previa, el diálogo de atajos y cualquier otro modal.
function hayUnModalAbierto(): boolean {
  // `dialog[open]`: las confirmaciones (ConfirmDialog) son <dialog> nativos.
  return document.querySelector('[aria-modal="true"], dialog[open]') !== null
}

function Aviso({ children }: { children: ReactNode }) {
  return <div className="mx-auto my-6 max-w-md rounded bg-[var(--color-surface)] p-4 text-[var(--color-text)]">{children}</div>
}

export function FotosFuentesPlantillaPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  // MARKETING: mira las hojas y saca informes; sin chat del equipo.
  const conversa = conversaEnPackings(useAuth().user?.role)
  const prefijo = searchParams.get('prefijo') ?? ''
  const numero = searchParams.get('numero') ?? ''
  const modelo = searchParams.get('modelo')
  // "Todos" es el valor de siempre; solo `?nuevos=1` filtra a los modelos NEW.
  const todos = searchParams.get('nuevos') !== '1'
  // Repuestos (2026-10-19): fuera de la revisión y de los informes salvo `?repuestos=1`; `?repuestos=solo`: solo ellos.
  const repuestos: Repuestos = searchParams.get('repuestos') === 'solo' ? 'solo' : searchParams.get('repuestos') === '1'
  useDocumentTitle(
    modelo ? `Control Packing UL -- ${modelo}` : prefijo && numero ? `Control Packing UL -- ${prefijo}-${numero}` : 'Control Packing UL',
  )

  // QC-A: filtro "Solo pendientes" (sin veredicto) o "Solo observaciones" (de cualquier motivo, 2026-11-28).
  // Afecta a las HOJAS (lista, miniaturas, barra del pie, búsqueda); la navegación de un modelo abierto sigue
  // recorriendo el packing completo.
  const hojas = hojasDeUrl(searchParams)

  const resumen = useResumenCatalogo(prefijo, numero, todos, repuestos)
  const { catalogo } = resumen
  const todasLasTarjetas = resumen.tarjetas
  const tarjetas = useMemo(() => todasLasTarjetas.filter((t) => pasaHojas(t, hojas)), [hojas, todasLasTarjetas])
  const total = tarjetas.length
  const totalModelos = resumen.modelos.length
  const revisados = todasLasTarjetas.filter((t) => t.observaciones.veredicto).length
  const indice = modelo ? resumen.modelos.indexOf(modelo) : -1
  const posicion = `${indice >= 0 ? indice + 1 : '—'} de ${resumen.modelos.length}`
  const anterior = indice > 0 ? resumen.modelos[indice - 1] : null
  const siguiente = indice >= 0 && indice < totalModelos - 1 ? resumen.modelos[indice + 1] : null
  const params: CapturaParams = { modo: 'packing', prefijo, numero: Number(numero) }
  const subida = useSubidaEvidencia(params)
  const subidaDetenida = subida.cola.find((f) => f.estado === 'error')
  const subidaReintentando = subida.cola.find((f) => (f.intentos ?? 0) > 0)

  const { zoom, zoomIn, zoomOut, zoomTo100, setZoomClamped, canZoomIn, canZoomOut } = useZoom(0)
  const { ref: areaRef, size: areaSize } = useElementSize<HTMLDivElement>()
  usePinchZoom(areaRef, zoom, setZoomClamped)

  const angosta = usePantallaAngosta(640)
  const apaisada = useVentanaApaisadaBaja()
  // Celular (o ventana apaisada baja): miniaturas ocultas por defecto y, al
  // abrirlas, flotan encima en vez de quitarle ancho a las hojas.
  const compacto = angosta || apaisada
  const hojaAncho = compacto ? HOJA_ANCHO_COMPACTA_PX : HOJA_ANCHO_PX
  const hojaAlto = Math.round(hojaAncho * RELACION_HOJA)
  const margen = compacto ? MARGEN_COMPACTO_PX : MARGEN_PX
  const [miniaturasAbiertas, setMiniaturasAbiertas] = useState(!compacto)
  const [paginaActual, setPaginaActual] = useState(0)
  const [ajusteSiguiente, setAjusteSiguiente] = useState<'ancho' | 'pagina'>('ancho')
  // Un solo menú de la barra abierto a la vez.
  const [menu, setMenu] = useState<'mas' | 'descargar' | null>(null)
  const [buscando, setBuscando] = useState(false)
  const [termino, setTermino] = useState('')
  const [cursor, setCursor] = useState(0)
  const [errorDescarga, setErrorDescarga] = useState<string | null>(null)
  const [errorRevision, setErrorRevision] = useState<string | null>(null)
  const [generandoInforme, setGenerandoInforme] = useState(false)
  const [pesosResumen, setPesosResumen] = useState<OpcionPesoInforme[] | null>(null)
  const [informeAbierto, setInformeAbierto] = useState<AreaInforme[] | null>(null)
  const [avisoFin, setAvisoFin] = useState(false)
  const [pantallaCompleta, setPantallaCompleta] = useState(false)
  const [atajosAbiertos, setAtajosAbiertos] = useState(false)
  const [vistaPrevia, setVistaPrevia] = useState<{ items: ItemVisor[]; inicio: number } | null>(null)

  const marcoRef = useRef<HTMLDivElement>(null)
  const buscadorRef = useRef<HTMLInputElement>(null)
  const scrollGuardado = useRef(0)
  const ignorarObservadorHasta = useRef(0)
  const alinearTrasZoom = useRef<number | null>(null)
  const zoomPrevio = useRef(zoom)

  const abrirModelo = (nuevoModelo: string) => {
    if (!modelo) scrollGuardado.current = areaRef.current?.scrollTop ?? 0
    const params = new URLSearchParams(searchParams)
    params.set('modelo', nuevoModelo)
    setSearchParams(params)
  }
  const volverAPaginas = () => {
    const params = new URLSearchParams(searchParams)
    params.delete('modelo')
    setSearchParams(params, { replace: true })
  }
  const elegirTodos = (valor: boolean) => {
    const params = new URLSearchParams(searchParams)
    if (valor) params.delete('nuevos'); else params.set('nuevos', '1')
    setSearchParams(params, { replace: true })
    // Otra lista de hojas: arrancar de arriba, no en el scroll de la anterior.
    scrollGuardado.current = 0
    if (areaRef.current) areaRef.current.scrollTop = 0
    setPaginaActual(0)
  }

  const elegirRepuestos = (valor: Repuestos) => {
    const params = new URLSearchParams(searchParams)
    if (valor) params.set('repuestos', valor === 'solo' ? 'solo' : '1'); else params.delete('repuestos')
    setSearchParams(params, { replace: true })
  }

  const elegirHojas = (valor: FiltroHojas) => {
    const params = new URLSearchParams(searchParams)
    params.delete('pendientes')
    params.delete('observaciones')
    if (valor !== 'todas') params.set(valor, '1')
    setSearchParams(params, { replace: true })
    scrollGuardado.current = 0
    if (areaRef.current) areaRef.current.scrollTop = 0
    setPaginaActual(0)
  }

  const scrollAPagina = (n: number) => {
    const el = areaRef.current
    const hoja = el?.querySelector<HTMLElement>(`[data-pagina="${n}"]`)
    if (el && hoja) el.scrollTop += hoja.getBoundingClientRect().top - el.getBoundingClientRect().top - 12
  }
  const irAPagina = (i: number) => {
    if (total === 0) return
    const n = Math.max(0, Math.min(total - 1, i))
    setPaginaActual(n)
    ignorarObservadorHasta.current = Date.now() + IGNORAR_OBSERVADOR_MS
    scrollAPagina(n)
  }
  const navegar = (destino: Destino) => {
    if (modelo) {
      const m = destino === 'anterior' ? anterior
        : destino === 'siguiente' ? siguiente
          : destino === 'inicio' ? resumen.modelos[0] : resumen.modelos[totalModelos - 1]
      if (m && m !== modelo) abrirModelo(m)
      return
    }
    irAPagina(destino === 'anterior' ? paginaActual - 1 : destino === 'siguiente' ? paginaActual + 1 : destino === 'inicio' ? 0 : total - 1)
  }
  const elegirMiniatura = (i: number) => {
    if (compacto) setMiniaturasAbiertas(false)
    if (modelo) { const m = tarjetas[i]?.modelo; if (m) abrirModelo(m) } else irAPagina(i)
  }

  // Tras un veredicto: salta a la siguiente hoja PENDIENTE (después de esta en
  // el orden de pantalla; si no hay, la primera pendiente de antes). Sin
  // ninguna, avisa que terminó. Va en un frame aparte: primero React tiene que
  // pintar el veredicto ya guardado en caché (y, con el filtro puesto, sacar la
  // hoja revisada de la lista).
  const irAModelo = (nombre: string) => {
    const el = areaRef.current
    const hoja = el?.querySelector<HTMLElement>(`[data-modelo="${nombre}"]`)
    if (!el || !hoja) return
    setPaginaActual(Number(hoja.dataset.pagina))
    ignorarObservadorHasta.current = Date.now() + IGNORAR_OBSERVADOR_MS
    el.scrollTop += hoja.getBoundingClientRect().top - el.getBoundingClientRect().top - 12
  }
  const avanzarTrasRevisar = (revisado: string) => {
    const pos = tarjetas.findIndex((t) => t.modelo === revisado)
    const pendiente = (t: (typeof tarjetas)[number]) => !t.observaciones.veredicto && t.modelo !== revisado
    const destino = tarjetas.slice(pos + 1).find(pendiente) ?? tarjetas.slice(0, Math.max(pos, 0)).find(pendiente)
    if (!destino) { setAvisoFin(true); return }
    requestAnimationFrame(() => irAModelo(destino.modelo))
  }
  const fallaRevision = (nombre: string, error: unknown, que = 'el veredicto') => {
    setAvisoFin(false)
    setErrorRevision(`No se pudo guardar ${que} de ${nombre}: ${error instanceof Error ? error.message : 'error desconocido'}`)
  }

  // Buscar (Ctrl+F propio): resalta las hojas que coinciden y salta entre ellas.
  const coincidencias = useMemo(
    () => (buscando ? indicesQueCoinciden(tarjetas, termino) : []),
    [buscando, tarjetas, termino],
  )
  const resaltadas = useMemo(() => new Set(coincidencias), [coincidencias])
  // Si la lista cambia con la búsqueda abierta (p. ej. Solo nuevos -> Todos), el cursor no se pasa.
  const cursorSeguro = Math.min(cursor, Math.max(0, coincidencias.length - 1))
  const coincidenciaActual = coincidencias[cursorSeguro] as number | undefined
  const cambiarTermino = (nuevo: string) => {
    setTermino(nuevo)
    setCursor(0)
    const primera = indicesQueCoinciden(tarjetas, nuevo)[0] as number | undefined
    if (primera !== undefined) irAPagina(primera)
  }
  const avanzarCoincidencia = (paso: 1 | -1) => {
    if (coincidencias.length === 0) return
    const siguienteCursor = (cursorSeguro + paso + coincidencias.length) % coincidencias.length
    setCursor(siguienteCursor)
    irAPagina(coincidencias[siguienteCursor])
  }
  const cerrarBuscador = () => {
    setBuscando(false)
    setTermino('')
    setCursor(0)
    areaRef.current?.focus({ preventScroll: true })
  }

  // El modelo abierto, o el de la página actual (el chat lo usa para "sobre este modelo").
  const modeloActual = modelo ?? (tarjetas[paginaActual] as { modelo: string } | undefined)?.modelo ?? null

  // Los informes (réplica de la plantilla de Word: una hoja por modelo con su
  // collage y su nota) van en el menú de descarga: completo, ID (marketing) y CCA
  // y BIDATA. El resumen de calidad (portada, observaciones, conformes, pendientes)
  // queda aparte, en "Más". Todos van parciales si quedan hojas pendientes (lo marca
  // el propio PDF). Tardan unos segundos -- se avisa y se evita el doble clic.
  const armarDescarga = async (descarga: () => Promise<void>) => {
    if (generandoInforme) return
    setErrorDescarga(null)
    setGenerandoInforme(true)
    try {
      await descarga()
    } catch (err) {
      setErrorDescarga(err instanceof Error ? err.message : 'No se pudo armar el informe.')
    } finally {
      setGenerandoInforme(false)
    }
  }
  // 2026-10-07: los tres informes abren primero la vista previa editable; el PDF se
  // descarga desde ahí, con los textos que se hayan cambiado.
  const sacarInforme = (areas: AreaInforme[] = []) => setInformeAbierto(areas)
  // 2026-10-09: antes de bajar el resumen se consulta lo que pesaría; si hay versiones
  // más livianas (Thunderbird no deja adjuntar más de ~121 MB) se deja elegir. Si la
  // consulta falla o no hay nada más liviano, se baja la original de siempre.
  const sacarResumenCalidad = () => armarDescarga(async () => {
    let opciones: OpcionPesoInforme[] | undefined
    try { opciones = await opcionesPesoInforme(prefijo, Number(numero), 'calidad', { todos, repuestos }) } catch { opciones = undefined }
    if (opciones && opciones.length > 1) { setPesosResumen(opciones); return }
    await descargarInformePacking(prefijo, Number(numero), todos, 'original', repuestos)
  })
  const bajarResumenCalidad = (calidad: CalidadInforme) => {
    setPesosResumen(null)
    void armarDescarga(() => descargarInformePacking(prefijo, Number(numero), todos, calidad, repuestos))
  }

  const alternarPantallaCompleta = () => {
    if (document.fullscreenElement) void document.exitFullscreen()
    else void marcoRef.current?.requestFullscreen?.()?.catch(() => undefined)
  }

  const anchoUtil = () => (areaRef.current?.clientWidth ?? 0) - 2 * margen
  // `useZoom` redondea a 2 decimales: redondeando ACÁ hacia abajo, la hoja
  // nunca queda unos px más ancha que el área (scroll horizontal fantasma).
  const abajo2 = (z: number) => Math.floor(z * 100) / 100
  const ajustar = () => {
    const ancho = anchoUtil()
    const alto = (areaRef.current?.clientHeight ?? 0) - 2 * margen
    if (ancho <= 0) return
    if (ajusteSiguiente === 'pagina') alinearTrasZoom.current = paginaActual
    setZoomClamped(abajo2(ajusteSiguiente === 'ancho' ? ancho / hojaAncho : Math.min(ancho / hojaAncho, alto / hojaAlto)))
    setAjusteSiguiente(ajusteSiguiente === 'ancho' ? 'pagina' : 'ancho')
  }
  // En celular arranca ajustada al ancho (nunca más grande que 100%): a 100%
  // fijo una hoja de 640px no entra en 390px. Una sola vez por apertura.
  useInitialMobileFit(compacto, areaSize.width, () => {
    const ancho = anchoUtil()
    if (ancho > 0) setZoomClamped(Math.min(1, abajo2(ancho / hojaAncho)))
  })

  // Al cambiar el zoom, el punto del centro de la pantalla se queda en el
  // centro (Drive) -- sin esto, acercar te manda a otra hoja. Tras "Ajustar a
  // la página", en cambio, se alinea la hoja actual arriba.
  useLayoutEffect(() => {
    const el = areaRef.current
    const previo = zoomPrevio.current
    zoomPrevio.current = zoom
    if (!el || previo === zoom) return
    if (alinearTrasZoom.current !== null) {
      scrollAPagina(alinearTrasZoom.current)
      alinearTrasZoom.current = null
      return
    }
    const r = zoom / previo
    el.scrollTop = (el.scrollTop + el.clientHeight / 2) * r - el.clientHeight / 2
    el.scrollLeft = (el.scrollLeft + el.clientWidth / 2) * r - el.clientWidth / 2
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [zoom])

  // Al volver de un modelo: mismo scroll de antes + foco al área (sin foco,
  // ↑/↓/Espacio scrollean el documento, no las hojas).
  useLayoutEffect(() => {
    const el = areaRef.current
    if (modelo || !el) return
    el.scrollTop = scrollGuardado.current
    el.focus({ preventScroll: true })
  }, [modelo, areaRef])

  // Página actual = la hoja que cruza la franja (ver FRANJA_PAGINA). jsdom no
  // tiene IntersectionObserver -- ahí simplemente no hay seguimiento.
  useEffect(() => {
    const raiz = areaRef.current
    if (modelo || !raiz || total === 0 || typeof IntersectionObserver === 'undefined') return
    const observador = new IntersectionObserver((entradas) => {
      if (Date.now() < ignorarObservadorHasta.current) return
      for (const e of entradas) {
        if (e.isIntersecting) setPaginaActual(Number((e.target as HTMLElement).dataset.pagina))
      }
    }, { root: raiz, rootMargin: FRANJA_PAGINA })
    raiz.querySelectorAll('[data-pagina]').forEach((hoja) => observador.observe(hoja))
    return () => observador.disconnect()
  }, [modelo, total, areaRef])

  // Ctrl+rueda: React marca `onWheel` como pasivo (rendimiento de scroll), así
  // que `preventDefault()` ahí no evita el zoom NATIVO de la página -- se
  // necesita un listener crudo con `passive: false`, mismo motivo que
  // `usePinchZoom` usa `addEventListener` en vez de props de React para
  // `touchmove`. Con un modelo abierto no hay hojas que escalar: zoom nativo.
  useEffect(() => {
    const el = areaRef.current
    if (!el || modelo) return
    function onWheel(e: WheelEvent) {
      if (!e.ctrlKey) return
      e.preventDefault()
      if (e.deltaY < 0) zoomIn(); else zoomOut()
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [zoomIn, zoomOut, modelo, areaRef])

  useEffect(() => {
    const alCambiar = () => setPantallaCompleta(document.fullscreenElement !== null)
    document.addEventListener('fullscreenchange', alCambiar)
    return () => document.removeEventListener('fullscreenchange', alCambiar)
  }, [])

  // Al imprimir (botón o Ctrl+P) las hojas salen SIEMPRE con el tema claro:
  // sin fondos (lo normal al imprimir), el texto claro de Luna quedaría
  // invisible sobre el papel. Se restaura al terminar.
  useEffect(() => {
    const html = document.documentElement
    let previo: string | null | undefined
    const antes = () => { previo = html.getAttribute('data-theme'); html.setAttribute('data-theme', 'sol') }
    const despues = () => {
      if (previo === undefined) return
      if (previo === null) html.removeAttribute('data-theme'); else html.setAttribute('data-theme', previo)
      previo = undefined
    }
    window.addEventListener('beforeprint', antes)
    window.addEventListener('afterprint', despues)
    return () => {
      window.removeEventListener('beforeprint', antes)
      window.removeEventListener('afterprint', despues)
      despues()
    }
  }, [])

  // Teclado (se re-suscribe en cada render a propósito: el manejador lee
  // página/modelo/menú actuales y suscribir es barato). Nunca si el foco está
  // escribiendo en un campo ni con un modal abierto encima (ver
  // `hayUnModalAbierto`); Escape cierra primero el menú ⋮.
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      // Ya lo resolvió un control (p. ej. Enter en el campo de página, que
      // suelta el foco al confirmar y ya no cuenta como "en un campo").
      if (e.defaultPrevented || hayUnModalAbierto()) return
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === 'f' && !modelo && total > 0) {
        e.preventDefault()
        if (buscando) buscadorRef.current?.select(); else setBuscando(true)
        return
      }
      if (e.ctrlKey && !e.altKey && !modelo) {
        if (e.key === '+' || e.key === '=') { e.preventDefault(); zoomIn(); return }
        if (e.key === '-') { e.preventDefault(); zoomOut(); return }
        if (e.key === '0') { e.preventDefault(); zoomTo100(); return }
      }
      if (menu && e.key === 'Escape') { setMenu(null); return }
      if (elFocoEstaEnUnCampo() || e.ctrlKey || e.metaKey || e.altKey) return
      const destino = DESTINO_POR_TECLA[e.key] as Destino | undefined
      if (destino) {
        e.preventDefault()
        navegar(destino)
      } else if (e.key === 'Escape' && buscando && !modelo) {
        cerrarBuscador()
      } else if (e.key === 'Escape' && modelo) {
        volverAPaginas()
      } else if (e.key === 'Enter' && !modelo) {
        // Enter sobre un botón/enlace lo activa el propio navegador.
        if (document.activeElement instanceof HTMLButtonElement || document.activeElement instanceof HTMLAnchorElement) return
        const t = tarjetas[paginaActual]
        if (t) abrirModelo(t.modelo)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  })

  if (!prefijo || !numero) {
    return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <p className="text-sm text-[var(--color-text-muted)]">Falta el packing (prefijo/número) en la URL.</p>
      </div>
    )
  }

  return (
    <div ref={marcoRef} className="visor-marco fixed inset-0 flex flex-col">
      <header className="visor-oscuro visor-no-imprimir flex items-center gap-1 border-b sm:gap-2 border-[var(--color-border)] bg-[var(--color-bg)] px-2 py-1 text-[var(--color-text)]">
        <button type="button" className="btn-secondary" aria-label="Cerrar" onClick={() => window.close()}>
          <Icono nombre="atras" />
        </button>
        <button
          type="button" className="btn-secondary" aria-pressed={miniaturasAbiertas}
          aria-label={miniaturasAbiertas ? 'Ocultar miniaturas' : 'Mostrar miniaturas'}
          onClick={() => setMiniaturasAbiertas((v) => !v)}
        >
          <Icono nombre="menu" />
        </button>
        <span className="hidden text-[var(--color-info)] sm:block"><Icono nombre="documento" /></span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium">{modelo ?? (angosta ? `${prefijo}-${numero}` : `Packing ${prefijo}-${numero}`)}</p>
          {modelo
            ? <p className="truncate text-xs text-[var(--color-text-muted)]">{angosta ? posicion : `Packing ${prefijo}-${numero}`}</p>
            : totalModelos > 0 && (
              <p className="truncate text-xs text-[var(--color-text-muted)]">
                <span className="font-medium text-[var(--color-text)]">{revisados} de {totalModelos} revisados</span>
                {/* En el celular solo el avance (lo que se decide): el desglose por color queda para pantallas anchas. */}
                <span className="hidden sm:inline">{' · '}{resumen.listos} listos · {resumen.parciales} parciales · {resumen.sinFuentes} sin fuentes</span>
              </p>
            )}
        </div>
        {modelo && totalModelos > 0 && (
          <div className="flex items-center gap-1 text-sm sm:gap-2">
            {!angosta && <span className="text-[var(--color-text-muted)] tabular-nums">{posicion}</span>}
            <button type="button" aria-label="Modelo anterior" disabled={!anterior} onClick={() => anterior && abrirModelo(anterior)} className="btn-secondary">
              ←
            </button>
            <button type="button" aria-label="Modelo siguiente" disabled={!siguiente} onClick={() => siguiente && abrirModelo(siguiente)} className="btn-secondary">
              →
            </button>
            <label className="hidden items-center gap-1 sm:flex">
              <span className="sr-only">Saltar a un modelo</span>
              <select
                aria-label="Saltar a un modelo" value={modelo}
                onChange={(e) => abrirModelo(e.target.value)}
                className="input-field max-w-40 text-sm"
              >
                {resumen.modelos.map((m) => (
                  <option key={m} value={m}>{m}</option>
                ))}
              </select>
            </label>
            <button type="button" className="btn-secondary" aria-label="Ver páginas" onClick={volverAPaginas}>
              {angosta ? <Icono nombre="documento" /> : 'Ver páginas'}
            </button>
          </div>
        )}
        {!modelo && total > 0 && (
          <button
            type="button" className="btn-secondary" aria-label="Buscar" aria-pressed={buscando}
            onClick={() => (buscando ? cerrarBuscador() : setBuscando(true))}
          >
            <Icono nombre="buscar" />
          </button>
        )}
        {!modelo && total > 0 && (
          <button type="button" className="btn-secondary hidden sm:inline-block" aria-label="Imprimir" onClick={() => window.print()}>
            <Icono nombre="imprimir" />
          </button>
        )}
        {conversa && prefijo && Number(numero) > 0 && (
          <ChatPacking
            prefijo={prefijo} numero={Number(numero)} modeloActual={modeloActual}
            onIrAModelo={(m) => (modelo ? abrirModelo(m) : irAModelo(m))}
          />
        )}
        {/* En el celular, con un modelo abierto no entra: los informes son del packing y se bajan desde las páginas. */}
        {totalModelos > 0 && !(modelo && angosta) && (
          <MenuDescargar
            abierto={menu === 'descargar'} onCambiar={(v) => setMenu(v ? 'descargar' : null)}
            onInforme={(areas) => sacarInforme(areas)}
          />
        )}
        <MenuMas
          abierto={menu === 'mas'} onCambiar={(v) => setMenu(v ? 'mas' : null)}
          todos={todos} onTodos={elegirTodos} onAtajos={() => setAtajosAbiertos(true)}
          repuestos={{ activo: repuestos, cantidad: resumen.cantidadRepuestos, onCambiar: elegirRepuestos }}
          hojas={hojas} onHojas={elegirHojas}
          pantallaCompleta={document.fullscreenEnabled ? { activa: pantallaCompleta, onAlternar: alternarPantallaCompleta } : undefined}
          onImprimir={!modelo && total > 0 ? () => window.print() : undefined}
          onResumenCalidad={totalModelos > 0 ? () => void sacarResumenCalidad() : undefined}
          onExcelMedidas={totalModelos > 0 ? () => {
            setErrorDescarga(null)
            descargarExcelPesosMedidas(prefijo, Number(numero)).catch((err) =>
              setErrorDescarga(err instanceof Error ? err.message : 'No se pudo bajar el Excel.'))
          } : undefined}
        />
      </header>
      {subida.cola.length > 0 && (
        // Fotos que todavía no llegaron al servidor (están guardadas en el celular): siempre a la vista,
        // en cualquier modelo y aunque haya quedado una retenida por un error.
        <div
          role="status"
          className={`visor-oscuro visor-no-imprimir flex flex-wrap items-center gap-2 px-2 py-1 text-xs ${subidaDetenida ? 'bg-[var(--color-danger)] text-white' : subidaReintentando ? 'bg-[var(--color-warning-bg)] text-[var(--color-text)]' : 'bg-[var(--color-info-bg)] text-[var(--color-text)]'}`}
        >
          <span>
            {subidaDetenida
              ? esRechazoDeLaFoto(subidaDetenida.error)
                ? `${subida.cola.length} foto(s) sin subir: el servidor rechazó una (las demás siguen). Mirala en su modelo.`
                : `${subida.cola.length} foto(s) sin subir: una se detuvo. Siguen guardadas en el celular.`
              : subidaReintentando
                ? `${subida.cola.length} sin subir (${subidaReintentando.modelo})${subidaReintentando.error instanceof Error ? `: ${subidaReintentando.error.message}` : '.'} Se reintenta sola; siguen guardadas en el celular.`
                : `Subiendo ${subida.cola.length} foto(s)… guardadas en el celular hasta que lleguen.`}
          </span>
          {!subidaDetenida && subidaReintentando && (
            <button type="button" className="btn-secondary" onClick={() => subida.reintentar(subidaReintentando.id)}>Reintentar ahora</button>
          )}
          {subidaDetenida && (
            <button type="button" className="btn-secondary" onClick={() => abrirModelo(subidaDetenida.modelo)}>Ver {subidaDetenida.modelo}</button>
          )}
        </div>
      )}
      {errorRevision && (
        <div role="alert" className="visor-oscuro visor-no-imprimir flex items-center justify-between gap-2 bg-[var(--color-danger-bg)] px-3 py-1 text-sm text-[var(--color-danger)]">
          <span>{errorRevision}</span>
          <button type="button" className="btn-secondary" aria-label="Cerrar aviso de revisión" onClick={() => setErrorRevision(null)}>✕</button>
        </div>
      )}
      {avisoFin && (
        <div role="status" className="visor-oscuro visor-no-imprimir flex items-center justify-between gap-2 bg-[var(--color-success-bg)] px-3 py-1 text-sm text-[var(--color-success)]">
          <span>✓ No quedan hojas pendientes: todo el packing está revisado.</span>
          <span className="flex gap-2">
            <button type="button" className="btn-secondary" onClick={() => sacarInforme()}>Sacar informe</button>
            <button type="button" className="btn-secondary" aria-label="Cerrar aviso de revisión terminada" onClick={() => setAvisoFin(false)}>✕</button>
          </span>
        </div>
      )}
      {informeAbierto && (
        <VistaPreviaInforme
          prefijo={prefijo} numero={Number(numero)} areas={informeAbierto} repuestos={repuestos}
          titulo={tituloInforme(informeAbierto)}
          onCerrar={() => setInformeAbierto(null)}
        />
      )}
      {pesosResumen && (
        <ElegirPesoInforme
          opciones={pesosResumen} titulo="Resumen de calidad" onDescargar={bajarResumenCalidad}
          onCerrar={() => setPesosResumen(null)}
        />
      )}
      {generandoInforme && (
        <div role="status" className="visor-oscuro visor-no-imprimir bg-[var(--color-info-bg)] px-3 py-1 text-sm text-[var(--color-info)]">
          Armando el informe… puede tardar unos segundos.
        </div>
      )}
      {errorDescarga && (
        <div role="alert" className="visor-oscuro visor-no-imprimir flex items-center justify-between gap-2 bg-[var(--color-danger-bg)] px-3 py-1 text-sm text-[var(--color-danger)]">
          <span>{errorDescarga}</span>
          <button type="button" className="btn-secondary" aria-label="Cerrar aviso" onClick={() => setErrorDescarga(null)}>✕</button>
        </div>
      )}

      <div className="relative flex min-h-0 flex-1">
        {miniaturasAbiertas && total > 0 && (
          <>
            {compacto && (
              <button
                type="button" aria-label="Cerrar miniaturas" tabIndex={-1}
                className="visor-no-imprimir absolute inset-0 z-10 bg-black/40" onClick={() => setMiniaturasAbiertas(false)}
              />
            )}
            <PanelMiniaturas
              tarjetas={tarjetas} prefijo={prefijo} numero={numero}
              actual={modelo ? tarjetas.findIndex((t) => t.modelo === modelo) : paginaActual}
              superpuesto={compacto} onElegir={elegirMiniatura}
              veredictos={tarjetas.map((t) => t.observaciones.veredicto)}
              resaltadas={buscando ? resaltadas : undefined}
            />
          </>
        )}
        <div className="relative flex min-w-0 flex-1 flex-col">
          <div
            ref={areaRef} tabIndex={-1}
            className={`visor-area min-h-0 flex-1 overflow-auto overscroll-contain ${compacto ? 'px-2' : 'px-4'}`}
            // El foco es solo para que ↑/↓/Espacio scrolleen: sin anillo. Inline
            // porque el `:focus-visible` global (sin @layer) le gana a la
            // utilidad `outline-none`.
            style={{ outline: 'none' }}
          >
            {modelo ? (
              <div className="mx-auto my-2 flex max-w-xl flex-col gap-3 rounded bg-[var(--color-surface)] p-3 sm:my-4 sm:p-4 text-[var(--color-text)] shadow-[0_2px_10px_rgba(0,0,0,0.55)]">
                <h1 className="page-title">{angosta ? modelo : `Control Packing UL -- ${modelo}`}</h1>
                <CapturaPanel params={params} modelo={modelo} onCerrar={volverAPaginas} />
              </div>
            ) : (
              <>
                {catalogo.isLoading && <Aviso><LoadingBlock label="Buscando modelos…" /></Aviso>}
                {catalogo.error && (
                  <Aviso>
                    <CatalogoErrorBlock
                      error={catalogo.error} sinNew={resumen.sinNew} todos={todos}
                      onRetry={() => catalogo.refetch()} onVerTodos={elegirTodos}
                    />
                  </Aviso>
                )}
                {catalogo.data && total === 0 && (
                  <Aviso>
                    <p className="text-sm text-[var(--color-text-muted)]">
                      {hojas === 'pendientes' ? 'No quedan hojas pendientes: todas están revisadas.'
                        : hojas === 'observaciones' ? 'Ninguna hoja tiene observación.'
                        : todos ? 'Sin modelos en este packing.' : 'Sin modelos NEW en este packing.'}
                    </p>
                  </Aviso>
                )}
                {total > 0 && (
                  <div
                    className={`visor-columna mx-auto flex flex-col ${compacto ? 'gap-3 py-2' : 'gap-4 py-4'}`}
                    // `--visor-zoom`: los campos de la hoja compensan el zoom para no bajar de 16 px reales (index.css).
                    style={{ width: hojaAncho, zoom, '--visor-zoom': zoom } as CSSProperties}
                  >
                    {tarjetas.map((t, i) => {
                      const esActual = i === coincidenciaActual
                      const coincide = resaltadas.has(i)
                      return (
                      <section
                        key={t.modelo} data-pagina={i} data-modelo={t.modelo} aria-label={`Página ${i + 1} de ${total}`}
                        // Colores fijos: el marco es siempre oscuro, sea cual sea el tema.
                        data-coincidencia={esActual ? 'actual' : coincide ? 'si' : undefined}
                        className={`visor-hoja bg-[var(--color-surface)] text-[var(--color-text)] shadow-[0_2px_10px_rgba(0,0,0,0.55)] ${compacto ? 'p-3' : 'p-6'} ${
                          esActual ? 'ring-4 ring-[#ff9f1c]' : coincide ? 'ring-2 ring-[#f9c74f]/70' : ''
                        }`}
                        // En el celular la hoja mide lo que su contenido: la proporción de página solo dejaba aire abajo.
                        style={compacto ? undefined : { aspectRatio: `${hojaAncho} / ${hojaAlto}` }}
                      >
                        <HojaRevision
                          t={t} prefijo={prefijo} numero={numero} params={params} mostrarBadgeNew={todos}
                          altoImagen={compacto ? 'h-40' : 'h-72'} subida={subida} onAbrir={abrirModelo}
                          onVerGrande={(items, inicio) => setVistaPrevia({ items, inicio })}
                          onRevisado={avanzarTrasRevisar} onError={fallaRevision} revisando={resumen.revisando[t.modelo]}
                        />
                      </section>
                      )
                    })}
                  </div>
                )}
              </>
            )}
          </div>
          {buscando && !modelo && (
            <BuscadorVisor
              termino={termino} onTermino={cambiarTermino} cantidad={coincidencias.length} cursor={cursorSeguro}
              onAvanzar={avanzarCoincidencia} onCerrar={cerrarBuscador} inputRef={buscadorRef}
            />
          )}
          {!modelo && total > 0 && (
            <PildoraVisor
              pagina={paginaActual} total={total} onIrA={irAPagina}
              zoom={zoom} canZoomIn={canZoomIn} canZoomOut={canZoomOut} onZoomIn={zoomIn} onZoomOut={zoomOut}
              ajusteSiguiente={ajusteSiguiente} onAjustar={ajustar}
            />
          )}
        </div>
      </div>
      {vistaPrevia && <VisorImagen items={vistaPrevia.items} inicio={vistaPrevia.inicio} onCerrar={() => setVistaPrevia(null)} />}
      {atajosAbiertos && <AtajosDialog onCerrar={() => setAtajosAbiertos(false)} />}
    </div>
  )
}
