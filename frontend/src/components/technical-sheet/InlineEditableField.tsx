// Control editable único para el modo "Editar en ficha" (sección 3 del
// encargo). Presentacional puro: nunca decide qué es editable ni valida
// nada -- solo confirma un valor de vuelta al llamador. Comete el valor en
// blur/Enter (no por cada tecla) para que cada edición sea UNA entrada de
// deshacer, igual que una celda de ProductExcelGrid (AG Grid tampoco comete
// por tecla). "Reflejar inmediatamente" (sección 3) se cumple en ese punto:
// en cuanto se termina de editar el campo, no en cada pulsación.
//
// Como una celda de Excel: siempre es un <textarea> que crece con el texto
// (nunca se corta lo escrito), el campo seleccionado queda marcado aunque el
// foco pase a otro lado, y su contenido completo se edita también en la
// "barra de edición" del panel lateral (portal a `CeldaActivaContext.barra`,
// así la barra usa el MISMO borrador del campo, sin copiar estado).
// Enter confirma y pasa al siguiente campo (Shift+Enter al anterior; en los
// de varias líneas, Ctrl+Enter); Esc descarta lo escrito.
import { useContext, useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { CeldaActivaContext } from './celdaActiva'
import './EditLayer.css'

function autoAltura(el: HTMLTextAreaElement | null) {
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${el.scrollHeight}px`
}

/** Siguiente/anterior campo editable de la misma ficha (orden del documento). */
function moverFoco(el: HTMLElement, delta: number) {
  const campos = Array.from(el.closest('.ts-sheet')?.querySelectorAll<HTMLElement>('.ts-editable-field') ?? [])
  const destino = campos[campos.indexOf(el) + delta]
  if (destino) destino.focus()
  else el.blur()
}

export function InlineEditableField({
  value,
  ariaLabel,
  className = '',
  multiline = false,
  dirty = false,
  original,
  onCommit,
  onRestore,
  placeholder,
}: {
  value: string
  ariaLabel: string
  className?: string
  multiline?: boolean
  dirty?: boolean
  /** Valor de la ficha ACTUAL, solo para mostrarlo en la barra de edición. */
  original?: string
  onCommit: (value: string) => void
  onRestore?: () => void
  placeholder?: string
}) {
  const [draft, setDraft] = useState(value)
  // El valor efectivo (PROPUESTA) puede cambiar por otra vía -- deshacer,
  // grilla, restaurar -- mientras este campo no tiene el foco: se
  // resincroniza AJUSTANDO ESTADO DURANTE EL RENDER (patrón oficial de React
  // para "reset state when a prop changes"), no con un efecto -- llamar
  // setState directamente en un efecto es el antipatrón que
  // react-hooks/set-state-in-effect señala en este repo (ver AuthContext.tsx).
  const [lastValue, setLastValue] = useState(value)
  if (value !== lastValue) {
    setLastValue(value)
    setDraft(value)
  }

  const inputId = useId()
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const celda = useContext(CeldaActivaContext)
  const seleccionado = celda?.seleccionId === inputId

  useEffect(() => autoAltura(textareaRef.current), [draft])

  function cambiar(v: string) {
    setDraft(multiline ? v : v.replace(/\r?\n/g, ' '))
  }

  function commit() {
    if (draft !== value) onCommit(draft)
  }

  // Con algo escrito, Esc lo descarta (como Excel) en vez de cerrar la vista
  // previa -- ver `data-escape-local` en useFocusTrap.
  const escapeLocal = draft !== value ? '' : undefined

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Escape' && draft !== value) {
      setDraft(value)
      return
    }
    if (e.key !== 'Enter') return
    if (multiline && !(e.ctrlKey || e.metaKey)) return // Enter = salto de línea
    e.preventDefault()
    moverFoco(e.currentTarget, e.shiftKey ? -1 : 1)
  }

  const sharedClassName = [
    'ts-editable-field',
    dirty ? 'ts-editable-field--dirty' : '',
    seleccionado ? 'ts-editable-field--selected' : '',
    className,
  ]
    .filter(Boolean)
    .join(' ')

  return (
    <span className="ts-editable-wrap">
      <textarea
        id={inputId}
        ref={textareaRef}
        aria-label={ariaLabel}
        value={draft}
        placeholder={placeholder}
        onChange={(e) => cambiar(e.target.value)}
        onFocus={() => celda?.seleccionar(inputId)}
        onBlur={commit}
        onKeyDown={onKeyDown}
        data-escape-local={escapeLocal}
        rows={1}
        className={sharedClassName}
      />
      {dirty && onRestore && (
        <button
          type="button"
          className="ts-editable-restore"
          onClick={onRestore}
          aria-label={`Restaurar "${ariaLabel}" a su valor actual`}
          title="Restaurar al valor de la ficha ACTUAL"
        >
          ↺
        </button>
      )}
      {seleccionado &&
        celda.barra &&
        createPortal(
          <div className="space-y-2">
            <div className="flex items-baseline justify-between gap-2">
              <span className="truncate rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-0.5 text-xs font-semibold">
                {ariaLabel}
              </span>
              <span className="shrink-0 text-[11px] text-[var(--color-text-muted)]">{draft.length} caracteres</span>
            </div>
            <textarea
              aria-label="Barra de edición"
              value={draft}
              onChange={(e) => cambiar(e.target.value)}
              onBlur={commit}
              onKeyDown={(e) => {
                if (e.key === 'Escape' && draft !== value) setDraft(value)
                else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                  e.preventDefault()
                  commit()
                  textareaRef.current?.focus()
                }
              }}
              data-escape-local={escapeLocal}
              rows={6}
              className="input-field min-h-[8rem] w-full resize-y text-sm"
            />
            {dirty && original !== undefined && (
              <p className="text-[11px] text-[var(--color-text-muted)]">
                <span className="font-semibold">Valor actual:</span> {original || '(vacío)'}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-secondary text-xs" onClick={() => textareaRef.current?.focus()}>
                Ir al campo
              </button>
              {dirty && onRestore && (
                <button type="button" className="btn-secondary text-xs" onClick={onRestore}>
                  Restaurar
                </button>
              )}
            </div>
          </div>,
          celda.barra,
        )}
    </span>
  )
}
