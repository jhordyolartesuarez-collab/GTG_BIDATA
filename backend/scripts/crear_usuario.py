"""Crea un usuario nuevo en la base auxiliar (tabla `users`, Etapa 6 -- ver
docs/AUTHENTICATION.md). Rol por defecto ADMINISTRADOR; `--rol CONTROL_CALIDAD`
crea un usuario del equipo de calidad (ver `backend/app/api/deps.py`,
`require_calidad_o_admin`): solo puede adjuntar fotos-fuentes y revisar
fichas en modo lectura, nunca guardar en producción ni administrar nada.

Contraseña: por defecto se pide por `getpass` (nunca como argumento ni en
texto plano en ningún log), mínimo 8 caracteres. Con `--temporal` (Fase 3,
2026-10-06) no se pide: se genera una contraseña temporal segura, se muestra
UNA sola vez en esta consola, y el sistema obliga a cambiarla en el primer
ingreso (el backend rechaza todo lo demás hasta entonces). Se guarda siempre
como hash scrypt con sal, nunca en texto plano.

`--permiso` (repetible) otorga permisos funcionales del catálogo cerrado de
`permisos_service.PERMISOS` (p. ej. AUTORIDAD_CASOS), en la MISMA operación:
o queda todo creado, o nada.

Nunca duplica: si el usuario ya existe (sin distinguir mayúsculas), termina
con error y no cambia nada.

AVISO: ningún rol (ADMINISTRADOR ni CONTROL_CALIDAD) alcanza para administrar
dispositivos (`/administracion/dispositivos`) -- eso sigue reservado, a
propósito, solo a `history_db.ADMIN_USERNAME` ("JOLARTE") desde su
dispositivo principal (`device_service.puede_administrar_dispositivos`). Un
usuario nuevo tampoco entra sin un dispositivo aprobado por ese principal.

Uso:
    python backend/scripts/crear_usuario.py NUEVO_USUARIO [--rol ADMINISTRADOR|CONTROL_CALIDAD|SOLICITANTE|MARKETING|GARANTIAS]
    python backend/scripts/crear_usuario.py EVENTURA --rol CONTROL_CALIDAD --temporal --permiso AUTORIDAD_CASOS
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path
from typing import Iterable, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import Settings, get_settings  # noqa: E402
from app.services import auth_service, history_db, permisos_service  # noqa: E402
from app.services.auth_service import AuthError  # noqa: E402

#: SOLICITANTE (2026-10-22): técnicos y otras áreas, solo almacén de repuestos.
#: MARKETING (2026-11-24): solo ve los packings de Control Packing UL.
#: GARANTIAS (2026-11-27): ve los packings como MARKETING y pide repuestos como SOLICITANTE.
ROLES = ("ADMINISTRADOR", "CONTROL_CALIDAD", "SOLICITANTE", "MARKETING", "GARANTIAS")
MIN_LARGO = 8  # mismo mínimo que ChangePasswordRequest.new_password


def crear(
    settings: Settings, username: str, rol: str, *, password: Optional[str] = None,
    temporal: bool = False, permisos: Iterable[str] = (),
) -> Optional[str]:
    """Crea el usuario y otorga sus permisos en UNA transacción. Devuelve la
    contraseña temporal generada (solo con `temporal`), o None. Lanza
    AuthError / PermisoError sin dejar nada a medias."""
    if rol not in ROLES:
        raise AuthError(f"Rol desconocido '{rol}'. Válidos: {', '.join(ROLES)}.")
    if temporal:
        password = auth_service.generar_password_temporal()
    elif password is None or len(password) < MIN_LARGO:
        raise AuthError(f"La contraseña necesita al menos {MIN_LARGO} caracteres.")
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(
            conn, username=username, password=password, role=rol, debe_cambiar_password=temporal,
        )
        for permiso in permisos:
            permisos_service.otorgar(conn, username, permiso, por="crear_usuario.py")
    return password if temporal else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("username")
    parser.add_argument("--rol", choices=ROLES, default="ADMINISTRADOR")
    parser.add_argument("--temporal", action="store_true",
                        help="Genera una contraseña temporal segura y obliga a cambiarla en el primer ingreso.")
    parser.add_argument("--permiso", action="append", default=[], choices=sorted(permisos_service.PERMISOS),
                        help="Permiso funcional a otorgar (repetible).")
    args = parser.parse_args()

    password = None
    if not args.temporal:
        password = getpass.getpass("Contraseña nueva: ")
        if password != getpass.getpass("Repite la contraseña: "):
            print("Las contraseñas no coinciden.", file=sys.stderr)
            raise SystemExit(1)

    try:
        temporal = crear(get_settings(), args.username, args.rol, password=password,
                         temporal=args.temporal, permisos=args.permiso)
    except (AuthError, permisos_service.PermisoError) as exc:
        print(f"Error: {exc} No se creó ni se cambió nada.", file=sys.stderr)
        raise SystemExit(1)

    print(f"Usuario '{args.username}' creado con rol {args.rol}.")
    if args.permiso:
        print(f"Permisos funcionales: {', '.join(args.permiso)}.")
    if temporal:
        print()
        print("Contraseña TEMPORAL (se muestra UNA sola vez; anótala y entrégala en persona):")
        print(f"    {temporal}")
        print()
        print("En su primer ingreso el sistema le pedirá cambiarla antes de dejarle hacer cualquier otra cosa.")
    print("Recuerda: su dispositivo debe aprobarse desde el celular principal (Administración > Dispositivos).")


if __name__ == "__main__":
    main()
