"""
Construye referencia/ref_entities.csv a partir de una extracción real.

La tabla empareja cada denominación que la SBS usa en sus archivos con la entidad
canónica que representa. No se escribe a mano por una razón: a lo largo de 142 meses y
cuatro cuadros, la fuente usa 31 etiquetas distintas para 14 entidades, y una lista
tecleada a ojo se dejaría alguna.

La equivalencia es INDEPENDIENTE del cuadro y del mes, y eso es deliberado. Que
«CMAC Piura /2» se haya visto solo en C-1101 y solo en julio de 2024 es una observación,
no una condición: si mañana aparece en C-1301 sigue siendo CMAC Piura. Por eso
ref_entities.csv tiene cuatro columnas y ninguna dice dónde se vio la etiqueta; cruzarla
por (denominacion, cuadro) dejaría fuera filas legítimas.

Lo observado se escribe aparte, en denominaciones_observadas.csv, que es una foto de una
extracción concreta y sirve para revisar, no para cruzar.

Qué produce las variantes, según lo observado:

- La marca de nota al pie, pegada al nombre de forma inconsistente: «CMAC Piura 1/»,
  «CMAC Piura1/», «CMAC Piura 2/», «CMAC Piura /2», «CMAC Piura**», «CMAC Piura***».
- El espaciado interno, con nombres como «CMAC» seguido de veintidós espacios y
  «Arequipa», o «TOTAL» con un salto de línea antes de «CMAC».
- El cuadro: C-1301 escribe «CMCP Lima» y C-1101 «Caja Municipal de Crédito Popular Lima».
- La tilde: C-1101 escribe «CREDITO» donde C-1207 y C-1253 escriben «CRÉDITO».

El guion de seguridad está en la lista NO_ENTIDAD. El script recoge toda cadena corta que
mencione caja, CMAC, CMCP, CRAC o un total, y exige que cada una esté o bien emparejada
con una entidad canónica o bien declarada explícitamente como no-entidad. Si la fuente
introduce una etiqueta nueva, el script falla y la nombra, en vez de ignorarla en silencio.

Uso:
    python referencia/construir_ref_entities.py --carpeta 2026-12-08_200701
"""

import argparse
import csv
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

# Lo que la red ancha recoge y NO es una entidad. Se declara por prefijo, no por cadena
# exacta, porque los títulos también arrastran la marca de nota al pie: el mismo título
# aparece como «Balance General por Caja Municipal», «...Municipal*» y «...Municipal1/».
NO_ENTIDAD = (
    # títulos de cuadro y de hoja
    "Balance General por Caja Municipal",
    "Créditos Directos según Situación por Caja Municipal",
    "Estado de Ganancias y Pérdidas por Caja Municipal",
    "Indicadores Financieros por Caja Municipal",
    "Flujo de Créditos Castigados",
    # nombres de indicador que mencionan un total
    "Adeudos / Pasivo Total",
    "Pasivo Total / Capital Social",
    # partidas del balance y encabezados de columna
    "TOTAL ACTIVO",
    "TOTAL PASIVO",
    "Total Créditos Directos",
)

# Estos sí son exactos, y la diferencia importa. «TOTAL» a secas es un subtotal de
# balance, pero «TOTAL CMAC» es una entidad agregada. Y «Caja» es la partida de efectivo,
# mientras «Caja Municipal de Crédito Popular Lima» es una entidad: excluir por el prefijo
# «Caja» se llevaría por delante a la CMCP, que en C-1101 solo aparece con el nombre
# completo. Un prefijo demasiado corto borra en silencio una entidad entera.
NO_ENTIDAD_EXACTO = {"TOTAL", "Total", "Caja"}

# Las once CMAC y la CMCP, por la palabra que las identifica sin ambigüedad.
CANON = [
    ("crédito popular lima", "cmcp_lima", "CMCP Lima", "cmcp"),
    ("cmcp lima", "cmcp_lima", "CMCP Lima", "cmcp"),
    ("arequipa", "cmac_arequipa", "CMAC Arequipa", "cmac"),
    ("cusco", "cmac_cusco", "CMAC Cusco", "cmac"),
    ("del santa", "cmac_del_santa", "CMAC Del Santa", "cmac"),
    ("huancayo", "cmac_huancayo", "CMAC Huancayo", "cmac"),
    ("ica", "cmac_ica", "CMAC Ica", "cmac"),
    ("maynas", "cmac_maynas", "CMAC Maynas", "cmac"),
    ("paita", "cmac_paita", "CMAC Paita", "cmac"),
    ("piura", "cmac_piura", "CMAC Piura", "cmac"),
    ("sullana", "cmac_sullana", "CMAC Sullana", "cmac"),
    ("tacna", "cmac_tacna", "CMAC Tacna", "cmac"),
    ("trujillo", "cmac_trujillo", "CMAC Trujillo", "cmac"),
]

ANCHA = re.compile(r"(cmac|cmcp|crac|caja|total)", re.I)


def norm(s):
    """Colapsa espacios y saltos de línea. Es la única normalización que se aplica:
    las marcas de nota al pie se conservan, porque son variación real y van en la tabla."""
    return re.sub(r"\s+", " ", s).strip()


def canonica(denom):
    """Devuelve (codigo, nombre, tipo) o None si la cadena no es una entidad."""
    if denom in NO_ENTIDAD_EXACTO or denom.startswith(NO_ENTIDAD):
        return None
    d = denom.lower()
    if d.startswith("total"):
        # Cuidado: el nombre CORTO es el agregado GRANDE. Comprobado por posición en
        # C-1207, donde «TOTAL CAJAS MUNICIPALES DE AHORRO Y CRÉDITO» va en la fila 18,
        # antes de CMCP Lima, y «TOTAL CAJAS MUNICIPALES» en la 21, después.
        if "ahorro y cr" in d or d == "total cmac":
            return "total_cmac", "TOTAL CMAC", "agregado"
        return "total_cm", "TOTAL CM", "agregado"
    for clave, cod, nom, tipo in CANON:
        if clave in d:
            return cod, nom, tipo
    return None


def main():
    p = argparse.ArgumentParser(description="Construye ref_entities.csv desde una extracción.")
    p.add_argument("--carpeta", required=True, help="nombre de la carpeta en landing/")
    args = p.parse_args()

    celdas = RAIZ / "landing" / args.carpeta / "celdas"
    if not celdas.is_dir():
        sys.exit(f"ERROR: no existe {celdas}")

    hallado = {}
    for f in sorted(celdas.glob("*.csv")):
        for r in csv.reader(f.open(encoding="utf-8")):
            if r[0] == "cuadro" or r[6] != "texto":
                continue
            n = norm(r[5])
            if 2 < len(n) <= 60 and ANCHA.search(n):
                d = hallado.setdefault(n, {"cuadros": set(), "meses": set()})
                d["cuadros"].add(r[0])
                d["meses"].add(r[1])

    filas, desconocidas = [], []
    for denom, d in hallado.items():
        c = canonica(denom)
        if c is None:
            if not (denom in NO_ENTIDAD_EXACTO or denom.startswith(NO_ENTIDAD)):
                desconocidas.append(denom)
            continue
        cod, nom, tipo = c
        filas.append({"denominacion": denom, "codigo": cod, "nombre": nom, "tipo": tipo,
                      "cuadros": " ".join(sorted(d["cuadros"])),
                      "meses": len(d["meses"]),
                      "primer_mes": min(d["meses"]), "ultimo_mes": max(d["meses"])})

    if desconocidas:
        sys.exit("ERROR: la fuente usa etiquetas que esta tabla no sabe emparejar. "
                 "Añádelas a CANON o a NO_ENTIDAD:\n  " + "\n  ".join(sorted(desconocidas)))

    filas.sort(key=lambda x: (x["tipo"], x["codigo"], x["denominacion"]))

    # Que una misma entidad no reciba dos nombres o dos tipos distintos.
    for campo in ("nombre", "tipo"):
        for cod in {x["codigo"] for x in filas}:
            valores = {x[campo] for x in filas if x["codigo"] == cod}
            assert len(valores) == 1, f"{cod} tiene varios valores de {campo}: {valores}"

    # La equivalencia: sin cuadro, sin mes, sin recuentos. Es lo que silver cruza.
    ref = RAIZ / "referencia" / "ref_entities.csv"
    campos = ["denominacion", "codigo", "nombre", "tipo"]
    with ref.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore")
        w.writeheader()
        w.writerows(filas)

    # Lo observado: una foto de esta extracción, para revisar. No entra en el proceso.
    obs = RAIZ / "referencia" / "denominaciones_observadas.csv"
    campos_obs = ["extraccion", "denominacion", "codigo", "cuadros", "meses",
                  "primer_mes", "ultimo_mes"]
    with obs.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos_obs, extrasaction="ignore")
        w.writeheader()
        w.writerows({**x, "extraccion": args.carpeta} for x in filas)

    print(f"{len(filas)} denominaciones -> {len({x['codigo'] for x in filas})} entidades canónicas")
    print(f"Escrito: {ref.relative_to(RAIZ)}  (la equivalencia, sin cuadro ni mes)")
    print(f"Escrito: {obs.relative_to(RAIZ)}  (lo observado en esta extracción)")


if __name__ == "__main__":
    main()
