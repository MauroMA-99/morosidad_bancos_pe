"""
Descarga los cuadros de estadística financiera mensual de la SBS y los deja en la zona
de aterrizaje, en dos formas: el archivo original byte por byte, como evidencia, y una
transcripción en CSV con una fila por celda, que es lo que Databricks sabe leer.

Fuente y patrón de URL, verificado contra el servidor:

    https://intranet2.sbs.gob.pe/estadistica/financiera/<año>/<Mes>/<cuadro>-<ab><año>.XLS

donde <Mes> es el nombre del mes en español con mayúscula inicial y <ab> su abreviatura
de dos letras. Septiembre se escribe «Setiembre» y se abrevia «se»; cualquier otra grafía
responde 404.

Lo que escribe en landing/<AAAA-MM-DD_HHMMSS>/:

    manifiesto.json          qué se pidió, qué llegó, qué faltó y con qué huella
    crudo/<cuadro>-<AAAA-MM>.XLS     el archivo tal como lo entregó la fuente
    celdas/<cuadro>-<AAAA-MM>.csv    una fila por celda no vacía

La carpeta se construye con un nombre provisional («.parcial_...») y solo se renombra al
nombre definitivo cuando la corrida termina entera. Una corrida interrumpida deja una
carpeta marcada como parcial, nunca una que aparente estar completa.

Uso:
    python extractor/extraer_sbs.py                                  # todo el período
    python extractor/extraer_sbs.py --desde 2024-01 --hasta 2024-06
    python extractor/extraer_sbs.py --cuadro C-1301
    python extractor/extraer_sbs.py --desde 2024-05 --hasta 2024-05  # prueba rápida
"""

import argparse
import csv
import datetime
import hashlib
import io
import json
import re
import sys
import time
from pathlib import Path

import openpyxl
import requests
import xlrd

from consola import configurar

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_LANDING = RAIZ / "landing"

BASE = "https://intranet2.sbs.gob.pe/estadistica/financiera"

# Nombre y abreviatura de cada mes tal como los escribe la fuente. Comprobado uno por uno:
# «Septiembre» responde 404, la fuente usa «Setiembre».
MESES = {
    1: ("Enero", "en"), 2: ("Febrero", "fe"), 3: ("Marzo", "ma"),
    4: ("Abril", "ab"), 5: ("Mayo", "my"), 6: ("Junio", "jn"),
    7: ("Julio", "jl"), 8: ("Agosto", "ag"), 9: ("Setiembre", "se"),
    10: ("Octubre", "oc"), 11: ("Noviembre", "no"), 12: ("Diciembre", "di"),
}

# Los cuatro cuadros del alcance, con la geometría que presenta cada uno. La geometría
# no la resuelve este script —aquí solo se transcriben celdas— pero queda anotada en el
# manifiesto porque es lo que la capa silver necesita saber.
CUADROS = {
    "C-1301": {
        "titulo": "Indicadores financieros por empresa",
        "geometria": "transpuesta: entidades en columnas, indicadores en filas, hoja partida en bloques",
    },
    "C-1207": {
        "titulo": "Créditos directos según situación",
        "geometria": "entidades en filas, conceptos en columnas, encabezado de dos niveles",
    },
    "C-1101": {
        "titulo": "Balance general y estado de ganancias y pérdidas",
        "geometria": "dos hojas, entidades en columnas, cuentas en filas",
    },
    "C-1253": {
        "titulo": "Flujo de créditos castigados",
        "geometria": "entidades en filas, tipo de crédito en columnas; trimestral en 2015, mensual desde 2016",
    },
}

PERIODO_DESDE = "2015-01"
PERIODO_HASTA = "2026-10"

PAUSA = 1.5                                 # segundos entre peticiones, por cortesía con el servidor
REINTENTOS = 3
TRANSITORIOS = {429, 500, 502, 503, 504}    # se reintentan; 404 no, porque significa «no publicado»
CELDAS_MINIMAS = 20                         # por debajo de esto el archivo no es un cuadro válido

# Excel cuenta los días desde esta fecha en el sistema de 1900 que usan estos archivos.
ORIGEN_EXCEL = datetime.date(1899, 12, 30)

# Ordinales con los que la fuente nombra el trimestre cuando no publica una fecha de cierre.
TRIMESTRES = {"primer": 1, "segundo": 2, "tercer": 3, "cuarto": 4}


def periodos(desde, hasta):
    """Devuelve la lista de (año, mes) entre dos períodos 'AAAA-MM', ambos incluidos."""
    a1, m1 = desde
    a2, m2 = hasta
    salida = []
    while (a1, m1) <= (a2, m2):
        salida.append((a1, m1))
        a1, m1 = (a1 + 1, 1) if m1 == 12 else (a1, m1 + 1)
    return salida


def leer_periodo(texto, etiqueta):
    """Valida un argumento 'AAAA-MM' y lo devuelve como (año, mes)."""
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", texto):
        sys.exit(f"ERROR: {etiqueta} debe tener el formato AAAA-MM (recibido: {texto!r})")
    return int(texto[:4]), int(texto[5:])


def url_de(cuadro, anio, mes):
    nombre, abrev = MESES[mes]
    return f"{BASE}/{anio}/{nombre}/{cuadro}-{abrev}{anio}.XLS"


def descargar(sesion, url):
    """
    Pide un archivo con reintentos ante cortes de red y errores transitorios.

    Devuelve (bytes, None) si llegó, (None, motivo) si no. Un 404 no es un fallo:
    significa que la fuente no publicó ese cuadro en ese mes, y así se registra.
    """
    ultimo = None
    for intento in range(1, REINTENTOS + 1):
        try:
            r = sesion.get(url, timeout=(15, 120))
            if r.status_code == 200:
                if not r.content:
                    ultimo = "el servidor respondió 200 con el cuerpo vacío"
                else:
                    return r.content, None
            elif r.status_code == 404:
                return None, "no publicado (HTTP 404)"
            elif r.status_code in TRANSITORIOS:
                ultimo = f"HTTP {r.status_code}"
            else:
                return None, f"HTTP {r.status_code}"
        except requests.RequestException as e:
            ultimo = f"{type(e).__name__}: {e}"
        if intento < REINTENTOS:
            time.sleep(2 * (2 ** (intento - 1)))
    return None, f"sin respuesta válida tras {REINTENTOS} intentos ({ultimo})"


def abrir(datos):
    """
    Abre el libro mirando los bytes, no la extensión.

    Varios archivos con extensión .XLS son en realidad XLSX: empiezan por 'PK' porque un
    XLSX es un ZIP. openpyxl decide por la extensión del nombre, así que hay que pasarle
    los bytes en memoria para que no rechace un archivo que sí sabe leer.

    Devuelve (formato, [(nombre_hoja, filas)]) donde cada fila es una lista de celdas
    (valor, tipo) sin convertir ni interpretar nada.
    """
    if datos[:2] == b"PK":
        libro = openpyxl.load_workbook(io.BytesIO(datos), read_only=True, data_only=True)
        hojas = []
        for hoja in libro.worksheets:
            hojas.append((hoja.title, [[celda_xlsx(c.value) for c in fila]
                                       for fila in hoja.iter_rows()]))
        libro.close()
        return "xlsx", hojas

    libro = xlrd.open_workbook(file_contents=datos)
    hojas = []
    for hoja in libro.sheets():
        hojas.append((hoja.name, [[celda_xls(hoja.cell_type(i, j), hoja.cell_value(i, j))
                                   for j in range(hoja.ncols)]
                                  for i in range(hoja.nrows)]))
    return "xls", hojas


def celda_xls(tipo, valor):
    """Normaliza una celda de xlrd a (texto, tipo). El valor nunca se redondea ni se limpia."""
    if tipo == xlrd.XL_CELL_EMPTY or tipo == xlrd.XL_CELL_BLANK:
        return "", "vacio"
    if tipo == xlrd.XL_CELL_TEXT:
        return valor, "texto"
    if tipo == xlrd.XL_CELL_NUMBER:
        return repr(valor), "numero"
    if tipo == xlrd.XL_CELL_DATE:
        return (ORIGEN_EXCEL + datetime.timedelta(days=valor)).isoformat(), "fecha"
    if tipo == xlrd.XL_CELL_BOOLEAN:
        return "1" if valor else "0", "booleano"
    if tipo == xlrd.XL_CELL_ERROR:
        return str(valor), "error"
    return str(valor), "otro"


def celda_xlsx(valor):
    """Normaliza una celda de openpyxl a (texto, tipo), con el mismo criterio."""
    if valor is None:
        return "", "vacio"
    if isinstance(valor, bool):
        return "1" if valor else "0", "booleano"
    if isinstance(valor, (datetime.datetime, datetime.date)):
        return (valor.date() if isinstance(valor, datetime.datetime) else valor).isoformat(), "fecha"
    if isinstance(valor, (int, float)):
        return repr(valor), "numero"
    texto = str(valor)
    return texto, "error" if texto.startswith("#") else "texto"


def periodo_declarado(hojas):
    """
    Lee el período que el propio archivo declara, en las primeras filas de la primera columna.

    Hay dos formas, y las dos aparecen en el alcance del proyecto:

    - Como fecha de cierre, casi siempre un número de serie de Excel en una celda que ni
      siquiera está marcada como fecha. Es la forma de los cuadros mensuales.
    - Como texto, «En el primer trimestre de 2015». Es la forma del cuadro de castigos
      durante 2015, el único año en que esa estadística fue trimestral.

    Devuelve ("mes", fecha) o ("trimestre", año, número), o None si no declara nada. Sirve
    para comprobar que el servidor devolvió el período que se le pidió y no otro, y para
    registrar la frecuencia real de cada archivo, que la capa silver necesita saber:
    un valor trimestral sumado como si fuera mensual falsea el total del año.
    """
    if not hojas:
        return None
    _, filas = hojas[0]
    for fila in filas[:8]:
        if not fila:
            continue
        texto, tipo = fila[0]
        if tipo == "fecha":
            return "mes", datetime.date.fromisoformat(texto)
        if tipo == "numero":
            try:
                serie = float(texto)
            except ValueError:
                continue
            if 36000 < serie < 60000:       # entre 1998 y 2064, el rango plausible de esta fuente
                return "mes", ORIGEN_EXCEL + datetime.timedelta(days=int(serie))
        if tipo == "texto":
            m = re.search(r"(primer|segundo|tercer|cuarto)\s+trimestre\s+de\s+(\d{4})",
                          texto, re.IGNORECASE)
            if m:
                return "trimestre", int(m.group(2)), TRIMESTRES[m.group(1).lower()]
    return None


def comprobar_periodo(declarado, anio, mes):
    """
    Contrasta lo que declara el archivo contra lo que se pidió.

    Devuelve (frecuencia, descripción, motivo_del_fallo). Un archivo trimestral se acepta
    solo en el mes que cierra su trimestre, que es donde la fuente lo publica.
    """
    if declarado is None:
        return None, None, "el archivo no declara su período"
    if declarado[0] == "mes":
        fecha = declarado[1]
        if (fecha.year, fecha.month) != (anio, mes):
            return None, None, f"se pidió {anio}-{mes:02d} y el archivo declara {fecha.isoformat()}"
        return "mensual", fecha.isoformat(), None
    _, anio_d, trimestre = declarado
    if anio_d != anio or mes != trimestre * 3:
        return None, None, (f"se pidió {anio}-{mes:02d} y el archivo declara "
                            f"el trimestre {trimestre} de {anio_d}")
    return "trimestral", f"{anio}-T{trimestre}", None


def transcribir(destino, cuadro, periodo, hojas):
    """
    Escribe una fila por celda no vacía: cuadro, período, hoja, fila, columna, valor y tipo.

    Los índices son de base cero, igual que los usa la librería que leyó el archivo. Las
    celdas vacías no se escriben, y por eso el manifiesto guarda las dimensiones de cada
    hoja: la ausencia de una celda dentro de esas dimensiones significa «vacía», y es
    información distinta de «fuera del cuadro».
    """
    escritas = 0
    dimensiones = []
    with open(destino, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cuadro", "periodo", "hoja", "fila", "columna", "valor", "tipo"])
        for nombre, filas in hojas:
            columnas = max((len(fila) for fila in filas), default=0)
            propias = 0
            for i, fila in enumerate(filas):
                for j, (valor, tipo) in enumerate(fila):
                    if tipo == "vacio":
                        continue
                    w.writerow([cuadro, periodo, nombre, i, j, valor, tipo])
                    propias += 1
            dimensiones.append({"nombre": nombre, "filas": len(filas),
                                "columnas": columnas, "celdas_escritas": propias})
            escritas += propias
    return escritas, dimensiones


def main():
    configurar()
    p = argparse.ArgumentParser(description="Descarga los cuadros mensuales de la SBS a la zona de aterrizaje.")
    p.add_argument("--desde", default=PERIODO_DESDE, help=f"primer mes, AAAA-MM (por defecto {PERIODO_DESDE})")
    p.add_argument("--hasta", default=PERIODO_HASTA, help=f"último mes, AAAA-MM (por defecto {PERIODO_HASTA})")
    p.add_argument("--cuadro", action="append", choices=sorted(CUADROS),
                   help="limita a un cuadro; se puede repetir (por defecto, los cuatro)")
    p.add_argument("--pausa", type=float, default=PAUSA,
                   help=f"segundos de espera entre peticiones (por defecto {PAUSA})")
    args = p.parse_args()

    desde = leer_periodo(args.desde, "--desde")
    hasta = leer_periodo(args.hasta, "--hasta")
    if desde > hasta:
        sys.exit(f"ERROR: --desde ({args.desde}) es posterior a --hasta ({args.hasta})")
    if args.pausa < 0:
        sys.exit("ERROR: --pausa no puede ser negativa")

    cuadros = args.cuadro or sorted(CUADROS)
    meses = periodos(desde, hasta)
    total = len(cuadros) * len(meses)

    inicio = datetime.datetime.now()
    sello = inicio.strftime("%Y-%m-%d_%H%M%S")
    carpeta = CARPETA_LANDING / f".parcial_{sello}"
    (carpeta / "crudo").mkdir(parents=True, exist_ok=True)
    (carpeta / "celdas").mkdir(parents=True, exist_ok=True)

    print(f"SBS · {len(cuadros)} cuadro(s) × {len(meses)} mes(es) = {total} archivo(s)")
    print(f"Período {args.desde} a {args.hasta}, pausa de {args.pausa}s")
    print(f"Destino provisional: landing/{carpeta.name}\n")

    sesion = requests.Session()
    registro = []
    descargados = ausentes = fallidos = bytes_totales = 0

    for n, (anio, mes) in enumerate(meses):
        for cuadro in cuadros:
            periodo = f"{anio}-{mes:02d}"
            url = url_de(cuadro, anio, mes)
            entrada = {"cuadro": cuadro, "periodo": periodo, "anio": anio, "mes": mes, "url": url}

            datos, motivo = descargar(sesion, url)
            if args.pausa:
                time.sleep(args.pausa)

            if datos is None:
                if motivo.endswith("(HTTP 404)"):
                    ausentes += 1
                    entrada.update(estado="ausente", motivo=motivo)
                else:
                    fallidos += 1
                    entrada.update(estado="fallido", motivo=motivo)
                    print(f"  FALLO  {cuadro} {periodo}: {motivo}")
                registro.append(entrada)
                continue

            # Validación: el archivo tiene que abrirse, declarar el mes que se pidió y
            # traer celdas suficientes. Lo que no la pasa se registra como fallido y no
            # se escribe, para que la capa bronze no lea nunca un cuadro dudoso.
            try:
                formato, hojas = abrir(datos)
            except Exception as e:
                fallidos += 1
                entrada.update(estado="fallido", motivo=f"no se pudo abrir: {type(e).__name__}: {e}")
                print(f"  FALLO  {cuadro} {periodo}: no se pudo abrir ({type(e).__name__})")
                registro.append(entrada)
                continue

            frecuencia, declarado, motivo = comprobar_periodo(periodo_declarado(hojas), anio, mes)
            if motivo:
                fallidos += 1
                entrada.update(estado="fallido", formato_real=formato, motivo=motivo)
                print(f"  FALLO  {cuadro} {periodo}: {motivo}")
                registro.append(entrada)
                continue

            nombre = f"{cuadro}-{periodo}"
            ruta_crudo = carpeta / "crudo" / f"{nombre}.XLS"
            ruta_celdas = carpeta / "celdas" / f"{nombre}.csv"
            escritas, dimensiones = transcribir(ruta_celdas, cuadro, periodo, hojas)

            if escritas < CELDAS_MINIMAS:
                ruta_celdas.unlink()
                fallidos += 1
                entrada.update(estado="fallido", formato_real=formato,
                               motivo=f"solo {escritas} celdas con contenido")
                print(f"  FALLO  {cuadro} {periodo}: solo {escritas} celdas con contenido")
                registro.append(entrada)
                continue

            ruta_crudo.write_bytes(datos)
            descargados += 1
            bytes_totales += len(datos)
            entrada.update(
                estado="descargado",
                formato_real=formato,
                frecuencia=frecuencia,
                periodo_declarado=declarado,
                archivo_crudo=f"crudo/{nombre}.XLS",
                archivo_celdas=f"celdas/{nombre}.csv",
                bytes=len(datos),
                sha256=hashlib.sha256(datos).hexdigest(),
                celdas_escritas=escritas,
                hojas=dimensiones,
            )
            registro.append(entrada)

        print(f"  {anio}-{mes:02d}  ({n + 1}/{len(meses)})  "
              f"descargados {descargados}, ausentes {ausentes}, fallidos {fallidos}")

    manifiesto = {
        "fecha_extraccion": inicio.isoformat(timespec="seconds"),
        "carpeta": sello,
        "fuente": "SBS · Estadística financiera mensual de cajas municipales",
        "base_url": BASE,
        "periodo_pedido": {"desde": args.desde, "hasta": args.hasta},
        "cuadros": {c: CUADROS[c] for c in cuadros},
        "indices": "base cero, iguales a los de la librería que leyó el archivo",
        "resumen": {
            "pedidos": total,
            "descargados": descargados,
            "ausentes": ausentes,
            "fallidos": fallidos,
            "bytes_crudos": bytes_totales,
            "duracion_segundos": round((datetime.datetime.now() - inicio).total_seconds()),
        },
        "archivos": registro,
    }
    (carpeta / "manifiesto.json").write_text(
        json.dumps(manifiesto, ensure_ascii=False, indent=2), encoding="utf-8")

    if descargados == 0:
        sys.exit(f"ERROR: no se descargó ningún archivo. La carpeta {carpeta.name} queda como parcial.")

    definitiva = CARPETA_LANDING / sello
    carpeta.rename(definitiva)

    print(f"\nListo en {manifiesto['resumen']['duracion_segundos']}s: "
          f"{descargados} descargados, {ausentes} ausentes, {fallidos} fallidos, "
          f"{bytes_totales:,} bytes crudos")
    print(f"Carpeta: landing/{sello}")
    if fallidos:
        print(f"AVISO: {fallidos} archivo(s) no pasaron la validación; están en el manifiesto "
              f"con su motivo y no se escribieron.")
    print("Siguiente paso: python extractor/subir_a_volume.py")


if __name__ == "__main__":
    main()
