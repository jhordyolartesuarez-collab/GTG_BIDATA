interface HelpItem {
  question: string
  answer: string
}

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

export function HelpPage() {
  return (
    <div className="page-shell space-y-4">
      <h1 className="page-title">Ayuda</h1>
      <p className="text-sm text-[var(--color-text-muted)]">Preguntas frecuentes sobre cada pantalla de la aplicación.</p>
      <div className="divide-y divide-[var(--color-border)] rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]">
        {ITEMS.map((item) => (
          <details key={item.question} className="p-4">
            <summary className="cursor-pointer font-medium">{item.question}</summary>
            <p className="mt-2 text-sm text-[var(--color-text-muted)]">{item.answer}</p>
          </details>
        ))}
      </div>
    </div>
  )
}
