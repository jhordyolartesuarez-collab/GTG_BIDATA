"""Gestión segura del administrador de BD_MEJORADA (Etapas 6-7).

La contraseña NUNCA se pasa por argumento de línea de comandos (quedaría en
el historial de la shell y en la lista de procesos) -- siempre se pide de
forma oculta con `getpass`. Este script no contiene, ni recibe por variable
de entorno, ninguna contraseña real: es un flujo interactivo local. Nunca
imprime, registra ni guarda un hash o una contraseña.

Comandos:
    create           Crea un administrador nuevo. Falla si el usuario ya existe.
    reset-password   Cambia la contraseña de un administrador existente.
    deactivate       Desactiva un administrador (no podrá iniciar sesión).
    activate         Reactiva un administrador desactivado.
    status           Muestra usuario/rol/activo/creado/último acceso -- NUNCA el hash.

Uso (desde la raíz del proyecto, con el entorno virtual del backend):

    backend\\.venv\\Scripts\\python.exe scripts\\create_admin.py create --username admin
    backend\\.venv\\Scripts\\python.exe scripts\\create_admin.py status --username admin
    backend\\.venv\\Scripts\\python.exe scripts\\create_admin.py reset-password --username admin
    backend\\.venv\\Scripts\\python.exe scripts\\create_admin.py deactivate --username admin
    backend\\.venv\\Scripts\\python.exe scripts\\create_admin.py activate --username admin

Si no se indica --username, se usa ADMIN_USERNAME del .env.
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.config import Settings, get_settings  # noqa: E402
from app.services import auth_service, history_db, supabase_lectura  # noqa: E402


def _read_new_password() -> str:
    password = getpass.getpass("Contraseña nueva: ")
    if len(password) < 8:
        print("La contraseña debe tener al menos 8 caracteres.", file=sys.stderr)
        raise SystemExit(1)
    confirm = getpass.getpass("Confírmala: ")
    if password != confirm:
        print("Las contraseñas no coinciden.", file=sys.stderr)
        raise SystemExit(1)
    return password


def cmd_create(settings: Settings, username: str) -> int:
    with history_db.session(settings.META_DB_PATH) as conn:
        if auth_service.get_user(conn, username) is not None:
            print(
                f"El usuario '{username}' ya existe. Usa 'reset-password' si quieres cambiar su contraseña.",
                file=sys.stderr,
            )
            return 1
        password = _read_new_password()
        auth_service.create_user(conn, username=username, password=password, role="ADMINISTRADOR")
    print(f"Usuario administrador '{username}' creado. La contraseña no se muestra ni se registra en ningún log.")
    return 0


def cmd_reset_password(settings: Settings, username: str) -> int:
    with history_db.session(settings.META_DB_PATH) as conn:
        if auth_service.get_user(conn, username) is None:
            print(f"El usuario '{username}' no existe. Usa 'create' para crearlo.", file=sys.stderr)
            return 1
        password = _read_new_password()
        auth_service.set_password(conn, username, password)
    print(f"Contraseña de '{username}' actualizada. La contraseña no se muestra ni se registra en ningún log.")
    _revocar_lectura_web(settings, username)
    return 0


def _revocar_lectura_web(settings: Settings, username: str) -> None:
    # La cuenta espejo se vuelve a crear en su proximo inicio de sesion (app/services/supabase_lectura.py).
    if not supabase_lectura.revocar_si_activo(settings, username):
        print(f"AVISO: no se pudo quitar la lectura web de '{username}' en Supabase. Reintentar.", file=sys.stderr)


def cmd_set_active(settings: Settings, username: str, active: bool) -> int:
    with history_db.session(settings.META_DB_PATH) as conn:
        try:
            auth_service.set_active(conn, username, active)
        except auth_service.AuthError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    print(f"Usuario '{username}' {'activado' if active else 'desactivado'}.")
    if not active:
        _revocar_lectura_web(settings, username)
    return 0


def cmd_status(settings: Settings, username: str) -> int:
    with history_db.session(settings.META_DB_PATH) as conn:
        row = auth_service.get_user(conn, username)
    if row is None:
        print(f"No existe ningún administrador con el usuario '{username}'.")
        print("Créalo con: backend\\.venv\\Scripts\\python.exe scripts\\create_admin.py create --username <usuario>")
        return 1
    # Nunca se imprime password_hash ni password_salt, aunque estén en la fila.
    print(f"Usuario: {row['username']}")
    print(f"Rol: {row['role']}")
    print(f"Activo: {'SÍ' if row['active'] else 'NO'}")
    print(f"Creado: {row['created_at']}")
    print(f"Último acceso: {row['last_login_at'] or '(nunca)'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Gestión del administrador de BD_MEJORADA. La contraseña siempre se pide de forma "
        "oculta en esta misma terminal -- nunca por argumento, nunca dentro de un chat o script automatizado."
    )
    sub = parser.add_subparsers(dest="comando", required=True)
    for nombre, ayuda in (
        ("create", "Crea un administrador nuevo (falla si ya existe)."),
        ("reset-password", "Cambia la contraseña de un administrador existente."),
        ("deactivate", "Desactiva un administrador (no podrá iniciar sesión)."),
        ("activate", "Reactiva un administrador desactivado."),
        ("status", "Muestra el estado del administrador (nunca el hash de la contraseña)."),
    ):
        p = sub.add_parser(nombre, help=ayuda)
        p.add_argument("--username", default=None, help="Por defecto: ADMIN_USERNAME del .env.")

    args = parser.parse_args()
    settings = get_settings()
    username = args.username or settings.ADMIN_USERNAME
    if not username:
        print("Debes indicar --username o configurar ADMIN_USERNAME en .env.", file=sys.stderr)
        return 1

    if args.comando == "create":
        return cmd_create(settings, username)
    if args.comando == "reset-password":
        return cmd_reset_password(settings, username)
    if args.comando == "deactivate":
        return cmd_set_active(settings, username, False)
    if args.comando == "activate":
        return cmd_set_active(settings, username, True)
    if args.comando == "status":
        return cmd_status(settings, username)
    return 1  # pragma: no cover -- argparse ya restringe `comando` a los subcomandos declarados


if __name__ == "__main__":
    raise SystemExit(main())
