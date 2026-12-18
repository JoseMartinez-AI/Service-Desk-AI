"""
Configuración Centralizada del Proyecto
=======================================
Rutas, umbrales y utilidades compartidas entre módulos.
"""

import logging
from pathlib import Path

ROOT_DIR = Path(__file__).parent.parent
DATA_DIR = ROOT_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_DEFAULT = DATA_DIR / "servicedesk.db"
CATEGORIAS_DEFAULT = DATA_DIR / "categorias.json"

# Umbrales del pipeline IA
UMBRAL_PRECISION = 0.80
UMBRAL_SUGERENCIA_DICT = 0.50
MIN_PALABRAS_UTILES = 3
MAX_PALABRAS_DESC = 500
LATENCIA_OBJETIVO_MS = 500.0

CATEGORIAS_OTROS = ["Otros incidentes", "Otros requerimientos"]
NO_ASIGNADO = "No asignado"


def configurar_logging(nivel: int = logging.INFO) -> None:
    """Configura el logging raíz una sola vez."""
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=nivel,
            format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        )
