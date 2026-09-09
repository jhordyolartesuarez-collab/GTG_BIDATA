import { describe, expect, it, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { TechnicalSheetDocument } from './TechnicalSheetDocument'
import { buildTechnicalSheetData, type TechnicalSheetData } from '../../utils/technicalSheetMapping'
import * as imagesApi from '../../api/images'

vi.mock('../../api/images')

// Default global: ProductImage también consulta el estado de fondo (fase
// 2026-08-29) para decidir si pide la variante aprobada. Sin este mock por
// defecto, React Query se queja de una queryFn que resuelve `undefined`.
beforeEach(() => {
  vi.mocked(imagesApi.obtenerEstadoFondo).mockResolvedValue({
    sku: '', carpeta: null, clasificacion: 'INDETERMINATE', metodo: 'NINGUNO',
    tiene_derivado: false, hash_original_corto: null, hash_derivado_corto: null,
    estado_revision: null, creado_at: null, usuario: null, revisado_por: null, revisado_at: null,
  })
})

function renderDoc(data: TechnicalSheetData) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <TechnicalSheetDocument data={data} />
    </QueryClientProvider>,
  )
}

const REFERENCE_RECORD: Record<string, string> = {
  modelo: '8100B-S/24',
  sku: '24928',
  descripcion: 'CORTA MAYOLICA SEMI PROF 60CM BASE-AL+ABS MAX:12MM',
  marca: 'TILER',
  lnegocio: 'MAQUINARIA',
  aplicacion: 'Aplicación de referencia del cortamayólica.',
  recomendaciones: 'Recomendación de referencia.',
  observaciones: 'Observación de referencia.',
  campo1: 'Longitud máx. de corte',
  valor1: '600 mm',
  carac1: 'Accesorio',
  valorpunto1: 'Rueda de corte',
}

function referenceData(overrides: Record<string, string> = {}): TechnicalSheetData {
  const record = { ...REFERENCE_RECORD, ...overrides }
  return buildTechnicalSheetData((l) => record[l])
}

describe('TechnicalSheetDocument -- producto de referencia 24928', () => {
  beforeEach(() => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '24928', status: 'ENCONTRADA', content_type: 'image/png', size_bytes: 1000, advertencia: null,
    })
    vi.mocked(imagesApi.urlImagenProducto).mockReturnValue('http://127.0.0.1:8000/api/products/24928/image')
  })

  it('muestra el título FICHA TÉCNICA', () => {
    renderDoc(referenceData())
    expect(screen.getByText('FICHA TÉCNICA')).toBeInTheDocument()
  })

  it('muestra Modelo, SKU, Marca y Descripción', () => {
    renderDoc(referenceData())
    expect(screen.getByText('8100B-S/24')).toBeInTheDocument()
    expect(screen.getByText('24928')).toBeInTheDocument()
    expect(screen.getByText('TILER')).toBeInTheDocument()
    expect(screen.getByText(/CORTA MAYOLICA SEMI PROF/)).toBeInTheDocument()
  })

  it('muestra Aplicación, Recomendaciones y Observaciones en ese orden', () => {
    renderDoc(referenceData())
    const titles = screen.getAllByText(/^(Aplicación:|Recomendaciones:|Observaciones:)$/).map((el) => el.textContent)
    expect(titles).toEqual(['Aplicación:', 'Recomendaciones:', 'Observaciones:'])
  })

  it('muestra las características web con el contenido real como etiqueta', () => {
    renderDoc(referenceData())
    expect(screen.getByText('Accesorio:')).toBeInTheDocument()
    expect(screen.getByText('Rueda de corte')).toBeInTheDocument()
  })

  it('no asume etiquetas fijas -- una Carac no estándar se muestra tal cual', () => {
    renderDoc(referenceData({ carac1: 'Voltaje de operación', valorpunto1: '220V' }))
    expect(screen.getByText('Voltaje de operación:')).toBeInTheDocument()
    expect(screen.getByText('220V')).toBeInTheDocument()
    expect(screen.queryByText('Accesorio:')).not.toBeInTheDocument()
  })

  it('NUNCA muestra Nº ORDEN, AVANCE, VIGENTE, FT.WEB ni "Cogito, ergo sum"', () => {
    renderDoc(referenceData())
    expect(screen.queryByText(/N.?\s*ORDEN/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/AVANCE/)).not.toBeInTheDocument()
    expect(screen.queryByText(/VIGENTE/)).not.toBeInTheDocument()
    expect(screen.queryByText(/FT\.\s*WEB/)).not.toBeInTheDocument()
    expect(screen.queryByText(/Cogito, ergo sum/i)).not.toBeInTheDocument()
  })

  it('NO incluye ningún logotipo gráfico SAFARI -- solo texto en el pie', () => {
    const { container } = renderDoc(referenceData())
    const images = container.querySelectorAll('img')
    // La única <img> posible es la fotografía del producto (mismo SKU), nunca un logo.
    for (const img of images) {
      expect(img.getAttribute('src')).not.toMatch(/logo/i)
      expect(img.getAttribute('alt')).not.toMatch(/safari/i)
    }
    expect(screen.getByText('@SafariGroupPeru')).toBeInTheDocument()
    expect(screen.getByText('www.safari.com.pe')).toBeInTheDocument()
    expect(screen.getByText('@safarigroupperu')).toBeInTheDocument()
    expect(screen.getByText('@safari.group')).toBeInTheDocument()
  })

  it('especificaciones: solo se muestran parejas Campo/Valor completas', () => {
    renderDoc(referenceData({ campo2: 'Grosor', valor2: '', campo1: 'Longitud', valor1: '600 mm' }))
    expect(screen.getByText('Longitud')).toBeInTheDocument()
    expect(screen.queryByText('Grosor')).not.toBeInTheDocument() // Campo2 sin Valor2: se omite del documento
  })

  it('sin ninguna especificación completa -- mensaje neutral, no listado vacío roto', () => {
    renderDoc(referenceData({ campo1: '', valor1: '', carac1: '', valorpunto1: '' }))
    expect(screen.getByText('Sin especificaciones técnicas registradas.')).toBeInTheDocument()
  })

  it('texto extenso de Observaciones se muestra completo, sin truncar ni agregar ellipsis', () => {
    const textoLargo = 'Palabra '.repeat(300).trim()
    renderDoc(referenceData({ observaciones: textoLargo }))
    const el = screen.getByText((_, node) => node?.textContent === textoLargo)
    expect(el.textContent).toBe(textoLargo)
    expect(el.textContent).not.toMatch(/…|\.\.\.$/)
  })

  it('31 especificaciones completas se renderizan todas', () => {
    const record: Record<string, string> = { ...REFERENCE_RECORD }
    for (let n = 1; n <= 31; n++) {
      record[`campo${n}`] = `EtiquetaReal${n}`
      record[`valor${n}`] = `ValorReal${n}`
    }
    renderDoc(referenceData(record))
    for (let n = 1; n <= 31; n++) {
      expect(screen.getByText(`EtiquetaReal${n}`)).toBeInTheDocument()
    }
  })
})

// Contrato de COMPOSICIÓN (corrección 2026-08-07). jsdom no calcula layout,
// así que estas pruebas verifican la estructura del DOM, que es justamente lo
// que hace que la geometría sea estable: la descripción vive en la columna
// izquierda y la imagen en la derecha, de modo que ninguna longitud de texto
// puede desplazarla. La comprobación geométrica real se hace en navegador
// (sección 14 del encargo).
describe('TechnicalSheetDocument -- composición (SKU antes de MODELO, imagen estable)', () => {
  beforeEach(() => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '24928', status: 'ENCONTRADA', content_type: 'image/png', size_bytes: 1000, advertencia: null,
    })
    vi.mocked(imagesApi.urlImagenProducto).mockReturnValue('http://127.0.0.1:8000/api/products/24928/image')
  })

  function posicionEnDocumento(container: HTMLElement, selector: string): number {
    const todos = Array.from(container.querySelectorAll('*'))
    const el = container.querySelector(selector)
    expect(el, `no se encontró ${selector}`).not.toBeNull()
    return todos.indexOf(el as Element)
  }

  it('SKU aparece ANTES de MODELO en el documento', () => {
    const { container } = renderDoc(referenceData())
    expect(posicionEnDocumento(container, '.ts-sku-row')).toBeLessThan(
      posicionEnDocumento(container, '.ts-modelo-row'),
    )
  })

  it('SKU y MODELO están en líneas distintas (dos bloques hermanos, no un solo párrafo)', () => {
    const { container } = renderDoc(referenceData())
    const sku = container.querySelector('.ts-sku-row')!
    const modelo = container.querySelector('.ts-modelo-row')!
    expect(sku).not.toBe(modelo)
    expect(sku.contains(modelo)).toBe(false)
    expect(modelo.contains(sku)).toBe(false)
    expect(sku.parentElement).toBe(modelo.parentElement)
    expect(sku.textContent).toBe('SKU:24928')
    expect(modelo.textContent).toBe('MODELO:8100B-S/24')
  })

  it('el orden del bloque superior izquierdo es descripción -> SKU -> MODELO -> ESPECIFICACIONES', () => {
    const { container } = renderDoc(referenceData())
    const orden = ['.ts-description', '.ts-sku-row', '.ts-modelo-row', '.ts-espec-header'].map((s) =>
      posicionEnDocumento(container, s),
    )
    expect(orden).toEqual([...orden].sort((a, b) => a - b))
  })

  it('la descripción vive en la columna izquierda y la imagen en la derecha -- nunca en el mismo contenedor', () => {
    const { container } = renderDoc(referenceData())
    const izquierda = container.querySelector('.ts-col-left')!
    const derecha = container.querySelector('.ts-col-right')!
    const descripcion = container.querySelector('.ts-description')!
    const imagen = container.querySelector('.ts-image-frame')!

    expect(izquierda.contains(descripcion)).toBe(true)
    expect(izquierda.contains(imagen)).toBe(false)
    expect(derecha.contains(imagen)).toBe(true)
    expect(derecha.contains(descripcion)).toBe(false)
  })

  it.each([
    ['corta', 'TALADRO'],
    ['normal', 'CORTA MAYOLICA SEMI PROF 60CM BASE-AL+ABS MAX:12MM'],
    ['larga', 'CORTA MAYOLICA SEMI PROFESIONAL '.repeat(6).trim()],
    ['extremadamente larga', 'DESCRIPCION COMERCIAL MUY EXTENSA '.repeat(80).trim()],
  ])('descripción %s: se muestra completa y la imagen sigue siendo el primer elemento de la columna derecha', (
    _caso,
    descripcion,
  ) => {
    const { container } = renderDoc(referenceData({ descripcion }))
    const textoRenderizado = container.querySelector('.ts-description')!.textContent
    // Sin truncamiento silencioso: se muestra exactamente lo recibido.
    expect(textoRenderizado).toBe(descripcion)
    expect(textoRenderizado).not.toMatch(/…|\.\.\.$/)

    const derecha = container.querySelector('.ts-col-right')!
    expect(derecha.firstElementChild).toBe(container.querySelector('.ts-image-frame'))
  })

  it('la posición de la imagen no depende del contenido: idéntica con descripción/especificaciones mínimas y máximas', () => {
    const minimo = renderDoc(referenceData({ descripcion: 'X' }))
    const posMin = posicionEnDocumento(minimo.container, '.ts-image-frame')
    const rutaMin = rutaDeAncestros(minimo.container.querySelector('.ts-image-frame')!)
    minimo.unmount()

    const record: Record<string, string> = {
      descripcion: 'DESCRIPCION COMERCIAL MUY EXTENSA '.repeat(80).trim(),
      aplicacion: 'Aplicación extensa. '.repeat(200).trim(),
      recomendaciones: 'Recomendación extensa. '.repeat(200).trim(),
    }
    for (let n = 1; n <= 31; n++) {
      record[`campo${n}`] = `Etiqueta larguísima de especificación número ${n}`
      record[`valor${n}`] = `Valor larguísimo de especificación número ${n}`
    }
    const maximo = renderDoc(referenceData(record))
    const rutaMax = rutaDeAncestros(maximo.container.querySelector('.ts-image-frame')!)

    // Misma ruta estructural (mismo contenedor, misma posición dentro de él):
    // el marco de imagen no se reubica por la longitud del contenido.
    expect(rutaMax).toEqual(rutaMin)
    expect(posicionEnDocumento(maximo.container, '.ts-image-frame')).toBeGreaterThan(posMin)
  })

  function rutaDeAncestros(el: Element): string[] {
    const ruta: string[] = []
    let actual: Element | null = el
    while (actual && !actual.classList.contains('ts-sheet')) {
      const padre: Element | null = actual.parentElement
      if (!padre) break
      ruta.unshift(`${padre.className}[${Array.from(padre.children).indexOf(actual)}]`)
      actual = padre
    }
    return ruta
  }

  it('sin SKU: se muestra el marcador neutro y el orden SKU->MODELO se mantiene', () => {
    const { container } = renderDoc(referenceData({ sku: '' }))
    expect(container.querySelector('.ts-sku-row')!.textContent).toBe('SKU:—')
    expect(posicionEnDocumento(container, '.ts-sku-row')).toBeLessThan(
      posicionEnDocumento(container, '.ts-modelo-row'),
    )
  })

  it('Aplicación y Recomendaciones extensas se muestran completas y permanecen bajo la imagen', () => {
    const aplicacion = 'Aplicación extensa. '.repeat(200).trim()
    const recomendaciones = 'Recomendación extensa. '.repeat(200).trim()
    const { container } = renderDoc(referenceData({ aplicacion, recomendaciones }))
    const cajas = Array.from(container.querySelectorAll('.ts-desc-box .ts-desc-body')).map((e) => e.textContent)
    expect(cajas[0]).toBe(aplicacion)
    expect(cajas[1]).toBe(recomendaciones)
    expect(posicionEnDocumento(container, '.ts-image-frame')).toBeLessThan(
      posicionEnDocumento(container, '.ts-desc-box'),
    )
  })

  it('la ficha no contiene NINGUNA marca institucional de GTG.BIDATA', () => {
    const { container } = renderDoc(referenceData())
    const texto = container.textContent ?? ''
    for (const prohibido of ['GTG', 'Glory To God', 'Cogito', 'ergo sum', '1637', 'BIDATA']) {
      expect(texto).not.toMatch(new RegExp(prohibido, 'i'))
    }
    // Tampoco controles de edición dentro del documento reproducido.
    expect(container.querySelectorAll('button, input, select, textarea')).toHaveLength(0)
  })
})

describe('TechnicalSheetDocument -- imagen', () => {
  it('imagen encontrada: renderiza <img> apuntando al endpoint del backend, no a una ruta local', async () => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '24928', status: 'ENCONTRADA', content_type: 'image/png', size_bytes: 1000, advertencia: null,
    })
    vi.mocked(imagesApi.urlImagenProducto).mockReturnValue('http://127.0.0.1:8000/api/products/24928/image')
    renderDoc(referenceData())
    const img = await screen.findByAltText(/Fotografía del producto SKU 24928/)
    expect(img).toHaveAttribute('src', 'http://127.0.0.1:8000/api/products/24928/image')
    expect(img.getAttribute('src')).not.toMatch(/^file:/)
    expect(img.getAttribute('src')).not.toMatch(/C:\\|OneDrive/)
  })

  it('imagen no encontrada: muestra el mensaje "Imagen no disponible para el SKU"', async () => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '999999', status: 'NO_ENCONTRADA', content_type: null, size_bytes: null, advertencia: null,
    })
    renderDoc(referenceData({ sku: '999999' }))
    expect(await screen.findByText('Imagen no disponible para el SKU 999999')).toBeInTheDocument()
  })

  it('imagen vacía (0 bytes): se trata igual que no disponible, nunca se intenta mostrar', async () => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '1111', status: 'VACIA', content_type: null, size_bytes: 0, advertencia: null,
    })
    renderDoc(referenceData({ sku: '1111' }))
    expect(await screen.findByText('Imagen no disponible para el SKU 1111')).toBeInTheDocument()
  })

  // jsdom no descarga la imagen ni calcula su proporción: lo verificable aquí
  // es que el marco NUNCA impone dimensiones al <img> (lo que la deformaría)
  // y que el ajuste queda en manos de object-fit del CSS. La comprobación con
  // imágenes reales horizontales/verticales/cuadradas se hace en navegador.
  it('el <img> no recibe width/height forzados -- la proporción la decide object-fit, sin deformar', async () => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '24928', status: 'ENCONTRADA', content_type: 'image/png', size_bytes: 1000, advertencia: null,
    })
    vi.mocked(imagesApi.urlImagenProducto).mockReturnValue('http://127.0.0.1:8000/api/products/24928/image')
    const { container } = renderDoc(referenceData())
    const img = await screen.findByAltText(/Fotografía del producto SKU 24928/)
    expect(img).not.toHaveAttribute('width')
    expect(img).not.toHaveAttribute('height')
    expect(img.getAttribute('style')).toBeNull()
    expect(container.querySelector('.ts-image-frame')!.contains(img)).toBe(true)
  })

  it('sin imagen: el marco conserva su lugar en la columna derecha y muestra el marcador accesible', async () => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '999999', status: 'NO_ENCONTRADA', content_type: null, size_bytes: null, advertencia: null,
    })
    const { container } = renderDoc(referenceData({ sku: '999999' }))
    await screen.findByText('Imagen no disponible para el SKU 999999')
    const marco = container.querySelector('.ts-image-frame')!
    expect(container.querySelector('.ts-col-right')!.firstElementChild).toBe(marco)
    expect(marco.querySelector('[role="img"]')).not.toBeNull()
  })
})

describe('TechnicalSheetDocument -- componente único reutilizado', () => {
  // El código fuente se lee con `import.meta.glob` de Vite (no con `fs`): así
  // la prueba no necesita tipos de Node ni conocer el directorio de trabajo.
  const fuentes = import.meta.glob('../../features/**/*.tsx', { query: '?raw', import: 'default', eager: true }) as Record<
    string,
    string
  >

  it('ninguna página define su propia copia de la ficha: todas importan el mismo componente', () => {
    const paginas = [
      'products/ProductEditPage.tsx',
      'products/EditGridPage.tsx',
      'add/AddProductsPage.tsx',
      'hybrid/HybridPage.tsx',
    ]
    for (const ruta of paginas) {
      const clave = Object.keys(fuentes).find((k) => k.endsWith(ruta))
      expect(clave, `no se encontró el archivo ${ruta}`).toBeDefined()
      const fuente = fuentes[clave!]
      expect(fuente, `${ruta} debe reutilizar TechnicalSheetPreview`).toMatch(/TechnicalSheetPreview/)
      expect(fuente, `${ruta} no debe reimplementar el documento`).not.toMatch(/ts-sheet|ts-image-frame|FICHA TÉCNICA/)
    }
  })
})
