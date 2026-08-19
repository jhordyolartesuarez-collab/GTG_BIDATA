"""Procedimiento LOCAL de alta y recuperación del dispositivo administrador
principal de GTG.BIDATA.

Cuándo se usa
-------------
1. ALTA INICIAL: no hay ningún dispositivo principal todavía (es el arranque
   del sistema: sin principal nadie puede aprobar dispositivos).
2. RECUPERACIÓN: se perdió el celular, se cambió, se revocó por error, o sus
   credenciales locales se dañaron.

Cómo funciona
-------------
Genera un CÓDIGO DE UN SOLO USO de alta entropía y vigencia corta. El código
se teclea en el celular nuevo, en la pantalla de recuperación de GTG.BIDATA,
junto con el usuario y la contraseña. Ninguno de los dos basta por separado.

Al canjearse:
  - el celular queda como administrador principal,
  - el principal ANTERIOR queda REVOCADO (no hace falta tenerlo a mano),
  - ambos hechos quedan en la auditoría (`device_events`).

Garantías
---------
- Solo se ejecuta en el equipo local: escribe directamente en la base SQLite
  del proyecto. No existe ninguna ruta pública ni endpoint que genere códigos.
- No hay ningún secreto en el código: el código se genera al azar en cada
  ejecución y solo se guarda su hash.
- Requiere poder leer/escribir la base auxiliar, es decir, privilegios sobre
  el equipo donde vive GTG.BIDATA.
- Genera UN código vigente a la vez: crear uno nuevo invalida el anterior.

Uso
---
    python scripts/recuperar_dispositivo_principal.py                # usuario por defecto
    python scripts/recuperar_dispositivo_principal.py --usuario JOLARTE
    python scripts/recuperar_dispositivo_principal.py --estado       # solo consultar
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.services import device_service, history_db  # noqa: E402


def _mostrar_estado(conn) -> None:
    filas = device_service.listar(conn)
    if not filas:
        print("No hay ningún dispositivo registrado todavía.")
        return
    print(f"{'ESTADO':<12} {'PRINCIPAL':<10} {'NOMBRE':<28} {'VENCE':<28} DEVICE_ID")
    print("-" * 110)
    for f in filas:
        print(f"{f['estado']:<12} {'SI' if f['es_principal'] else 'no':<10} "
              f"{(f['nombre'] or '-'):<28} {(f['expira_at'] or '-'):<28} {f['device_id']}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Alta/recuperación del dispositivo administrador principal.")
    parser.add_argument("--usuario", default=None, help="Por defecto: ADMIN_USERNAME del .env.")
    parser.add_argument("--estado", action="store_true", help="Solo mostrar los dispositivos, sin generar código.")
    args = parser.parse_args()

    settings = get_settings()
    usuario = args.usuario or settings.ADMIN_USERNAME

    with history_db.session(settings.META_DB_PATH) as conn:
        if args.estado:
            _mostrar_estado(conn)
            return 0

        from app.services import auth_service

        if auth_service.get_user(conn, usuario) is None:
            print(f"ERROR: el usuario '{usuario}' no existe en la base.", file=sys.stderr)
            print("Créalo primero con: python scripts/create_admin.py --username " + usuario, file=sys.stderr)
            return 1

        principal = device_service.hay_principal(conn)
        codigo = device_service.crear_codigo_recuperacion(conn, username=usuario, settings=settings)

    print()
    print("=" * 68)
    print("  CÓDIGO DE RECUPERACIÓN DEL DISPOSITIVO PRINCIPAL")
    print("=" * 68)
    print()
    print(f"        {codigo}")
    print()
    print(f"  Usuario  : {usuario}")
    print(f"  Vigencia : {settings.DEVICE_RECOVERY_CODE_MINUTES} minutos")
    print(f"  Uso      : una sola vez")
    if principal:
        print()
        print("  AVISO: ya existe un dispositivo principal. Al canjear este")
        print("         código, ESE dispositivo quedará REVOCADO.")
    else:
        print()
        print("  Es el primer dispositivo principal (alta inicial del sistema).")
    print()
    print("  Pasos en el celular:")
    print("    1. Abre GTG.BIDATA e intenta iniciar sesión (quedará pendiente).")
    print("    2. Entra en 'Registrar este dispositivo como principal'.")
    print("    3. Escribe usuario, contraseña y este código.")
    print()
    print("  No compartas este código por ningún medio inseguro.")
    print("  Si se genera otro código, este deja de servir.")
    print("=" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
