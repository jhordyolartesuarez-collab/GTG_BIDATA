"""Crea un usuario nuevo en la base auxiliar (tabla `users`, Etapa 6 -- ver
docs/AUTHENTICATION.md). Rol por defecto ADMINISTRADOR; `--rol CONTROL_CALIDAD`
crea un usuario del equipo de calidad (ver `backend/app/api/deps.py`,
`require_calidad_o_admin`): solo puede adjuntar fotos-fuentes y revisar
fichas en modo lectura, nunca guardar en producción ni administrar nada.

La contraseña se pide por `getpass` (nunca como argumento ni en texto plano
en ningún log).

AVISO: ningún rol (ADMINISTRADOR ni CONTROL_CALIDAD) alcanza para administrar
dispositivos (`/administracion/dispositivos`) -- eso sigue reservado, a
propósito, solo a `history_db.ADMIN_USERNAME` ("JOLARTE") desde su
dispositivo principal (`device_service.puede_administrar_dispositivos`). Un
usuario nuevo tampoco entra sin un dispositivo aprobado por ese principal.

Uso:
    python backend/scripts/crear_usuario.py NUEVO_USUARIO [--rol ADMINISTRADOR|CONTROL_CALIDAD]
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.services import auth_service, history_db  # noqa: E402
from app.services.auth_service import AuthError  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    parser.add_argument("--rol", choices=["ADMINISTRADOR", "CONTROL_CALIDAD"], default="ADMINISTRADOR")
    args = parser.parse_args()

    password = getpass.getpass("Contraseña nueva: ")
    confirmacion = getpass.getpass("Repite la contraseña: ")
    if password != confirmacion:
        print("Las contraseñas no coinciden.", file=sys.stderr)
        raise SystemExit(1)

    settings = get_settings()
    with history_db.session(settings.META_DB_PATH) as conn:
        try:
            auth_service.create_user(conn, username=args.username, password=password, role=args.rol)
        except AuthError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            raise SystemExit(1)

    print(f"Usuario '{args.username}' creado con rol {args.rol}.")


if __name__ == "__main__":
    main()
