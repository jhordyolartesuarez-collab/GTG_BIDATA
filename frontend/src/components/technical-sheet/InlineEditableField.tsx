// Control editable único para el modo "Editar en ficha" (sección 3 del
// encargo). Presentacional puro: nunca decide qué es editable ni valida
// nada -- solo confirma un valor de vuelta al llamador. Comete el valor en
// blur/Enter (no por cada tecla) para que cada edición sea UNA entrada de
// deshacer, igual que una celda de ProductExcelGrid (AG Grid tampoco comete
// por tecla). "Reflejar inmediatamente" (sección 3) se cumple en ese punto:
// en cuanto se termina de editar el campo, no en cada pulsación.
import { useEffect, useId, useRef, useState } from 'react'
import './EditLayer.css'

export function InlineEditableField({
  value,
  ariaLabel,
  className = '',
  multiline = false,
  dirty = false,
  onCommit,
  onRestore,
  placeholder,
}: {
  value: string
  ariaLabel: string
  className?: string
  multiline?: boolean
  dirty?: boolean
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

  useEffect(() => {
    if (!multiline || !textareaRef.current) return
    textareaRef.current.style.height = 'auto'
    textareaRef.current.style.height = `${textareaRef.current.scrollHeight}px`
  }, [draft, multiline])

  function commit() {
    if (draft !== value) onCommit(draft)
  }

  const sharedClassName = `ts-editable-field ${dirty ? 'ts-editable-field--dirty' : ''} ${className}`.trim()

  return (
    <span className="ts-editable-wrap">
      {multiline ? (
        <textarea
          id={inputId}
          ref={textareaRef}
          aria-label={ariaLabel}
          value={draft}
          placeholder={placeholder}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={commit}
          rows={1}
          className={sharedClassName}
        />
      ) : (
        <input
          id={inputId}
          aria-label={ariaLabel}
          value={draft}
          placeholder={placeholder}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              ;(e.target as HTMLInputElement).blur()
            }
          }}
          className={sharedClassName}
        />
      )}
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
    </span>
  )
}
