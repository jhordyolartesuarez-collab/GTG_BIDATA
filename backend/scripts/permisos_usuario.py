"""Lista, otorga o revoca permisos funcionales de un usuario EXISTENTE
(Fase 3, 2026-10-06; ver `app/services/permisos_service.py`). No cambia el
rol ni la contraseña. Catálogo cerrado: un nombre desconocido se rechaza.

Uso (desde la raíz del proyecto):
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\permisos_usuario.py EVENTURA
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\permisos_usuario.py EVENTURA --otorgar AUTORIDAD_CASOS
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\permisos_usuario.py EVENTURA --revocar AUTORIDAD_CASOS
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.services import auth_service, history_db, permisos_service  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("username")
    accion = parser.add_mutually_exclusive_group()
    accion.add_argument("--otorgar", choices=sorted(permisos_service.PERMISOS))
    accion.add_argument("--revocar", choices=sorted(permisos_service.PERMISOS))
    args = parser.parse_args()

    try:
        with history_db.session(get_settings().META_DB_PATH) as conn:
            fila = auth_service.get_user(conn, args.username)
            if fila is None:
                raise permisos_service.PermisoError(f"El usuario '{args.username}' no existe.")
            username = fila["username"]  # el nombre tal cual está en la base
            if args.otorgar:
                nuevo = permisos_service.otorgar(conn, username, args.otorgar, por="permisos_usuario.py")
                print(f"{args.otorgar}: {'otorgado' if nuevo else 'ya lo tenía'}.")
            elif args.revocar:
                quitado = permisos_service.revocar(conn, username, args.revocar)
                print(f"{args.revocar}: {'revocado' if quitado else 'no lo tenía'}.")
            actuales = permisos_service.de_usuario(conn, username)
    except permisos_service.PermisoError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
    print(f"Permisos funcionales de {username}: {', '.join(actuales) if actuales else '(ninguno)'}")


if __name__ == "__main__":
    main()
