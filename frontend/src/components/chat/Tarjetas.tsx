// Un repuesto o un modelo dentro de un mensaje: cómo se ve y cómo se elige.
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import * as api from '../../api/misAvisos'
import type { Tarjeta } from '../../api/misAvisos'
import { FotoRepuesto } from '../../features/almacen/Piezas'
import { useAuth } from '../../features/auth/AuthContext'
import { useDebouncedValue } from '../../utils/useDebouncedValue'
import { ErrorBanner, LoadingBlock } from '../feedback/StateViews'
import { HojaChat } from './HojaChat'
import { IconoChat } from './IconoChat'
import { veAlmacen, veProductos } from './tema'

function Datos({ tarjeta }: { tarjeta: Tarjeta }) {
  return <span className="chat-tarjeta-datos"><b>{tarjeta.titulo}</b><small>{tarjeta.detalle}</small></span>
}

export function TarjetaMensaje({ tarjeta, onQuitar }: {
  tarjeta: Tarjeta
  /** En la caja, antes de mandarla. */
  onQuitar?: () => void
}) {
  const { user } = useAuth()
  const esRepuesto = tarjeta.tipo === 'repuesto'
  const a = esRepuesto ? `/almacen?${new URLSearchParams({ q: tarjeta.clave })}` : `/ficha?${new URLSearchParams({ modelo: tarjeta.clave })}`
  return (
    <div className="chat-tarjeta">
      <FotoRepuesto foto_sku={tarjeta.foto_sku} foto_modelo={tarjeta.foto_modelo} tam={52} alt={tarjeta.titulo} />
      <div className="min-w-0 flex-1">
        <Datos tarjeta={tarjeta} />
        {!onQuitar && (esRepuesto ? veAlmacen : veProductos)(user?.role) && <Link to={a}>{esRepuesto ? 'Ver en el almacén' : 'Ver ficha'}</Link>}
      </div>
      {onQuitar && <button type="button" className="chat-boton" aria-label={`Quitar ${tarjeta.titulo}`} onClick={onQuitar}><IconoChat nombre="cerrar" /></button>}
    </div>
  )
}

export function ElegirTarjeta({ tipo, onElegir, onCerrar }: {
  tipo: Tarjeta['tipo']; onElegir: (t: Tarjeta) => void; onCerrar: () => void
}) {
  const [buscar, setBuscar] = useState('')
  const q = useDebouncedValue(buscar.trim(), 300)
  const listo = q.length >= 2
  const query = useQuery({
    queryKey: ['mis-avisos', 'tarjetas', tipo, q], queryFn: ({ signal }) => api.buscarTarjetas(tipo, q, signal), enabled: listo, retry: false,
  })
  const que = tipo === 'repuesto' ? 'un repuesto' : 'un modelo'
  return (
    <HojaChat titulo={`Mandar ${que}`} alta onCerrar={onCerrar}>
      <input type="search" className="chat-hoja-buscar" aria-label={`Buscar ${que}`} placeholder="Código o nombre" value={buscar}
        onChange={(e) => setBuscar(e.target.value)} />
      {query.error && <ErrorBanner error={query.error} />}
      {listo && query.isLoading && <LoadingBlock />}
      {!listo && <p className="chat-vacio">Escribe al menos 2 letras o números.</p>}
      {query.data?.tarjetas.length === 0 && <p className="chat-vacio">No hay nada con «{q}».</p>}
      <ul className="chat-elegir">
        {query.data?.tarjetas.map((t) => (
          <li key={t.clave}>
            <FotoRepuesto foto_sku={t.foto_sku} foto_modelo={t.foto_modelo} tam={48} alt={t.titulo} />
            <Datos tarjeta={t} />
            <button type="button" className="chat-mandar" aria-label={`Elegir ${t.titulo}`} onClick={() => { onElegir(t); onCerrar() }}>Elegir</button>
          </li>
        ))}
      </ul>
    </HojaChat>
  )
}
