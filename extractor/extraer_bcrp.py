"""
Extractor de series mensuales del BCRP (morosidad bancaria).

Lee config/series.csv, llama a la API pública del BCRP por lotes de hasta 10
códigos y guarda la respuesta JSON cruda en landing/AAAA-MM-DD_HHMMSS/lote_N.json.

Uso:
    python extractor/extraer_bcrp.py
    python extractor/extraer_bcrp.py --inicio 2015-1 --fin 2026-3
"""

import argparse
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

from consola import configurar

URL_API ="https://estadisticas.bcrp.gob.pe/estadisticas/series/api"
MAX_CODIGOS_POR_LOTE = 10   # límite de la API
REINTENTOS = 3
ESPERA_SEGUNDOS = 5         # espera entre reintentos
TIMEOUT_SEGUNDOS = 60

RAIZ = Path(__file__).resolve().parent.parent   # carpeta del proyecto
ARCHIVO_SERIES = RAIZ / "config" / "series.csv"
CARPETA_LANDING = RAIZ / "landing"


def leer_series(ruta):
    """Lee series.csv (columnas: codigo, nombre) y devuelve una lista de (codigo, nombre)."""
    if not ruta.exists():
        sys.exit(f"ERROR: no existe {ruta}")

    series = []
    vistos = set()
    with open(ruta, newline="", encoding="utf-8-sig") as f:
        for fila in csv.DictReader(f):
            codigo = (fila.get("codigo") or "").strip()
            nombre = (fila.get("nombre") or "").strip()
            if not codigo:
                continue  # línea vacía
            if codigo in vistos:
                sys.exit(f"ERROR: el código {codigo} está repetido en {ruta.name}")
            vistos.add(codigo)
            series.append((codigo, nombre))

    if not series:
        sys.exit(f"ERROR: {ruta.name} no tiene series")
    return series


def armar_lotes(codigos, tamano=MAX_CODIGOS_POR_LOTE):
    """Parte la lista de códigos en lotes de hasta `tamano`."""
    return [codigos[i:i + tamano] for i in range(0, len(codigos), tamano)]


def descargar_lote(codigos, inicio, fin):
    """
    Llama a la API para un lote y devuelve los bytes crudos de la respuesta.
    Reintenta si falla la red o el servidor responde con error.
    """
    url = f"{URL_API}/{'-'.join(codigos)}/json/{inicio}/{fin}"
    ultimo_error = None

    for intento in range(1, REINTENTOS + 1):
        try:
            respuesta = requests.get(url, timeout=TIMEOUT_SEGUNDOS)
            respuesta.raise_for_status()
            return respuesta.content
        except requests.RequestException as e:
            ultimo_error = e
            print(f"  intento {intento}/{REINTENTOS} falló: {e}")
            if intento < REINTENTOS:
                time.sleep(ESPERA_SEGUNDOS)

    sys.exit(f"ERROR: no se pudo descargar {url} tras {REINTENTOS} intentos ({ultimo_error})")


def validar_respuesta(contenido, codigos, numero_lote):
    """
    Verifica que la respuesta sea JSON y traiga las series pedidas.
    Devuelve (cantidad de meses, lista de nombres de serie que devolvió la API).
    """
    try:
        datos = json.loads(contenido)
    except ValueError:
        inicio_texto = contenido[:200].decode("utf-8", errors="replace")
        sys.exit(f"ERROR en lote_{numero_lote}: la respuesta no es JSON (códigos: {', '.join(codigos)}). "
                 f"Puede que ninguno de los códigos exista o que el sitio haya bloqueado la consulta. "
                 f"La respuesta empieza con: {inicio_texto!r}")

    series_recibidas = (datos.get("config") or {}).get("series")
    periodos = datos.get("periods")
    if not isinstance(series_recibidas, list) or not isinstance(periodos, list):
        sys.exit(f"ERROR en lote_{numero_lote}: el JSON no tiene 'config.series' ni 'periods'. "
                 f"Códigos pedidos: {', '.join(codigos)}")

    if len(series_recibidas) != len(codigos):
        sys.exit(f"ERROR en lote_{numero_lote}: se pidieron {len(codigos)} series "
                 f"({', '.join(codigos)}) pero llegaron {len(series_recibidas)}. "
                 f"Revisa que los códigos existan y sean mensuales.")

    if not periodos:
        sys.exit(f"ERROR en lote_{numero_lote}: la respuesta no trae ningún mes "
                 f"(códigos: {', '.join(codigos)}). Revisa el rango de fechas.")

    # cada mes debe traer un valor por serie pedida
    for p in periodos:
        if len(p.get("values", [])) != len(codigos):
            sys.exit(f"ERROR en lote_{numero_lote}: el periodo {p.get('name')} trae "
                     f"{len(p.get('values', []))} valores y se esperaban {len(codigos)}.")

    return len(periodos), [s.get("name", "") for s in series_recibidas]


def main():
    configurar()
    ahora = datetime.now()
    mes_actual = f"{ahora.year}-{ahora.month}"

    parser = argparse.ArgumentParser(description="Extrae series mensuales del BCRP a la carpeta landing.")
    parser.add_argument("--inicio", default="2015-1", help="primer mes, formato AAAA-M (por defecto 2015-1)")
    parser.add_argument("--fin", default=mes_actual,
                        help="último mes, formato AAAA-M (por defecto el mes actual; la API devuelve hasta lo disponible)")
    args = parser.parse_args()

    series = leer_series(ARCHIVO_SERIES)
    lotes = armar_lotes(series)   # cada lote es una lista de pares (codigo, nombre)
    total_series = sum(len(l) for l in lotes)
    print(f"Series en {ARCHIVO_SERIES.name}: {total_series} | lotes: {len(lotes)} | periodo: {args.inicio} a {args.fin}")

    # Primero se descarga y valida todo; solo si todo está bien se escribe en disco.
    resultados = []
    lotes_manifiesto = []
    meses_por_lote = []
    for n, lote in enumerate(lotes, start=1):
        codigos = [codigo for codigo, _ in lote]
        print(f"Descargando lote_{n} ({len(codigos)} series)...")
        contenido = descargar_lote(codigos, args.inicio, args.fin)
        meses, nombres_api = validar_respuesta(contenido, codigos, n)

        resultados.append((n, contenido))
        meses_por_lote.append(meses)
        # El JSON del BCRP no trae el código de la serie: la única forma de saber qué banco
        # es cada columna de "values" es la posición. Se anota aquí para que la extracción
        # se pueda interpretar sola, sin depender de cómo esté series.csv en el futuro.
        lotes_manifiesto.append({
            "archivo": f"lote_{n}.json",
            "meses": meses,
            "series": [
                {"posicion": i, "codigo": codigo, "nombre": nombre, "nombre_api": nombres_api[i]}
                for i, (codigo, nombre) in enumerate(lote)
            ],
        })

    carpeta = CARPETA_LANDING / ahora.strftime("%Y-%m-%d_%H%M%S")
    carpeta.mkdir(parents=True)
    for n, contenido in resultados:
        (carpeta / f"lote_{n}.json").write_bytes(contenido)   # JSON crudo, sin tocar

    manifiesto = {
        "fecha_extraccion": ahora.isoformat(timespec="seconds"),
        "carpeta": carpeta.name,
        "fuente": URL_API,
        "periodo_pedido": {"inicio": args.inicio, "fin": args.fin},
        "total_series": total_series,
        "lotes": lotes_manifiesto,
    }
    (carpeta / "manifiesto.json").write_text(
        json.dumps(manifiesto, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Listo: {total_series} series, {max(meses_por_lote)} meses -> {carpeta.relative_to(RAIZ)}")
    print(f"  {len(resultados)} archivo(s) lote_N.json + manifiesto.json")


if __name__ == "__main__":
    main()
