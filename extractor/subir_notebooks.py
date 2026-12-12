"""
Sube los notebooks del repo al workspace de Databricks, o los convierte para verlos en el editor.

Un archivo de notebooks_databricks/ no es un script de Python: es un notebook en el formato
de origen de Databricks. La primera línea lo declara, `# COMMAND ----------` separa las celdas
y `# MAGIC %md` marca las de texto. Leído como .py se ve como comentarios; hace falta que algo
lo interprete.

    PUT  /api/2.0/workspace/mkdirs    crea la carpeta destino
    POST /api/2.0/workspace/import   sube el notebook (format=SOURCE, language=PYTHON)

Uso:
    python extractor/subir_notebooks.py --listar     # qué notebooks hay y cómo se verían
    python extractor/subir_notebooks.py --ipynb      # vista previa local, sin tocar la nube
    python extractor/subir_notebooks.py --subir      # al workspace de Databricks
    python extractor/subir_notebooks.py --subir --notebook 02_silver
    python extractor/subir_notebooks.py --subir --carpeta /Users/alguien/pruebas

Por omisión la carpeta destino es el directorio personal del dueño del token, que se consulta
al propio Databricks: así el repo no guarda ninguna dirección de correo.
"""

import argparse
import base64
import json
import os
import re
import sys
from pathlib import Path

import requests

from consola import configurar
from credenciales import obtener

RAIZ = Path(__file__).resolve().parent.parent
CARPETA = RAIZ / "notebooks_databricks"
PRIMERA_LINEA = "# Databricks notebook source"
SEPARADOR = "# COMMAND ----------"
TIEMPO = (15, 120)


def notebooks():
    """Los .py de notebooks_databricks/ que de verdad son notebooks."""
    salida = []
    for p in sorted(CARPETA.glob("*.py")):
        if p.read_text(encoding="utf-8").startswith(PRIMERA_LINEA):
            salida.append(p)
        else:
            print(f"  (omitido, no es un notebook: {p.name})")
    return salida


def celdas(texto):
    """
    Parte el formato de origen en celdas: [(tipo, texto)], tipo 'markdown' o 'code'.

    Una celda de texto empieza por `# MAGIC %md` y lleva cada línea prefijada con `# MAGIC `.
    Quitar ese prefijo es lo que la convierte en markdown de verdad. Las demás magias
    (`%sql`, `%sh`) se dejan como código, porque fuera de Databricks no significan nada y
    traducirlas sería inventar.
    """
    cuerpo = texto[len(PRIMERA_LINEA):].lstrip("\n") if texto.startswith(PRIMERA_LINEA) else texto
    for bruto in re.split(rf"^{re.escape(SEPARADOR)}\s*$", cuerpo, flags=re.M):
        lineas = bruto.strip("\n").split("\n")
        while lineas and not lineas[0].strip():
            lineas.pop(0)
        while lineas and not lineas[-1].strip():
            lineas.pop()
        if not lineas:
            continue
        if lineas[0].strip() == "# MAGIC %md":
            md = [re.sub(r"^# MAGIC ?", "", l) for l in lineas[1:]]
            yield "markdown", "\n".join(md)
        else:
            yield "code", "\n".join(lineas)


def a_ipynb(p):
    """Escribe un .ipynb al lado del .py, que el editor sí sabe dibujar."""
    cs = []
    for tipo, cuerpo in celdas(p.read_text(encoding="utf-8")):
        base = {"cell_type": tipo, "metadata": {},
                "source": [l + "\n" for l in cuerpo.split("\n")[:-1]] + [cuerpo.split("\n")[-1]]}
        if tipo == "code":
            base |= {"execution_count": None, "outputs": []}
        cs.append(base)
    destino = p.with_suffix(".ipynb")
    destino.write_text(json.dumps({
        "cells": cs,
        "metadata": {"language_info": {"name": "python"},
                     "kernelspec": {"display_name": "Python 3", "language": "python",
                                    "name": "python3"}},
        "nbformat": 4, "nbformat_minor": 5,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    md = sum(1 for t, _ in celdas(p.read_text(encoding="utf-8")) if t == "markdown")
    return destino, len(cs), md


def pedir(metodo, base, ruta_api, cabeceras, cuerpo=None):
    r = requests.request(metodo, f"{base}{ruta_api}", headers=cabeceras, json=cuerpo, timeout=TIEMPO)
    if 200 <= r.status_code < 300:
        return r
    detalle = " ".join(r.text.split())[:220]
    mensajes = {
        401: "Databricks rechazó el token (401): revisa DATABRICKS_TOKEN en el .env.",
        403: "Databricks no permite esta operación con tu token (403). Si la API de workspace "
             "no está habilitada, importa los notebooks a mano desde Workspace > Import.",
    }
    sys.exit(f"ERROR en {ruta_api}: {mensajes.get(r.status_code, f'HTTP {r.status_code}')} [{detalle}]")


def casa(base, cabeceras):
    """El directorio personal del dueño del token, preguntado al propio Databricks."""
    r = pedir("GET", base, "/api/2.0/preview/scim/v2/Me", cabeceras)
    quien = r.json().get("userName")
    if not quien:
        sys.exit("ERROR: Databricks no devolvió el usuario del token; indica --carpeta a mano.")
    return f"/Users/{quien}/{RAIZ.name}"


def main():
    configurar()
    p = argparse.ArgumentParser(description="Sube los notebooks del repo a Databricks, o los "
                                            "convierte a .ipynb para verlos en el editor.")
    p.add_argument("--subir", action="store_true", help="súbelos al workspace de Databricks")
    p.add_argument("--ipynb", action="store_true", help="escribe un .ipynb al lado de cada .py")
    p.add_argument("--listar", action="store_true", help="solo dice qué hay, no toca nada")
    p.add_argument("--notebook", help="nombre sin .py; por omisión, todos")
    p.add_argument("--carpeta", help="carpeta destino en el workspace; por omisión, tu carpeta personal")
    args = p.parse_args()

    lista = notebooks()
    if args.notebook:
        lista = [x for x in lista if x.stem == args.notebook]
        if not lista:
            sys.exit(f"ERROR: no hay ningún notebook llamado {args.notebook}.py en {CARPETA}")
    if not lista:
        sys.exit(f"ERROR: no hay notebooks en {CARPETA}")

    if args.listar or not (args.subir or args.ipynb):
        print(f"{len(lista)} notebook(s) en {CARPETA.name}/:\n")
        for x in lista:
            cs = list(celdas(x.read_text(encoding="utf-8")))
            md = sum(1 for t, _ in cs if t == "markdown")
            print(f"  {x.name:<32} {len(cs):>3} celdas  ({md} de texto, {len(cs) - md} de código)")
        print("\n  --ipynb  para verlos en el editor     --subir  para verlos en Databricks")
        return

    if args.ipynb:
        print("Vista previa local (el .ipynb no se sube al repo):")
        for x in lista:
            destino, n, md = a_ipynb(x)
            print(f"  {destino.relative_to(RAIZ).as_posix()}  {n} celdas, {md} de texto")
        print("\nÁbrelo en el editor: las celdas de texto salen formateadas, igual que en Databricks.")
        print("No se ejecutan aquí: `spark` y `dbutils` solo existen en el clúster.")

    if args.subir:
        host, _, token = obtener()
        base, cabeceras = f"https://{host}", {"Authorization": f"Bearer {token}"}
        carpeta = args.carpeta or casa(base, cabeceras)
        if not carpeta.startswith("/"):
            sys.exit(f"ERROR: --carpeta tiene que ser una ruta absoluta del workspace (recibido: {carpeta!r})")
        pedir("POST", base, "/api/2.0/workspace/mkdirs", cabeceras, {"path": carpeta})
        print(f"Subiendo {len(lista)} notebook(s) a {carpeta}")
        for x in lista:
            contenido = base64.b64encode(x.read_bytes()).decode("ascii")
            pedir("POST", base, "/api/2.0/workspace/import", cabeceras,
                  {"path": f"{carpeta}/{x.stem}", "format": "SOURCE", "language": "PYTHON",
                   "content": contenido, "overwrite": True})
            print(f"  {x.name} -> {carpeta}/{x.stem}")
        print(f"\nÁbrelos en https://{host}/#workspace{carpeta}")


if __name__ == "__main__":
    main()
