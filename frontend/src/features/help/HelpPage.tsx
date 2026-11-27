import { useState } from 'react'
import { useAuth } from '../auth/AuthContext'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { MedirConexion } from './MedirConexion'
import { ITEMS, ITEMS_CALIDAD, PASOS_CALIDAD, type HelpItem, type Paso } from './ayudaContenido'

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
