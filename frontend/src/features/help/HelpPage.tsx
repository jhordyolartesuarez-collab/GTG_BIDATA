import { useState } from 'react'
import { useAuth } from '../auth/AuthContext'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { MedirConexion } from './MedirConexion'

interface HelpItem {
  question: string
  answer: string
}

interface Paso {
  icono: string
  titulo: string
  texto: string
}

// Guía del equipo de calidad (rol CONTROL_CALIDAD): lo que hacen cada día, en orden.
const PASOS_CALIDAD: Paso[] = [
  { icono: '📷', titulo: '1. Elige el packing', texto: 'Entra a "Control Packing UL", escribe el prefijo y el número del packing y toca "Buscar modelos" (o tócalo en el control de packings de abajo). Siempre se muestran todos los modelos.' },
  { icono: '🪟', titulo: '2. Abre la ventana propia', texto: 'Toca "Abrir en ventana propia": verás una hoja por modelo con la foto de referencia y la que llegó. Baja con el dedo o con las flechas. Con 💬 (arriba) hablas con el equipo del packing; si el mensaje va sobre el modelo que estás viendo, tocar su nombre lleva a esa hoja. Toca "Activar avisos en este celular" una vez y te llega cada mensaje aunque tengas la app cerrada.' },
  { icono: '✅', titulo: '3. Da el veredicto', texto: '"Sin observaciones" con un toque. Si algo no coincide, "Observación": marca uno o varios motivos (CCA, BIDATA o ID). Cada motivo tiene su línea de detalle y su 📷: la foto queda como evidencia de ese motivo y cada área ve solo lo suyo en su informe. Lo último que escribiste para un motivo aparece como sugerencia (↺) en el siguiente modelo. Si revisaste varias cajas, anota cuántas y en cuántas estaba el problema. Si una foto no alcanza, "Grabar video" en la captura del modelo.' },
  { icono: '⚖️', titulo: '4. Peso y medidas', texto: 'Abre "Pesos y medidas" en la hoja: el peso en kg y las medidas como largo x ancho x alto, por ejemplo 40 x 30 x 20. Toca "Guardar medidas".' },
  { icono: '📄', titulo: '5. Saca los informes', texto: 'En el botón de descarga (⬇) están los tres informes, una página por modelo y con las fotos en su calidad original: el completo, el de ID (marketing) y el de CCA y BIDATA. Cada uno abre primero una vista previa con las hojas tal cual saldrán: toca un título, un encabezado o una nota para cambiarlo y luego "Descargar este PDF". Lo que cambies solo va en ese PDF (no cambia las observaciones) y se recuerda en el equipo hasta que toques "Restaurar". En el menú ⋮ ("Más") quedan el resumen de calidad y el Excel de pesos y medidas del packing.' },
  { icono: '🔑', titulo: '6. Cuida tu cuenta', texto: 'Cambia tu contraseña o el tema visual (por ejemplo "Cristal") cuando quieras desde "Cuenta y tema" en el menú. Lo que escribes se guarda solo: si se recarga la app, no pierdes nada.' },
]

const ITEMS_CALIDAD: HelpItem[] = [
  {
    question: '¿Qué significan los colores de la tarjeta?',
    answer: 'Rojo: todavía no hay fotos de ese modelo. Verde: ya hay foto del producto. Ámbar: hay fotos de placa o manual pero falta la del producto. El color solo habla de las fotos; el veredicto (Sin observaciones / Observación) es aparte.',
  },
  {
    question: '¿Por qué un modelo solo muestra la foto "Llegó"?',
    answer: 'Porque no tiene foto de referencia todavía. La referencia sale de la carpeta del scrapeo (siempre la foto "A") o, si no está ahí, del repositorio de productos.',
  },
  {
    question: '¿Qué significan CCA, BIDATA e ID?',
    answer: 'Son las áreas a las que va cada observación: CCA (producto roto o golpeado, caja rota, observación de caja como doble cinta o caja chancada, accesorio faltante), BIDATA (cambio de descripción) e ID (diferencia de diseño, o algo del producto que la web no muestra: "Agregar a la web"). Solo BIDATA e ID llegan a la ficha TOGroup; lo de CCA es del envío y queda en los informes. Los informes las ponen en la nota de cada hoja, y en el botón de descarga (⬇) se baja el de ID (marketing) o el de CCA y BIDATA por separado.',
  },
  {
    question: 'Las imágenes tardan en aparecer, ¿qué hago?',
    answer: 'La primera vez que abres un packing en un dispositivo se descargan todas las fotos; después quedan guardadas en el equipo y cargan al instante. Si no llegan, revisa tu conexión y recarga la página.',
  },
  {
    question: 'Me equivoqué en un veredicto o en una medida',
    answer: 'Vuelve a tocar "Sin observaciones" u "Observación" (o a guardar las medidas): el último dato guardado es el que cuenta. Marcar sin observaciones una hoja con observación borra los motivos y la nota, y te pregunta antes. Si la revisión fue por error (por ejemplo, de prueba), "Quitar observación" junto al sello la borra y el modelo vuelve a pendiente.',
  },
  {
    question: '¿Puedo cambiar los textos de un informe antes de bajarlo?',
    answer: 'Sí. Al elegir un informe en el botón de descarga (⬇) se abre la vista previa: cada hoja tal cual saldrá en el PDF. Puedes cambiar el título y el subtítulo de la portada y, por modelo, el encabezado, la etiqueta "PRODUCTO NUEVO" (déjala vacía para quitarla) y las notas (una por línea). Toca el texto en la hoja para ir a su campo. "↺ original" deshace un campo y "Restaurar textos originales" todos. El pie de página y la marca INFORME PARCIAL no se cambian. Lo editado solo va en el PDF que bajas: las observaciones guardadas quedan igual.',
  },
  {
    question: '¿Cómo abro un caso de una observación?',
    answer: 'En la hoja del modelo con "Observación", toca "📋 Abrir caso": se abre el caso en su propia ventana con los datos de la observación y sus fotos. Si el modelo ya tiene un caso abierto, el botón muestra su número y estado y lo abre. Todos los casos están en "Casos" del menú; "Me toca" muestra los que esperan una decisión tuya.',
  },
  {
    question: '¿Quién decide en un caso?',
    answer: 'EVENTURA tiene la decisión final: toma el caso en revisión, aprueba o rechaza los movimientos entre ATE CENTRAL y CANGALLO, decide la solución en la misma sede, da el visto bueno final y cierra. JSERNA registra la solución aplicada y el número de Orden de Trabajo (o marca que el caso no lleva OT) y envía el informe. Todo el equipo puede comentar, mencionar con @USUARIO, agregar fotos, completar código, cantidad y motivo, y solicitar un movimiento. Cada paso queda en la actividad del caso con quién y cuándo.',
  },
  {
    question: '¿Cómo menciono a alguien en un caso?',
    answer: 'En el comentario escribe @ y las primeras letras (por ejemplo @JSE): elige a la persona de la lista. Le llega un aviso en la campana 🔔 (y al celular si activó los avisos) con el enlace directo al caso y tu comentario.',
  },
  {
    question: '¿Veo los cambios de otros sin recargar?',
    answer: 'Sí: comentarios, fotos, decisiones y datos aparecen solos mientras tienes el caso abierto, y verás "X está escribiendo…". Si se corta internet aparece un aviso amarillo y la pantalla se reconecta sola al volver la red, sin repetir nada. Si al guardar te dice que otra persona cambió el caso, revisa lo nuevo (si cambió lo mismo que tú, se muestra su valor y el tuyo) y vuelve a confirmar: nada se pisa sin que lo veas.',
  },
  {
    question: '¿Cómo busco un producto?',
    answer: 'En "Buscar productos" escribe un Modelo o un SKU: la aplicación detecta sola cuál es y muestra los resultados mientras escribes. Con las flechas ↑/↓ eliges uno y con Enter abres su ficha.',
  },
]

// Migra conceptualmente el contenido útil de INSTRUCCIONES_DASH (sección 28
// del encargo) -- redactado de nuevo para la aplicación, no copiado tal cual.
const ITEMS: HelpItem[] = [
  {
    question: '¿Cómo busco un producto?',
    answer:
      'Usa "Buscar productos" para una búsqueda individual por Modelo o SKU, o pega una columna copiada desde Excel (una entrada por línea) en la búsqueda masiva para buscar muchos a la vez.',
  },
  {
    question: '¿Cómo copio y pego Modelos o SKU desde Excel?',
    answer:
      'Selecciona la columna en Excel, cópiala (Ctrl+C) y pégala directamente en el cuadro de texto correspondiente. La aplicación separa automáticamente las líneas y descarta filas vacías.',
  },
  {
    question: '¿Cómo edito un producto?',
    answer:
      'Búscalo, entra a su detalle y modifica los campos que necesites. Una celda que dejas vacía borra el valor anterior. Al terminar, genera la auditoría previa antes de continuar -- nunca se guarda nada automáticamente.',
  },
  {
    question: '¿Cómo hago zoom en la vista previa de la ficha técnica?',
    answer:
      'Usa los botones +/− o "Ajustar al ancho"/"Ajustar a página" de la barra de herramientas. En el celular también podés pellizcar con dos dedos sobre el documento para acercar o alejar.',
  },
  {
    question: '¿Qué es "Editar en ficha"?',
    answer:
      'Permite editar los campos directamente sobre el documento de la vista previa, en vez del formulario. Solo se puede editar la Propuesta -- nunca cambia el producto real hasta que generes la auditoría previa y guardes.',
  },
  {
    question: '¿Cómo agrego productos nuevos?',
    answer:
      'En "Agregar productos", pega una tabla completa copiada desde Excel (con encabezados en la primera fila). No incluyas Nº ORDEN, AVANCE, VIGENTE ni FT.WEB -- la aplicación los calcula. Si el Modelo no está en ZK_ORDENAMIENTO.xlsx, el alta queda bloqueada: la aplicación no crea registros ahí, solo los consulta.',
  },
  {
    question: '¿Qué es el modo híbrido?',
    answer:
      'Permite pegar una tabla que puede mezclar productos existentes y nuevos en el mismo lote. Cada fila se clasifica automáticamente como Existente, Nuevo, Conflictivo, Duplicado en la carga, Inválido o Sin cambios.',
  },
  {
    question: '¿Qué significan los errores Campo/Valor?',
    answer:
      'Cada especificación técnica es una pareja Campo/Valor. Si el Campo tiene contenido pero el Valor está vacío (o al revés), es un error bloqueante. Un hueco -- una pareja vacía entre dos parejas completas -- es solo una advertencia.',
  },
  {
    question: '¿Qué es ZK?',
    answer:
      'ZK_ORDENAMIENTO.xlsx es el archivo externo del que se consulta si un producto está VIGENTE o DESCONTINUADO. Si el Modelo no aparece ahí, la aplicación no puede determinar VIGENTE y bloquea la operación -- nunca inventa un valor.',
  },
  {
    question: '¿Qué significa AVANCE?',
    answer:
      'Es un indicador calculado por la aplicación sobre qué tan completa está la ficha técnica de un producto (las 31 parejas Campo/Valor, más Aplicación/Recomendaciones/Observaciones/Accesorios/Medidas/Peso/Empaque).',
  },
  {
    question: '¿Qué significa FT. WEB?',
    answer:
      'Indica si el producto es apto para publicarse en la web. Se calcula según la línea de negocio y si AVANCE está vacío o no -- no depende de si el producto está VIGENTE o DESCONTINUADO.',
  },
  {
    question: '¿Qué es el dry-run?',
    answer:
      'Es una prueba completa del proceso de guardado (respaldo, temporal, verificación) sobre una copia aislada del servidor. Nunca modifica el Excel original -- sirve para confirmar que la operación sería válida.',
  },
  {
    question: '¿Cómo interpreto la auditoría previa?',
    answer:
      'Muestra, antes de guardar nada, cuántos productos son nuevos/existentes/con errores, qué celdas cambiarían, y cómo quedarían AVANCE/VIGENTE/FT.WEB. Si hay errores bloqueantes, la operación no puede continuar.',
  },
  {
    question: '¿Cómo cierro sesión?',
    answer: 'Usa el botón "Cerrar sesión" en la esquina superior derecha, disponible en cualquier pantalla.',
  },
  {
    question: '¿Por qué ahora aparece un cuadro de confirmación en vez del aviso del navegador?',
    answer:
      'Las acciones que piden confirmar (revocar un dispositivo, liberar una captura, enviar algo a Copilot) usan un cuadro propio de la aplicación en vez del aviso genérico del navegador -- respeta el tema visual elegido y se puede cerrar con Escape, igual que antes.',
  },
  {
    question: '¿Cómo abro un resultado de búsqueda sin usar el mouse?',
    answer:
      'En "Buscar productos", con las flechas ↑/↓ elegís un resultado de la lista y con Enter lo abrís (el editor si sos administrador, la ficha de solo lectura si sos de calidad). Si hay un solo resultado, Enter lo abre directo.',
  },
  {
    question: '¿Por qué cambió el título de la pestaña del navegador?',
    answer:
      'Cada pantalla ahora pone su propio nombre en el título de la pestaña (por ejemplo "Buscar productos · GTG.BIDATA") -- útil para encontrarla rápido cuando hay varias pestañas abiertas, sobre todo la ficha técnica y fotos de fuentes, que muestran además el Modelo o el packing.',
  },
]

function Tarjetas({ pasos }: { pasos: Paso[] }) {
  return (
    <div className="stagger-in grid gap-3 sm:grid-cols-2">
      {pasos.map((p) => (
        <div key={p.titulo} className="card-surface flex gap-3">
          <span aria-hidden="true" className="help-icono">{p.icono}</span>
          <div>
            <h3 className="font-semibold">{p.titulo}</h3>
            <p className="mt-1 text-sm text-[var(--color-text-muted)]">{p.texto}</p>
          </div>
        </div>
      ))}
    </div>
  )
}

const coincide = (i: HelpItem, filtro: string) => `${i.question} ${i.answer}`.toLowerCase().includes(filtro)

function Preguntas({ titulo, items, filtro }: { titulo: string; items: HelpItem[]; filtro: string }) {
  const visibles = filtro ? items.filter((i) => coincide(i, filtro)) : items
  if (visibles.length === 0) return null
  return (
    <section className="section-enter space-y-3" aria-label={titulo}>
      <h2 className="text-lg font-semibold">{titulo}</h2>
      <div className="divide-y divide-[var(--color-border)] rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]">
        {visibles.map((item) => (
          <details key={item.question} className="faq-item p-4">
            <summary className="cursor-pointer font-medium">{item.question}</summary>
            <p className="mt-2 text-sm text-[var(--color-text-muted)]">{item.answer}</p>
          </details>
        ))}
      </div>
    </section>
  )
}

export function HelpPage() {
  useDocumentTitle('Ayuda')
  const { user } = useAuth()
  const esCalidad = user?.role === 'CONTROL_CALIDAD'
  const [texto, setTexto] = useState('')
  const filtro = texto.trim().toLowerCase()
  // El equipo de calidad solo ve lo suyo; el administrador ve además edición y administración.
  const hayResultados = ITEMS_CALIDAD.some((i) => coincide(i, filtro)) || (!esCalidad && ITEMS.some((i) => coincide(i, filtro)))

  return (
    <div className="page-shell space-y-5">
      <div>
        <h1 className="page-title">Ayuda</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          {esCalidad ? 'Tu guía rápida de control de calidad y las dudas más comunes.' : 'Guía rápida y preguntas frecuentes sobre cada pantalla.'}
        </p>
      </div>
      <input
        type="search" className="input-field w-full sm:max-w-sm" placeholder="Buscar en la ayuda…" aria-label="Buscar en la ayuda"
        value={texto} onChange={(e) => setTexto(e.target.value)}
      />
      {!filtro && (
        <section className="space-y-3" aria-label="Guía rápida de calidad">
          <h2 className="text-lg font-semibold">{esCalidad ? 'Tu trabajo en 6 pasos' : 'Equipo de calidad: guía rápida'}</h2>
          <Tarjetas pasos={PASOS_CALIDAD} />
        </section>
      )}
      <Preguntas titulo="Fotos, veredictos e informes" items={ITEMS_CALIDAD} filtro={filtro} />
      {!esCalidad && <Preguntas titulo="Edición de productos y administración" items={ITEMS} filtro={filtro} />}
      {filtro && !hayResultados && <p className="text-sm text-[var(--color-text-muted)]">No hay resultados para "{texto.trim()}".</p>}
      {!filtro && <MedirConexion />}
    </div>
  )
}
