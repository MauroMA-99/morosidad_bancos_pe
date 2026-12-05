"""
Sube una carpeta de landing/ a un Volume de Unity Catalog, con la API de archivos de Databricks.

    PUT /api/2.0/fs/directories{carpeta}         crea la carpeta y sus padres; responde 204
    PUT /api/2.0/fs/files{ruta}?overwrite=true   sube los bytes del archivo; responde 204

Destino: /Volumes/<catalogo>/<esquema>/<volume>/<AAAA-MM-DD_HHMMSS>/<archivo>
Se respeta el nombre de la carpeta de extracción, para no perder la trazabilidad.

Uso:
    python extractor/subir_a_volume.py                      # sube la extracción más reciente
    python extractor/subir_a_volume.py --carpeta 2026-11-21_173654
    python extractor/subir_a_volume.py --volume workspace.morosidad.landing
"""

import argparse
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote

import requests

from consola import configurar
from credenciales import obtener

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_LANDING = RAIZ / "landing"

VOLUME_POR_DEFECTO = "workspace.morosidad.landing"
REINTENTOS = 3
TRANSITORIOS = {429, 500, 502, 503, 504}   # se reintentan; el resto de errores HTTP no


def ultima_extraccion():
    """Devuelve la carpeta de extracción más reciente de landing/."""
    carpetas = sorted(c for c in CARPETA_LANDING.iterdir() if c.is_dir())
    if not carpetas:
        sys.exit(f"ERROR: no hay ninguna extracción en {CARPETA_LANDING}. "
                 f"Ejecuta primero: python extractor/extraer_bcrp.py")
    return carpetas[-1]


def put(url, cabeceras, ruta_local=None):
    """PUT con reintentos ante cortes de red y errores transitorios."""
    ultimo = None
    for intento in range(1, REINTENTOS + 1):
        try:
            if ruta_local:
                with open(ruta_local, "rb") as f:
                    r = requests.put(url, data=f, headers=cabeceras, timeout=(15, 120))
            else:
                r = requests.put(url, headers=cabeceras, timeout=(15, 30))
            if r.status_code not in TRANSITORIOS:
                return r
            ultimo = f"Databricks respondió HTTP {r.status_code}"
        except requests.RequestException as e:
            ultimo = f"{type(e).__name__}: {e}"
        if intento < REINTENTOS:
            print(f"  intento {intento}/{REINTENTOS} falló: {ultimo}")
            time.sleep(2 * (2 ** (intento - 1)))
    sys.exit(f"ERROR: sin respuesta válida de Databricks tras {REINTENTOS} intentos ({ultimo})")


def comprobar(r, que, volume):
    """Convierte un error HTTP en un mensaje que diga qué hacer."""
    if 200 <= r.status_code < 300:
        return
    mensajes = {
        401: "Databricks rechazó el token (401): revisa DATABRICKS_TOKEN en el .env.",
        403: "Databricks no permite esta operación con tu token (403). Si Free Edition no habilita "
             "la API de archivos, sube los archivos a mano desde Catalog > Volumes.",
        404: f"No existe el Volume {volume} (404): ejecuta primero el notebook "
             f"notebooks_databricks/00_preparacion en Databricks.",
    }
    detalle = " ".join(r.text.split())[:200]
    sys.exit(f"ERROR al {que}: {mensajes.get(r.status_code, f'HTTP {r.status_code}')} [{detalle}]")


def main():
    configurar()
    parser = argparse.ArgumentParser(description="Sube una extracción de landing/ a un Volume de Databricks.")
    parser.add_argument("--carpeta", help="nombre de la carpeta en landing/ (por defecto, la más reciente)")
    parser.add_argument("--volume", default=os.environ.get("DATABRICKS_VOLUME", VOLUME_POR_DEFECTO),
                        help=f"Volume destino, formato catalogo.esquema.volume (por defecto {VOLUME_POR_DEFECTO})")
    args = parser.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9_]+(\.[A-Za-z0-9_]+){2}", args.volume):
        sys.exit(f"ERROR: --volume debe ser catalogo.esquema.volume (recibido: {args.volume!r})")

    origen = CARPETA_LANDING / args.carpeta if args.carpeta else ultima_extraccion()
    if not origen.is_dir():
        sys.exit(f"ERROR: no existe la carpeta {origen}")

    archivos = sorted(a for a in origen.iterdir() if a.is_file())
    if not archivos:
        sys.exit(f"ERROR: la carpeta {origen.name} está vacía")
    if not (origen / "manifiesto.json").exists():
        print(f"AVISO: {origen.name} no tiene manifiesto.json (extracción anterior al cambio). "
              f"El notebook de bronce lo necesita para saber qué banco es cada columna.")

    host, _, token = obtener()
    base = f"https://{host}"
    cabeceras = {"Authorization": f"Bearer {token}"}
    ruta_volume = "/Volumes/" + args.volume.replace(".", "/")
    destino = f"{ruta_volume}/{origen.name}"

    print(f"Subiendo {len(archivos)} archivo(s) de landing/{origen.name} -> {destino}")

    r = put(f"{base}/api/2.0/fs/directories{quote(destino)}", cabeceras)
    comprobar(r, f"crear la carpeta {destino}", args.volume)

    total = 0
    for archivo in archivos:
        r = put(f"{base}/api/2.0/fs/files{quote(f'{destino}/{archivo.name}')}?overwrite=true",
                {**cabeceras, "Content-Type": "application/octet-stream"}, archivo)
        comprobar(r, f"subir {archivo.name}", args.volume)
        tamano = archivo.stat().st_size
        total += tamano
        print(f"  {archivo.name}  ({tamano:,} bytes)")

    print(f"Listo: {len(archivos)} archivo(s), {total:,} bytes en {destino}")
    print("Siguiente paso: ejecutar el notebook notebooks_databricks/01_bronce en Databricks.")


if __name__ == "__main__":
    main()
