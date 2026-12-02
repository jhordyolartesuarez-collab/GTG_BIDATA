import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/misAvisos'

/** La foto de una persona o sus iniciales. Decorativo: el nombre siempre va al lado. */
export function Avatar({ usuario, className = 'h-8 w-8 text-xs' }: { usuario: string; className?: string }) {
  const { data } = useQuery({
    queryKey: ['mis-avisos', 'fotos'], queryFn: ({ signal }) => api.fotos(signal), staleTime: 300_000, retry: false,
  })
  const foto = data?.fotos[usuario]
  const base = `${className} shrink-0 rounded-full`
  return foto
    ? <img src={api.urlFoto(foto)} alt="" className={`${base} object-cover`} />
    : <span aria-hidden="true" className={`${base} flex items-center justify-center bg-[var(--color-info-bg)] font-semibold uppercase`}>{usuario.slice(0, 2)}</span>
}
