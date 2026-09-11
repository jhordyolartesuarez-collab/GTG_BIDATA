import { useLocation, useNavigate } from 'react-router-dom'

/** "Volver" con el historial del navegador, nunca un parámetro `?volver=`
 * (sin superficie de open-redirect). Si esta es la primera entrada de la
 * pestaña (`location.key === 'default'`, React Router 7) no hay a dónde
 * retroceder, así que navega al fallback en su lugar. */
export function useVolver(fallback = '/buscar') {
  const navigate = useNavigate()
  const location = useLocation()
  return () => {
    if (location.key === 'default') navigate(fallback)
    else navigate(-1)
  }
}
