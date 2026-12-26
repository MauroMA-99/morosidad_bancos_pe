"""
Carga las credenciales de Databricks desde el archivo .env de la raíz del proyecto.

El .env NO se sube al repo (está en .gitignore). Variables que espera:
    DATABRICKS_HOST       p. ej. dbc-xxxx.cloud.databricks.com (sin https://)
    DATABRICKS_HTTP_PATH  p. ej. /sql/1.0/warehouses/xxxx
    DATABRICKS_TOKEN      token personal de acceso (dapi...)

Lo que ya esté definido en el sistema tiene prioridad sobre el .env.
"""

import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ARCHIVO_ENV = RAIZ / ".env"

OBLIGATORIAS = ("DATABRICKS_HOST", "DATABRICKS_HTTP_PATH", "DATABRICKS_TOKEN")


def cargar_env(ruta=ARCHIVO_ENV):
    """Lee CLAVE=valor del .env y lo pone en os.environ sin pisar lo ya definido."""
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, _, valor = linea.partition("=")
        os.environ.setdefault(clave.strip(), valor.strip().strip("\"'"))


def obtener(requiere=OBLIGATORIAS):
    """
    Devuelve (host, http_path, token). Falla con mensaje claro si falta algo.

    `requiere` dice cuáles son imprescindibles. Por omisión, las tres. Quien solo habla con
    la API REST no necesita DATABRICKS_HTTP_PATH, que es la dirección del SQL warehouse: así
    un entorno de integración continua no tiene que guardar un secreto que no va a usar.
    """
    cargar_env()
    faltan = [v for v in requiere if not os.environ.get(v, "").strip()]
    if faltan:
        sys.exit(f"ERROR: faltan {', '.join(faltan)}. Ponlas en {ARCHIVO_ENV} o como variables de entorno.")

    host = os.environ["DATABRICKS_HOST"].strip().rstrip("/")
    host = host.split("://", 1)[1] if "://" in host else host   # el conector pide solo el hostname
    return host, os.environ.get("DATABRICKS_HTTP_PATH", "").strip(), os.environ["DATABRICKS_TOKEN"].strip()
