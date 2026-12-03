import { useContador } from '../../hooks/useContador'

/** Una cifra que sube hasta su valor. */
export function Numero({ n }: { n: number }) {
  return <>{useContador(n).toLocaleString('es')}</>
}
