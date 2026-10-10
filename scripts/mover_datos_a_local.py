"""Mueve el XLSM y el ZK productivos de la carpeta compartida a una carpeta LOCAL del servidor.

Lo ejecuta MOVER_DATOS_A_LOCAL.cmd con el backend detenido. Nunca borra ni modifica los originales de la red.
Pasos: comprueba que no haya guardado en curso, copia con verificacion SHA-256 (el original no debe cambiar
mientras se copia), respalda el .env, reescribe las 5 rutas y valida cargando la configuracion y leyendo el
libro desde la copia. Si algo falla, restaura el .env y sale con codigo 1 (el .cmd arranca igual con lo de antes).

    python scripts/mover_datos_a_local.py [--destino C:\\GTG_BIDATA_DATOS]
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ENV = RAIZ / ".env"
NOMBRE_XLSM = "Información de datos técnicos.xlsm"
NOMBRE_ZK = "ZK_ORDENAMIENTO.xlsx"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest().upper()


def valor(texto: str, clave: str) -> str | None:
    m = re.search(rf"^{clave}=(.*)$", texto, re.M)
    return m.group(1).strip() if m else None


def reemplazar(texto: str, clave: str, nuevo: str) -> str:
    patron = re.compile(rf"^{clave}=.*$", re.M)
    if not patron.search(texto):
        return texto.rstrip("\n") + f"\n{clave}={nuevo}\n"
    return patron.sub(lambda _m: f"{clave}={nuevo}", texto, count=1)


def copiar_verificado(origen: Path, destino: Path) -> str:
    antes = sha256(origen)
    tmp = destino.with_name(destino.name + ".copiando")
    shutil.copyfile(origen, tmp)
    copia = sha256(tmp)
    despues = sha256(origen)
    if not (antes == copia == despues):
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"La copia de '{origen.name}' no coincide con el original (o cambio mientras se copiaba). No se movio nada.")
    os.replace(tmp, destino)
    return copia


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--destino", default=r"C:\GTG_BIDATA_DATOS")
    destino = Path(ap.parse_args().destino)

    texto = ENV.read_text(encoding="utf-8")
    excel_origen, zk_origen = valor(texto, "EXCEL_PATH"), valor(texto, "ZK_PATH")
    if not excel_origen or not zk_origen:
        print("No encuentro EXCEL_PATH/ZK_PATH en .env."); return 1
    if Path(excel_origen).parent == destino:
        print("Ya esta configurado en la carpeta local. Nada que hacer."); return 0

    # Solo importa el candado de guardado de ESTE libro, vigente (no los .stale ni los de Copilot).
    chequeo = (
        "from app.core.config import get_settings;from app.services import lock_service;"
        "s=get_settings();i=lock_service.read_lock(s.LOCK_DIR,s.EXCEL_PATH);"
        "print('ACTIVO' if i is not None and not i.is_expired() else 'LIBRE')"
    )
    r = subprocess.run([sys.executable, "-c", chequeo], cwd=RAIZ / "backend", capture_output=True, text=True)
    if r.stdout.strip() != "LIBRE":
        print("Hay un guardado en curso (o no pude comprobarlo). Espera a que termine y reintenta.\n" + r.stderr[-400:]); return 1

    destino.mkdir(parents=True, exist_ok=True)
    (destino / "_TEMPORAL_GTG_BIDATA").mkdir(exist_ok=True)
    h_x = copiar_verificado(Path(excel_origen), destino / NOMBRE_XLSM)
    h_z = copiar_verificado(Path(zk_origen), destino / NOMBRE_ZK)
    print(f"Copiado y verificado.\n  XLSM SHA-256 {h_x}\n  ZK   SHA-256 {h_z}")

    respaldo = ENV.with_name(f".env.antes_local_{datetime.now():%Y%m%d_%H%M%S}")
    shutil.copyfile(ENV, respaldo)
    nuevo = texto
    for clave, v in (
        ("EXCEL_PATH", str(destino / NOMBRE_XLSM)), ("ZK_PATH", str(destino / NOMBRE_ZK)),
        ("TEMP_DIR", str(destino / "_TEMPORAL_GTG_BIDATA")), ("PRODUCTION_ROOT", str(destino)),
        ("PRODUCTION_ZK_PATH", str(destino / NOMBRE_ZK)),
    ):
        nuevo = reemplazar(nuevo, clave, v)
    ENV.write_text(nuevo, encoding="utf-8")

    prueba = (
        "from app.core.config import get_settings;from app.services.excel_reader import get_bd_productos_cache;"
        "from app.services.production_path_guard import validate_write_target;"
        "s=get_settings();validate_write_target(s.EXCEL_PATH,s,operation='commit');"
        "print('filas',len(get_bd_productos_cache(s).rows))"
    )
    r = subprocess.run([sys.executable, "-c", prueba], cwd=RAIZ / "backend", capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode != 0:
        shutil.copyfile(respaldo, ENV)
        print("La validacion fallo; se restauro el .env.\n" + r.stderr[-800:]); return 1
    print(f"Listo. Respaldo del .env: {respaldo.name}. Los originales de la red no se tocaron.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
