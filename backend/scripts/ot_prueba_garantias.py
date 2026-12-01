"""OT de prueba en Garantías desde la consola (2026-12-01, docs/OT_GARANTIAS.md).

Sirve para probar `garantias_ot_service.crear_ot` contra Garantías real ANTES de ponerlo en la web:
una sola OT, con el usuario de Garantías de quien corre el script, que después se anula allá.

Sin `--enviar` es un ENSAYO: valida los datos, arma el collage (lo deja en un archivo temporal para
mirarlo) y muestra lo que se mandaría. No se conecta a Garantías.

Con `--enviar` pide tu usuario y contraseña de Garantías (getpass, nunca como argumento ni en un log)
y la palabra exacta CONFIRMAR. Crea UNA OT real y nunca reintenta: si algo falla después de crearla,
muestra su número igual (no la vuelvas a crear: complétala o anúlala en Garantías).

Uso:
    python backend/scripts/ot_prueba_garantias.py --packing 2026-86 --empresa SF --codigo 31876 --cantidad 1 \
        --problema "PRUEBA GTG, anular" --foto a.jpg --foto b.jpg --video v.mp4 [--enviar --url http://.../garantias]
"""
from __future__ import annotations

import argparse
import getpass
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import garantias_ot_service as ot  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--packing", required=True, help="como lo muestra GTG: 2026-86")
    p.add_argument("--empresa", required=True, choices=["SF", "IE"], help="EMP del packing en importaciones")
    p.add_argument("--codigo", required=True, help="el SKU de Garantías")
    p.add_argument("--cantidad", required=True, type=int)
    p.add_argument("--problema", required=True)
    p.add_argument("--foto", action="append", default=[], type=Path)
    p.add_argument("--video", action="append", default=[], type=Path)
    p.add_argument("--enviar", action="store_true", help="crea la OT de verdad (si no, solo ensayo)")
    p.add_argument("--url", help="dirección de Garantías, obligatoria con --enviar (la de GARANTIAS_URL)")
    a = p.parse_args(argv)

    faltan = [str(f) for f in a.foto + a.video if not f.is_file()]
    if faltan:
        print("No existe el archivo: " + ", ".join(faltan) + "\nCambia las rutas de ejemplo por las de tus fotos y videos.")
        return 1
    datos = ot.DatosOT(packing=a.packing, empresa=a.empresa, codigo=a.codigo, cantidad=a.cantidad, problema=a.problema, fecha=date.today())
    fotos = [f.read_bytes() for f in a.foto]
    videos = [(v.name, v.read_bytes()) for v in a.video]
    try:
        parametros = ot.parametros_ot(datos, "<contacto que elija Garantías>", len(videos))
        collage = ot.collage(fotos) if fotos else None
    except ot.OTError as exc:
        print(f"No se puede: {exc}")
        return 1

    print("Se mandaría a nuevo-OrdenTrabajo.php:")
    for k, v in parametros.items():
        print(f"  {k:10} = {v}")
    if collage:
        ruta = Path(tempfile.gettempdir()) / "ot_prueba_collage.jpg"
        ruta.write_bytes(collage)
        print(f"Collage de {len(fotos)} fotos: {len(collage) / 1024:.0f} KB -> {ruta}")
    for nombre, contenido in videos:
        print(f"Video {nombre}: {len(contenido) / 1048576:.1f} MB")
    if not a.enviar:
        print("\nENSAYO: no se tocó Garantías. Agrega --enviar para crear la OT de verdad.")
        return 0

    base = a.url
    if not base:
        print("Falta la dirección de Garantías: agrega --url http://.../garantias")
        return 1
    usuario = input("\nTu usuario de Garantías: ").strip()
    clave = getpass.getpass("Tu contraseña de Garantías (no se muestra): ")
    if input("Esto crea UNA OT real en Garantías. Escribe CONFIRMAR para seguir: ").strip() != "CONFIRMAR":
        print("Cancelado: no se creó nada.")
        return 1
    try:
        r = ot.crear_ot(base, usuario, clave, datos, fotos=fotos, videos=videos)
    except ot.OTError as exc:
        print(f"No se creó ninguna OT: {exc}")
        return 1
    print(f"\nOT{r.ot} creada en Garantías ({r.producto.get('descripcion')}).")
    if r.collage_subido is not None:
        print(f"Collage en Imagen Antes 1: {'sí' if r.collage_subido else 'NO'}")
    print(f"Videos enviados: {r.videos_enviados} (revísalos en la OT: Garantías no confirma los videos)")
    for aviso in r.avisos:
        print(f"AVISO: {aviso}")
    print("No vuelvas a correr --enviar para esta prueba: complétala o anúlala en Garantías.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
