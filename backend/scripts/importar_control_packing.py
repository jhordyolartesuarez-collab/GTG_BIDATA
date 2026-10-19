"""Importa UNA vez el Excel "Control Packing 2026" (hoja DATOS) al dashboard de
Control Packing UL (2026-10-19; ver `app/services/control_packing_service.py`).
Solo escribe en la base auxiliar. Reimportar pisa lo importado antes, nunca el
estado elegido a mano en el dashboard.

Uso (desde la raíz del proyecto):
    backend\.venv\Scripts\python.exe backend\scripts\importar_control_packing.py "Control_Packing_2026.xlsx"
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.services import control_packing_service  # noqa: E402


def main() -> None:
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_file():
        sys.exit(__doc__)
    n = control_packing_service.importar_excel(get_settings(), Path(sys.argv[1]))
    print(f"{n} packings importados.")


if __name__ == "__main__":
    main()
