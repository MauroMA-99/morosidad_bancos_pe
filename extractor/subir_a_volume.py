"""
Sube una carpeta de landing/ a un Volume de Unity Catalog, con la API de archivos de Databricks.

    PUT /api/2.0/fs/directories{carpeta}         crea la carpeta y sus padres; responde 204
    PUT /api/2.0/fs/files{ruta}?overwrite=true   sube los bytes del archivo; responde 204

Destino: /Volumes/<catalogo>/<esquema>/<volume>/<AAAA-MM-DD_HHMMSS>/<ruta relativa>
Se respeta el nombre de la carpeta de extracción y su estructura interna, para no perder
la trazabilidad entre lo que hay en la PC y lo que hay en la nube.

El Volume es TRÁNSITO, no almacén: los archivos solo tienen que estar allí el rato que
tarda el notebook de bronze en leerlos. Una vez construidas las tablas, limpiar_volume.py
los borra. El sistema de registro es la PC, donde landing/ conserva cada extracción.

Por omisión sube el manifiesto y la transcripción, que es lo único que los notebooks leen.
Los Excel originales se quedan en la PC: ocupan dos tercios del peso total y ningún
notebook los abre. Su huella SHA-256 va en el manifiesto, de modo que la capa bronze
conserva la prueba de qué bytes entregó la fuente aunque no conserve los bytes.

Uso:
    python extractor/subir_a_volume.py                      # sube la extracción más reciente
    python extractor/subir_a_volume.py --carpeta 2026-12-08_152048
    python extractor/subir_a_volume.py --volume workspace.morosidad.landing
    python extractor/subir_a_volume.py --con-crudo          # añade los Excel originales
    python extractor/subir_a_volume.py --hilos 1            # en serie, para depurar

Se sube con varias conexiones a la vez y reutilizándolas. Una extracción son 560 CSV de
unos 20 KB: el coste de cada petición pesa mucho más que los bytes, así que en serie y
abriendo una conexión TLS nueva cada vez la subida tarda cerca de una hora. Como cada PUT
lleva overwrite=true, volver a ejecutar el guion es inofensivo y rehace lo que falte.
"""

import argparse
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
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
HILOS_POR_DEFECTO = 8

# Una sesión de requests por hilo: la sesión mantiene viva la conexión TCP/TLS, de modo
# que el apretón de manos se paga una vez por hilo y no una vez por archivo. Compartir una
# sola sesión entre hilos no es seguro, de ahí que sea local al hilo.
_local = threading.local()


def sesion():
    s = getattr(_local, "s", None)
    if s is None:
        s = _local.s = requests.Session()
    return s


def ultima_extraccion():
    """
    Devuelve la carpeta de extracción más reciente de landing/.

    Las carpetas que empiezan por punto quedan fuera: así marca el extractor una corrida
    que no llegó a terminar, y subir una extracción incompleta es peor que no subir nada.
    """
    carpetas = sorted(c for c in CARPETA_LANDING.iterdir()
                      if c.is_dir() and not c.name.startswith("."))
    if not carpetas:
        sys.exit(f"ERROR: no hay ninguna extracción completa en {CARPETA_LANDING}. "
                 f"Ejecuta primero: python extractor/extraer_sbs.py")
    return carpetas[-1]


def put(url, cabeceras, ruta_local=None):
    """PUT con reintentos ante cortes de red y errores transitorios."""
    ultimo = None
    for intento in range(1, REINTENTOS + 1):
        try:
            if ruta_local:
                with open(ruta_local, "rb") as f:
                    r = sesion().put(url, data=f, headers=cabeceras, timeout=(15, 120))
            else:
                r = sesion().put(url, headers=cabeceras, timeout=(15, 30))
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
    parser.add_argument("--con-crudo", action="store_true",
                        help="sube también los Excel originales (duplica el peso; nada los lee)")
    parser.add_argument("--hilos", type=int, default=HILOS_POR_DEFECTO,
                        help=f"subidas simultáneas (por defecto {HILOS_POR_DEFECTO}; 1 = en serie)")
    args = parser.parse_args()

    if not 1 <= args.hilos <= 32:
        sys.exit(f"ERROR: --hilos debe estar entre 1 y 32 (recibido: {args.hilos})")

    if not re.fullmatch(r"[A-Za-z0-9_]+(\.[A-Za-z0-9_]+){2}", args.volume):
        sys.exit(f"ERROR: --volume debe ser catalogo.esquema.volume (recibido: {args.volume!r})")

    origen = CARPETA_LANDING / args.carpeta if args.carpeta else ultima_extraccion()
    if not origen.is_dir():
        sys.exit(f"ERROR: no existe la carpeta {origen}")

    if not (origen / "manifiesto.json").exists():
        sys.exit(f"ERROR: {origen.name} no tiene manifiesto.json, así que no es una extracción "
                 f"completa. Bronze necesita el manifiesto para saber de qué cuadro y de qué "
                 f"mes viene cada archivo; sin él la carga no es trazable.")

    # Se recorre la carpeta entera, con sus subcarpetas, y se conserva la ruta relativa:
    # lo que en la PC está en celdas/ acaba en celdas/ dentro del Volume.
    archivos = sorted(a for a in origen.rglob("*") if a.is_file())
    if not args.con_crudo:
        archivos = [a for a in archivos if a.relative_to(origen).parts[0] != "crudo"]
    if not archivos:
        sys.exit(f"ERROR: la carpeta {origen.name} no tiene archivos que subir")

    host, _, token = obtener()
    base = f"https://{host}"
    cabeceras = {"Authorization": f"Bearer {token}"}
    ruta_volume = "/Volumes/" + args.volume.replace(".", "/")
    destino = f"{ruta_volume}/{origen.name}"

    total_bytes = sum(a.stat().st_size for a in archivos)
    print(f"Subiendo {len(archivos)} archivo(s), {total_bytes:,} bytes, "
          f"de landing/{origen.name} -> {destino}")
    print(f"{args.hilos} subida(s) a la vez")

    # Cada subcarpeta se crea una sola vez; la API crea también los padres que falten.
    creadas = set()
    for archivo in archivos:
        relativa = archivo.relative_to(origen).as_posix()
        carpeta = f"{destino}/{relativa}".rsplit("/", 1)[0]
        if carpeta not in creadas:
            r = put(f"{base}/api/2.0/fs/directories{quote(carpeta)}", cabeceras)
            comprobar(r, f"crear la carpeta {carpeta}", args.volume)
            creadas.add(carpeta)

    arranque = time.monotonic()
    cuenta = threading.Lock()
    marcador = {"subidos": 0, "bytes": 0}

    def subir(archivo):
        relativa = archivo.relative_to(origen).as_posix()
        r = put(f"{base}/api/2.0/fs/files{quote(f'{destino}/{relativa}')}?overwrite=true",
                {**cabeceras, "Content-Type": "application/octet-stream"}, archivo)
        comprobar(r, f"subir {relativa}", args.volume)
        with cuenta:
            marcador["subidos"] += 1
            marcador["bytes"] += archivo.stat().st_size
            hechos, bytes_ = marcador["subidos"], marcador["bytes"]
        if hechos % 50 == 0 or hechos == len(archivos):
            seg = time.monotonic() - arranque
            resto = (len(archivos) - hechos) * seg / hechos
            print(f"  {hechos}/{len(archivos)}  ({bytes_:,} bytes, "
                  f"{hechos / seg:.1f} archivos/s, quedan ~{resto / 60:.0f} min)")

    # .result() vuelve a lanzar en el hilo principal lo que falle en un hilo obrero,
    # incluido el SystemExit de comprobar(); sin eso un error se tragaría en silencio.
    with ThreadPoolExecutor(max_workers=args.hilos) as pool:
        for f in list(pool.map(subir, archivos)):
            pass

    subidos, total = marcador["subidos"], marcador["bytes"]
    print(f"Listo: {subidos} archivo(s), {total:,} bytes en {destino} "
          f"en {(time.monotonic() - arranque) / 60:.1f} min")
    print("Siguiente paso: ejecutar el notebook de bronze en Databricks y, al terminar,")
    print(f"  python extractor/limpiar_volume.py --carpeta {origen.name}")


if __name__ == "__main__":
    main()
