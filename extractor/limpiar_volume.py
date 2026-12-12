"""
Borra del Volume los archivos de una extracción ya cargada en las tablas bronze.

El Volume es tránsito, no almacén. Los archivos solo tienen que estar allí el rato que
tarda el notebook de bronze en leerlos; una vez construidas las tablas, dejarlos ocupando
espacio no aporta nada. El sistema de registro es la PC, donde landing/ conserva cada
extracción completa con su manifiesto.

    DELETE /api/2.0/fs/files{ruta}        borra un archivo; responde 204
    DELETE /api/2.0/fs/directories{ruta}  borra una carpeta VACÍA; responde 204

Por eso se borra de dentro hacia fuera: primero los archivos, después las subcarpetas,
y al final la carpeta de la extracción.

Uso:
    python extractor/limpiar_volume.py --listar
    python extractor/limpiar_volume.py --carpeta 2026-12-08_200701
    python extractor/limpiar_volume.py --carpeta 2026-12-08_200701 --probar   # sin borrar
    python extractor/limpiar_volume.py --carpeta 2026-11-21_173654 --sin-copia-local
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
TRANSITORIOS = {429, 500, 502, 503, 504}
HILOS_POR_DEFECTO = 8


# Una sesión de requests por hilo, igual que en subir_a_volume.py: la sesión mantiene viva
# la conexión TCP/TLS, así el apretón de manos se paga una vez por hilo y no una vez por
# archivo. En serie y abriendo conexión cada vez, vaciar una extracción tarda casi una hora.
_local = threading.local()


def sesion():
    s = getattr(_local, "s", None)
    if s is None:
        s = _local.s = requests.Session()
    return s


def borrar(url, cabeceras):
    """DELETE con reintentos. Un 404 se da por bueno: lo que no está ya no hay que borrarlo."""
    ultimo = None
    for intento in range(1, REINTENTOS + 1):
        try:
            r = sesion().delete(url, headers=cabeceras, timeout=(15, 60))
            if r.status_code == 404:
                return "no estaba"
            if 200 <= r.status_code < 300:
                return "borrado"
            if r.status_code not in TRANSITORIOS:
                detalle = " ".join(r.text.split())[:160]
                return f"ERROR HTTP {r.status_code} [{detalle}]"
            ultimo = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            ultimo = f"{type(e).__name__}: {e}"
        if intento < REINTENTOS:
            time.sleep(2 * (2 ** (intento - 1)))
    return f"ERROR sin respuesta tras {REINTENTOS} intentos ({ultimo})"


def contenido(base, cabeceras, ruta):
    """Lista una carpeta del Volume. Devuelve [(nombre, es_carpeta)]."""
    r = sesion().get(f"{base}/api/2.0/fs/directories{quote(ruta)}",
                     headers=cabeceras, timeout=(15, 60))
    if r.status_code == 404:
        return []
    if not (200 <= r.status_code < 300):
        sys.exit(f"ERROR al listar {ruta}: HTTP {r.status_code} "
                 f"[{' '.join(r.text.split())[:160]}]")
    return [(e["name"], e.get("is_directory", False)) for e in r.json().get("contents", [])]


def recorrer(base, cabeceras, ruta, prefijo=""):
    """Rutas relativas de todos los archivos bajo una carpeta del Volume, las más hondas primero."""
    salida = []
    for nombre, es_carpeta in contenido(base, cabeceras, ruta):
        rel = f"{prefijo}{nombre}"
        if es_carpeta:
            salida += recorrer(base, cabeceras, f"{ruta}/{nombre}", f"{rel}/")
        else:
            salida.append(rel)
    return sorted(salida, key=len, reverse=True)


def listar(base, cabeceras, ruta_volume):
    """Muestra qué extracciones hay en el Volume y si cada una es de este proyecto."""
    carpetas = [n for n, es in contenido(base, cabeceras, ruta_volume) if es]
    if not carpetas:
        print(f"El Volume {ruta_volume} está vacío.")
        return
    print(f"{len(carpetas)} carpeta(s) en {ruta_volume}:\n")
    for c in sorted(carpetas):
        dentro = {n for n, _ in contenido(base, cabeceras, f"{ruta_volume}/{c}")}
        valida = {"manifiesto.json", "celdas"} <= dentro
        archivos = recorrer(base, cabeceras, f"{ruta_volume}/{c}")
        print(f"  {'de este proyecto' if valida else 'AJENA           '}  {c}  "
              f"{len(archivos)} archivo(s): {', '.join(sorted(dentro))}")
    print("\nPara borrar una ajena:")
    print("  python extractor/limpiar_volume.py --carpeta <nombre> --sin-copia-local")


def main():
    configurar()
    p = argparse.ArgumentParser(
        description="Borra del Volume una extracción ya cargada en bronze.")
    p.add_argument("--carpeta",
                   help="nombre de la carpeta de extracción, tal como está en landing/")
    p.add_argument("--listar", action="store_true",
                   help="muestra qué hay en el Volume y no borra nada")
    p.add_argument("--volume", default=os.environ.get("DATABRICKS_VOLUME", VOLUME_POR_DEFECTO),
                   help=f"Volume origen, formato catalogo.esquema.volume (por defecto {VOLUME_POR_DEFECTO})")
    p.add_argument("--probar", action="store_true",
                   help="muestra qué borraría y no borra nada")
    p.add_argument("--hilos", type=int, default=HILOS_POR_DEFECTO,
                   help=f"borrados simultáneos (por defecto {HILOS_POR_DEFECTO}; 1 = en serie)")
    p.add_argument("--sin-copia-local", action="store_true", dest="sin_copia_local",
                   help="borra una carpeta que ya no existe en landing/, recorriendo el "
                        "Volume en vez de la copia local; para restos de otras extracciones")
    args = p.parse_args()

    if not 1 <= args.hilos <= 32:
        sys.exit(f"ERROR: --hilos debe estar entre 1 y 32 (recibido: {args.hilos})")

    if not re.fullmatch(r"[A-Za-z0-9_]+(\.[A-Za-z0-9_]+){2}", args.volume):
        sys.exit(f"ERROR: --volume debe ser catalogo.esquema.volume (recibido: {args.volume!r})")

    ruta_volume = "/Volumes/" + args.volume.replace(".", "/")
    host, _, token = obtener()
    base = f"https://{host}"
    cabeceras = {"Authorization": f"Bearer {token}"}

    if args.listar:
        listar(base, cabeceras, ruta_volume)
        return
    if not args.carpeta:
        sys.exit("ERROR: hace falta --carpeta, o --listar para ver qué hay en el Volume.")

    destino = f"{ruta_volume}/{args.carpeta}"

    if args.sin_copia_local:
        # Para restos que ya no están en la PC: la lista sale del propio Volume.
        relativas = recorrer(base, cabeceras, destino)
        if not relativas:
            sys.exit(f"ERROR: {destino} está vacía o no existe. Mira qué hay con --listar.")
    else:
        # Lo normal: la lista sale de la copia local, que es el sistema de registro, de modo
        # que nunca se borra en el Volume algo que no exista también en la PC.
        origen = CARPETA_LANDING / args.carpeta
        if not origen.is_dir():
            sys.exit(f"ERROR: no existe landing/{args.carpeta}. El borrado se guía por la copia "
                     f"local; sin ella no hay forma de saber qué se subió. Si es un resto de "
                     f"otra extracción, usa --sin-copia-local.")
        relativas = sorted((a.relative_to(origen).as_posix()
                            for a in origen.rglob("*") if a.is_file()
                            and a.relative_to(origen).parts[0] != "crudo"),
                           key=len, reverse=True)
        if not relativas:
            sys.exit(f"ERROR: landing/{args.carpeta} no tiene archivos de los que se suben")

    carpetas = sorted({f"{destino}/{r.rsplit('/', 1)[0]}" for r in relativas if "/" in r},
                      key=len, reverse=True) + [destino]

    if args.probar:
        print(f"Borraría de {destino}:")
        print(f"  {len(relativas)} archivo(s) y {len(carpetas)} carpeta(s)")
        for r in relativas[:5]:
            print(f"    {r}")
        if len(relativas) > 5:
            print(f"    ... y {len(relativas) - 5} más")
        print("Nada se ha borrado (--probar).")
        return

    print(f"Borrando {len(relativas)} archivo(s) de {destino}, {args.hilos} a la vez")
    arranque = time.monotonic()
    cuenta = threading.Lock()
    marcador = {"hechos": 0, "borrados": 0, "errores": 0}

    def uno(relativa):
        estado = borrar(f"{base}/api/2.0/fs/files{quote(f'{destino}/{relativa}')}", cabeceras)
        with cuenta:
            marcador["hechos"] += 1
            if estado.startswith("ERROR"):
                marcador["errores"] += 1
            else:
                marcador["borrados"] += 1
            hechos = marcador["hechos"]
        if estado.startswith("ERROR"):
            print(f"  {relativa}: {estado}")
        if hechos % 50 == 0 or hechos == len(relativas):
            seg = time.monotonic() - arranque
            resto = (len(relativas) - hechos) * seg / hechos
            print(f"  {hechos}/{len(relativas)}  ({hechos / seg:.1f} archivos/s, "
                  f"quedan ~{resto / 60:.0f} min)")

    with ThreadPoolExecutor(max_workers=args.hilos) as pool:
        for _ in list(pool.map(uno, relativas)):
            pass
    borrados, errores = marcador["borrados"], marcador["errores"]

    # Las carpetas, de la más profunda a la raíz: la API solo borra carpetas vacías.
    for carpeta in carpetas:
        estado = borrar(f"{base}/api/2.0/fs/directories{quote(carpeta)}", cabeceras)
        if estado.startswith("ERROR"):
            print(f"  {carpeta}: {estado}")
            errores += 1

    print(f"Listo: {borrados} archivo(s) borrados, {errores} error(es) "
          f"en {(time.monotonic() - arranque) / 60:.1f} min")
    if errores:
        sys.exit("ERROR: quedaron archivos sin borrar; revisa el Volume en Catalog > Volumes.")
    print(f"La copia de la PC sigue intacta en landing/{args.carpeta}")


if __name__ == "__main__":
    main()
