"""Genera el código de un solo uso para consagrar un dispositivo nuevo como
ADMINISTRADOR PRINCIPAL (ver `device_service.consagrar_principal_con_codigo`
y docs/DEVICE_AUTHORIZATION.md).

Es también el alta del PRIMER celular principal: sin uno, nadie puede
aprobar dispositivos. Por diseño solo puede correrse en el equipo local (con
acceso al archivo de la base auxiliar) -- nunca hay una ruta remota que
genere este código, para que registrar un principal nuevo exija acceso
físico al servidor.

Uso:
    python backend/scripts/recuperar_dispositivo_principal.py USUARIO

Con el código impreso, en el dispositivo NUEVO: intenta iniciar sesión con
usuario+contraseña normales (va a mostrar "dispositivo no autorizado" con un
panel de recuperación), pega el código ahí. Caduca en
`DEVICE_RECOVERY_CODE_MINUTES` minutos -- si se vence, corre este script de
nuevo.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.services import device_service, history_db  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username", help="Usuario administrador existente (p. ej. JOLARTE)")
    args = parser.parse_args()

    settings = get_settings()
    with history_db.session(settings.META_DB_PATH) as conn:
        codigo = device_service.crear_codigo_recuperacion(conn, username=args.username, settings=settings)

    print(f"Código de recuperación: {codigo}")
    print(f"Vence en {settings.DEVICE_RECOVERY_CODE_MINUTES} minutos. Úsalo una sola vez, en el dispositivo nuevo.")


if __name__ == "__main__":
    main()
