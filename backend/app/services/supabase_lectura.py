"""Cuentas de SOLO LECTURA en Supabase Auth (etapa 1 de docs/PLAN_BUZON_SUPABASE.md).

Con la PC apagada, la app (Netlify) lee la copia de productos directo de Supabase. Para no abrir esos datos a
cualquiera con la clave publica, cada usuario que inicia sesion en la PC (credenciales + dispositivo aprobado y
sin contrasena temporal) queda con una cuenta espejo en Supabase Auth con la MISMA contrasena y la marca
`app_metadata.gtg_lector`, que solo el service_role puede escribir y que exige la politica RLS (migracion 0003).
Desactivar o resetear un usuario borra su cuenta espejo. Mejor esfuerzo y en segundo plano: un fallo aqui
NUNCA afecta el inicio de sesion. Apagado por defecto (SUPABASE_LECTURA_WEB=false).
"""
from __future__ import annotations

import threading

import httpx

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger()


def correo(username: str) -> str:
    """Debe coincidir con `correoLectura` de frontend/src/api/supabaseLectura.ts. Dominio `.invalid` (RFC 2606):
    ningun correo de recuperacion de contrasena puede llegar a un buzon ajeno."""
    return f"{username.strip().lower()}@gtg-bidata.invalid"


def _cliente(settings: Settings) -> httpx.Client:
    llave = settings.SUPABASE_SERVICE_KEY
    return httpx.Client(
        base_url=settings.SUPABASE_URL.rstrip("/") + "/auth/v1/admin", timeout=30,
        headers={"apikey": llave, "Authorization": f"Bearer {llave}"},
    )


def _buscar_id(c: httpx.Client, email: str) -> str | None:
    # ponytail: una sola pagina de 1000 cuentas; el equipo tiene menos de 20.
    r = c.get("/users", params={"page": 1, "per_page": 1000})
    r.raise_for_status()
    return next((u["id"] for u in r.json().get("users", []) if u.get("email") == email), None)


def conceder(settings: Settings, username: str, password: str) -> None:
    email = correo(username)
    datos = {"password": password, "email_confirm": True, "app_metadata": {"gtg_lector": True}}
    with _cliente(settings) as c:
        uid = _buscar_id(c, email)
        r = c.put(f"/users/{uid}", json=datos) if uid else c.post("/users", json={"email": email, **datos})
        r.raise_for_status()


def revocar(settings: Settings, username: str) -> None:
    with _cliente(settings) as c:
        uid = _buscar_id(c, correo(username))
        if uid:
            c.delete(f"/users/{uid}").raise_for_status()


def _activo(settings: Settings) -> bool:
    return bool(settings.SUPABASE_LECTURA_WEB and settings.SUPABASE_URL and settings.SUPABASE_SERVICE_KEY)


def conceder_en_segundo_plano(settings: Settings, username: str, password: str) -> None:
    if not _activo(settings):
        return

    def _run() -> None:
        try:
            conceder(settings, username, password)
        except Exception as exc:  # noqa: BLE001 -- nunca debe afectar al inicio de sesion
            # Sin el mensaje de la excepcion: podria arrastrar el cuerpo de la peticion.
            logger.warning("Supabase: no se pudo preparar la lectura web de %s (%s)", username, type(exc).__name__)

    threading.Thread(target=_run, name="supabase-lectura", daemon=True).start()


def revocar_si_activo(settings: Settings, username: str) -> bool:
    """Sincrono (lo llama el script de administracion). True si quedo revocada o no aplica."""
    if not _activo(settings):
        return True
    try:
        revocar(settings, username)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("Supabase: no se pudo revocar la lectura web de %s (%s)", username, type(exc).__name__)
        return False
