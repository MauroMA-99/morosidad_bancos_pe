"""
Carga ref_entities y ref_events en Databricks insertando filas desde la PC, sin Volume.

Mismo patrón que el logger del proyecto gobierno_pe: conexión con el conector SQL,
INSERT ... VALUES en lotes. Aquí funciona porque las dos tablas suman cuarenta filas.

Esta vía NO sirve para la capa bronze. Bronze son 1 067 336 filas, y en lotes de
quinientas serían más de dos mil sentencias contra un warehouse 2X-Small. El recurso
escaso de Free Edition es el cómputo, no el almacenamiento: la cuota diaria que la
documentación declara es de cómputo, y no hay ninguna cifra publicada de almacenamiento.
Leer un CSV del Volume con read_files es UNA sentencia. Por eso bronze pasa por el Volume
y estas dos tablas no.

Uso:
    python referencia/cargar_referencia.py
    python referencia/cargar_referencia.py --esquema morosidad --probar
"""

import argparse
import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "extractor"))

from consola import configurar          # noqa: E402
from credenciales import obtener        # noqa: E402

try:
    from databricks import sql
except ImportError:
    sys.exit("ERROR: falta la librería. Instálala con: pip install databricks-sql-connector")

RAIZ = Path(__file__).resolve().parent.parent

TABLAS = {
    "ref_entities": {
        "archivo": "ref_entities.csv",
        "comentario": "Equivalencia entre cada denominación que usa la SBS y la entidad canónica. "
                      "Curaduría manual generada por construir_ref_entities.py; no viene de la fuente. "
                      "La equivalencia no depende del cuadro ni del mes: se cruza solo por denominacion.",
        "columnas": {
            "denominacion": ("STRING", "el texto exacto del archivo, con espacios colapsados"),
            "codigo": ("STRING", "identificador canónico de la entidad"),
            "nombre": ("STRING", "nombre legible de la entidad"),
            "tipo": ("STRING", "cmac, cmcp o agregado"),
        },
    },
    "ref_events": {
        "archivo": "ref_events.csv",
        "comentario": "Hechos regulatorios conocidos, con su resolución y su fuente. "
                      "Curaduría manual; es la tabla contra la que se evalúa el detector.",
        "columnas": {
            "fecha": ("DATE", "fecha del hecho"),
            "precision_fecha": ("STRING", "dia, mes o anio: hasta dónde llega la precisión de la fuente"),
            "entidad": ("STRING", "código de entidad, o vacío si el hecho es de sistema"),
            "tipo": ("STRING", "intervencion, disolucion, adjudicacion, cambio_normativo, etc."),
            "alcance": ("STRING", "entidad o sistema"),
            "resolucion": ("STRING", "número de resolución SBS, si lo hay"),
            "descripcion": ("STRING", "qué ocurrió"),
            "efecto_esperado": ("STRING", "qué debería verse en los datos"),
            "fuente": ("STRING", "de dónde sale el hecho"),
        },
    },
}

LOTE = 20          # el mismo tamaño que usa el logger del proyecto hermano


def leer(nombre):
    ruta = RAIZ / "referencia" / TABLAS[nombre]["archivo"]
    if not ruta.exists():
        sys.exit(f"ERROR: no existe {ruta}")
    with ruta.open(encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f))
    esperadas = list(TABLAS[nombre]["columnas"])
    if filas and list(filas[0]) != esperadas:
        sys.exit(f"ERROR: {ruta.name} tiene columnas {list(filas[0])}, se esperaban {esperadas}")
    return filas


def ddl(catalogo, esquema, nombre):
    cols = ",\n  ".join(f"`{c}` {t} COMMENT '{d}'"
                        for c, (t, d) in TABLAS[nombre]["columnas"].items())
    return (f"CREATE OR REPLACE TABLE `{catalogo}`.`{esquema}`.`{nombre}` (\n  {cols}\n)\n"
            f"COMMENT '{TABLAS[nombre]['comentario']}'")


def main():
    configurar()
    p = argparse.ArgumentParser(description="Carga las tablas de referencia en Databricks.")
    p.add_argument("--catalogo", default="workspace")
    p.add_argument("--esquema", default="morosidad")
    p.add_argument("--probar", action="store_true", help="muestra el SQL y no ejecuta nada")
    args = p.parse_args()

    for etiqueta, valor in (("catalogo", args.catalogo), ("esquema", args.esquema)):
        if not re.fullmatch(r"[a-z0-9_]+", valor):
            sys.exit(f"ERROR: --{etiqueta} solo admite minúsculas, números y '_' (recibido: {valor!r})")

    datos = {n: leer(n) for n in TABLAS}
    total = sum(len(v) for v in datos.values())
    sentencias = sum(1 + -(-len(v) // LOTE) for v in datos.values())
    print(f"{total} filas en {len(TABLAS)} tablas -> {sentencias} sentencias en lotes de {LOTE}")

    if args.probar:
        for nombre in TABLAS:
            print(f"\n--- {nombre}: {len(datos[nombre])} filas ---")
            print(ddl(args.catalogo, args.esquema, nombre))
        print("\nNada se ha ejecutado (--probar).")
        return

    host, http_path, token = obtener()
    print(f"Conectando a {host} ...")
    with sql.connect(server_hostname=host, http_path=http_path, access_token=token) as con:
        cur = con.cursor()
        for nombre, filas in datos.items():
            cols = list(TABLAS[nombre]["columnas"])
            cur.execute(ddl(args.catalogo, args.esquema, nombre))
            destino = f"`{args.catalogo}`.`{args.esquema}`.`{nombre}`"
            marcas = "(" + ",".join("?" * len(cols)) + ")"
            for i in range(0, len(filas), LOTE):
                trozo = filas[i:i + LOTE]
                plano = [f[c] if f[c] != "" else None for f in trozo for c in cols]
                cur.execute(f"INSERT INTO {destino} ({','.join(f'`{c}`' for c in cols)}) "
                            f"VALUES {','.join([marcas] * len(trozo))}", plano)
            cur.execute(f"SELECT count(*) FROM {destino}")
            n = cur.fetchone()[0]
            estado = "OK" if n == len(filas) else f"DESCUADRE: se esperaban {len(filas)}"
            print(f"  {nombre}: {n} filas  {estado}")
            if n != len(filas):
                sys.exit(f"ERROR: {nombre} quedó con {n} filas y no con {len(filas)}.")

    print("Listo. Las dos tablas de referencia están cargadas, sin pasar por el Volume.")


if __name__ == "__main__":
    main()
