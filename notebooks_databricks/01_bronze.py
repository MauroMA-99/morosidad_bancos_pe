# Databricks notebook source
# MAGIC %md
# MAGIC # 01 · Bronze
# MAGIC
# MAGIC Carga las transcripciones del Volume **tal cual**, sin convertir ni interpretar nada, añadiendo
# MAGIC columnas de trazabilidad.
# MAGIC
# MAGIC - **Entradas:** `/Volumes/<catalogo>/<esquema>/<volume>/<AAAA-MM-DD_HHMMSS>/manifiesto.json`
# MAGIC   y `.../celdas/<cuadro>-<AAAA-MM>.csv`.
# MAGIC - **Salidas:** `bronze_files` (una fila por archivo pedido) y `bronze_cells` (una fila por celda).
# MAGIC - **Idempotente:** usa `CREATE OR REPLACE TABLE` y relee **todas** las extracciones que haya en el
# MAGIC   Volume. Se puede ejecutar las veces que haga falta.
# MAGIC - **Orden:** después de `00_preparacion` y de `subir_a_volume.py`. Al terminar, el Volume se vacía
# MAGIC   desde la PC con `limpiar_volume.py`.
# MAGIC
# MAGIC ## Por qué hay dos tablas
# MAGIC
# MAGIC Dos granos distintos, y bronze no cruza nada: cada archivo de origen tiene su tabla.
# MAGIC
# MAGIC | Tabla | Origen | Una fila por |
# MAGIC |---|---|---|
# MAGIC | `bronze_cells` | `celdas/*.csv` | celda no vacía: hoja, fila, columna |
# MAGIC | `bronze_files` | `manifiesto.json` | archivo pedido, incluidos los ausentes |
# MAGIC
# MAGIC `bronze_cells` es deliberadamente tonta: no sabe qué es una entidad ni qué es un indicador. Esa
# MAGIC ignorancia es la que permite demostrar después qué decía exactamente el archivo. Todos los valores
# MAGIC siguen siendo texto, y la columna `tipo` registra cómo guardaba la celda su contenido en el Excel
# MAGIC de origen.
# MAGIC
# MAGIC `bronze_files` incluye también los archivos **ausentes** y los **fallidos**, con su motivo. Un
# MAGIC mes que la fuente no publicó es información, no un hueco: sin esa fila no habría forma de
# MAGIC distinguir «la SBS no lo publicó» de «se nos olvidó pedirlo».
# MAGIC
# MAGIC ## Qué no está aquí
# MAGIC
# MAGIC La fecha de actualización y las notas al pie **no** son columnas de `bronze_files`: son celdas, y
# MAGIC están en `bronze_cells` como cualquier otra. Extraerlas exige saber en qué fila están, y eso cambia
# MAGIC entre cuadros y entre años, así que es trabajo de la capa silver. Bronze no interpreta posiciones.

# COMMAND ----------

# Parámetros del notebook
dbutils.widgets.text("catalogo", "workspace", "Catálogo")
dbutils.widgets.text("esquema", "morosidad", "Esquema")
dbutils.widgets.text("volume", "landing", "Volume de aterrizaje")

# COMMAND ----------

# Lee los widgets y valida los nombres, porque se usan dentro de sentencias SQL
import re

catalogo = dbutils.widgets.get("catalogo").strip()
esquema = dbutils.widgets.get("esquema").strip()
volume = dbutils.widgets.get("volume").strip()

for etiqueta, valor in (("catalogo", catalogo), ("esquema", esquema), ("volume", volume)):
    if not re.fullmatch(r"[a-z0-9_]+", valor):
        raise ValueError(f"El widget '{etiqueta}' solo admite minúsculas, números y '_' (recibido: {valor!r})")

ruta = f"/Volumes/{catalogo}/{esquema}/{volume}"
destino = f"`{catalogo}`.`{esquema}`"
print(f"Leyendo de {ruta}")
print(f"Escribiendo en {catalogo}.{esquema}")

# COMMAND ----------

# Comprueba qué hay en el Volume ANTES de leer nada.
#
# Una extracción de este proyecto tiene manifiesto.json y una carpeta celdas/. Cualquier
# otra cosa hace fallar la lectura de forma confusa: si queda el manifiesto de otro
# proyecto, read_files infiere SU esquema y el error que sale habla de columnas que no
# existen, sin decir de dónde salen. Más vale comprobarlo aquí y nombrar al culpable.
# dbutils.fs.ls devuelve objetos, no texto, y marca las carpetas poniendo una barra al
# final del nombre: "2026-12-08_200701/" es carpeta y "manifiesto.json" es archivo. De ahí
# el endswith para quedarse solo con las carpetas y el rstrip para dejar el nombre limpio.
def contenido(ruta_fs):
    """Nombres de lo que hay en una ruta del Volume, sin la barra de las carpetas."""
    return {f.name.rstrip("/") for f in dbutils.fs.ls(ruta_fs)}


def son_carpetas(ruta_fs):
    """Solo los nombres de carpeta. Ordenados por nombre, que aquí es ordenar por fecha."""
    return sorted(f.name.rstrip("/") for f in dbutils.fs.ls(ruta_fs) if f.name.endswith("/"))


carpetas = son_carpetas(ruta)
if not carpetas:
    raise RuntimeError(
        f"No hay ninguna extracción en {ruta}. Sube una desde la PC: "
        f"python extractor/subir_a_volume.py")

# Una extracción de este proyecto tiene las dos cosas; cualquier otra carpeta es ajena.
NECESARIOS = {"manifiesto.json", "celdas"}

validas, ajenas = [], []
for c in carpetas:
    dentro = contenido(f"{ruta}/{c}")
    es_valida = NECESARIOS.issubset(dentro)
    if es_valida:
        validas.append((c, sorted(dentro)))
    else:
        ajenas.append((c, sorted(dentro)))

for c, dentro in validas:
    print(f"  OK      {c}: {', '.join(dentro)}")
for c, dentro in ajenas:
    print(f"  AJENA   {c}: {', '.join(dentro)}")

if ajenas:
    raise RuntimeError(
        "El Volume contiene carpetas que no son extracciones de este proyecto: "
        + ", ".join(c for c, _ in ajenas)
        + ". Una extracción válida tiene manifiesto.json y celdas/. Bórralas antes de "
        "seguir, desde la PC:  python extractor/limpiar_volume.py --carpeta <nombre> "
        "--sin-copia-local")

if not validas:
    raise RuntimeError(f"No hay ninguna extracción válida en {ruta}.")

print(f"{len(validas)} extracción(es) válida(s): {', '.join(c for c, _ in validas)}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## bronze_files
# MAGIC
# MAGIC El manifiesto es **un solo objeto JSON repartido en muchas líneas**, no JSON-lines, así que hace
# MAGIC falta `multiLine => true`. El array `archivos` se despliega con `explode`, y de `_metadata.file_path`
# MAGIC sale la carpeta de extracción, que es la que da trazabilidad.

# COMMAND ----------

spark.sql(f"""
CREATE OR REPLACE TABLE {destino}.`bronze_files` (
  carpeta_extraccion STRING  COMMENT 'carpeta de la extracción: AAAA-MM-DD_HHMMSS',
  fecha_extraccion   STRING  COMMENT 'cuándo corrió el extractor, hora local de la PC, sin zona',
  cuadro             STRING  COMMENT 'código del cuadro de la SBS: C-1101, C-1207, C-1253 o C-1301',
  periodo            STRING  COMMENT 'mes pedido, AAAA-MM',
  anio               INT     COMMENT 'año pedido',
  mes                INT     COMMENT 'mes pedido, 1 a 12',
  estado             STRING  COMMENT 'descargado, ausente o fallido',
  motivo             STRING  COMMENT 'por qué no llegó, cuando el estado no es descargado',
  url                STRING  COMMENT 'de dónde se pidió',
  formato_real       STRING  COMMENT 'xls o xlsx, reconocido por los primeros bytes y no por la extensión',
  frecuencia         STRING  COMMENT 'mensual o trimestral, según lo que declara el archivo',
  periodo_declarado  STRING  COMMENT 'el período que el propio archivo declara',
  bytes              BIGINT  COMMENT 'tamaño del Excel original',
  sha256             STRING  COMMENT 'huella del Excel original; el archivo se queda en la PC',
  celdas_escritas    BIGINT  COMMENT 'celdas no vacías que el extractor transcribió',
  hojas              ARRAY<STRUCT<nombre STRING, filas BIGINT, columnas BIGINT, celdas_escritas BIGINT>>
                             COMMENT 'dimensiones de cada hoja: la ausencia de una celda dentro de ellas significa vacía',
  archivo_celdas     STRING  COMMENT 'ruta relativa de la transcripción dentro de la extracción',
  cargado_en         TIMESTAMP COMMENT 'cuándo corrió este notebook'
)
COMMENT 'Bronze: una fila por archivo pedido a la SBS, incluidos los que no llegaron. Viene del manifiesto, sin interpretar.'
""")

spark.sql(f"""
INSERT INTO {destino}.`bronze_files`
SELECT
  regexp_extract(m._metadata.file_path, '([^/]+)/manifiesto\\\\.json$', 1) AS carpeta_extraccion,
  CAST(m.fecha_extraccion AS STRING) AS fecha_extraccion,
  a.cuadro, a.periodo,
  CAST(a.anio AS INT) AS anio, CAST(a.mes AS INT) AS mes,
  a.estado, a.motivo, a.url,
  a.formato_real, a.frecuencia, a.periodo_declarado,
  CAST(a.bytes AS BIGINT) AS bytes, a.sha256,
  CAST(a.celdas_escritas AS BIGINT) AS celdas_escritas,
  a.hojas, a.archivo_celdas,
  current_timestamp() AS cargado_en
FROM (
  SELECT fecha_extraccion, explode(archivos) AS a, _metadata
  FROM read_files('{ruta}/*/manifiesto.json', format => 'json', multiLine => true)
) m
""")

print(f"bronze_files: {spark.table(f'{catalogo}.{esquema}.bronze_files').count():,} filas")

# COMMAND ----------

# MAGIC %md
# MAGIC ## bronze_cells
# MAGIC
# MAGIC Las transcripciones se leen con el esquema declarado a mano y **todo como texto**, para que la
# MAGIC inferencia no convierta nada por su cuenta: una celda que el Excel guardaba como texto y contiene
# MAGIC `3.54` debe seguir siendo el texto `3.54`, no un número. Convertir es trabajo de silver.
# MAGIC
# MAGIC Dos opciones del lector no son adorno, y sin ellas la carga sale mal **sin avisar**:
# MAGIC
# MAGIC - `multiLine => true`, porque hay 830 celdas con un salto de línea **dentro** del valor: así
# MAGIC   escribe el Excel los encabezados de dos renglones (`En Cobranza⏎Judicial`) y así vienen las
# MAGIC   notas al pie. El extractor las entrecomilla, pero el lector de CSV, por omisión, no deja que
# MAGIC   un campo entrecomillado cruce el fin de línea: parte ese registro en dos y se inventa filas.
# MAGIC - `escape => '"'`, porque el extractor escribe en RFC 4180, donde una comilla dentro del valor
# MAGIC   se dobla (`""`). La opción por omisión de Spark es la barra invertida, que no es lo que hay
# MAGIC   en el archivo. Son 24 notas al pie con comillas, y entre ellas las de las adquisiciones de
# MAGIC   la CRAC Luren y de Credinka: justo las que explican los saltos de la serie.
# MAGIC
# MAGIC El control de recuento de la celda siguiente es el que detecta esto: compara, archivo por
# MAGIC archivo, las filas cargadas contra las `celdas_escritas` que anotó el extractor.

# COMMAND ----------

spark.sql(f"""
CREATE OR REPLACE TABLE {destino}.`bronze_cells` (
  carpeta_extraccion STRING COMMENT 'carpeta de la extracción: AAAA-MM-DD_HHMMSS',
  archivo            STRING COMMENT 'nombre del CSV de origen',
  cuadro             STRING COMMENT 'código del cuadro de la SBS',
  periodo            STRING COMMENT 'mes del archivo, AAAA-MM',
  hoja               STRING COMMENT 'nombre de la hoja dentro del Excel',
  fila               INT    COMMENT 'número de fila, base cero, igual que en el archivo',
  columna            INT    COMMENT 'número de columna, base cero',
  valor              STRING COMMENT 'el contenido de la celda como texto, sin convertir ni redondear',
  tipo               STRING COMMENT 'cómo guardaba la celda su contenido en el Excel: texto, numero, fecha, booleano o error',
  cargado_en         TIMESTAMP COMMENT 'cuándo corrió este notebook'
)
COMMENT 'Bronze: una fila por celda no vacía de las transcripciones. Todo texto, sin interpretar: no sabe qué es una entidad ni qué un indicador.'
""")

spark.sql(f"""
INSERT INTO {destino}.`bronze_cells`
SELECT
  regexp_extract(_metadata.file_path, '([^/]+)/celdas/[^/]+$', 1) AS carpeta_extraccion,
  _metadata.file_name AS archivo,
  cuadro, periodo, hoja,
  CAST(fila AS INT), CAST(columna AS INT),
  valor, tipo,
  current_timestamp() AS cargado_en
FROM read_files(
  '{ruta}/*/celdas/*.csv',
  format => 'csv', header => true, inferSchema => false,
  multiLine => true, escape => '"',
  schema => 'cuadro STRING, periodo STRING, hoja STRING, fila STRING, columna STRING, valor STRING, tipo STRING'
)
""")

print(f"bronze_cells: {spark.table(f'{catalogo}.{esquema}.bronze_cells').count():,} filas")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Controles de integridad
# MAGIC
# MAGIC Cada control falla el notebook, no deja un aviso. Una tabla incompleta que termina en verde es la
# MAGIC peor salida posible, porque nadie vuelve a mirarla.
# MAGIC
# MAGIC El control del período usa `try_to_date` y solo mira los archivos mensuales: los cuatro trimestrales
# MAGIC de 2015 declaran su período como `2015-T1`, que no es una fecha, y con ANSI activado `to_date`
# MAGIC lanzaría un error en lugar de devolver nulo.

# COMMAND ----------

controles = spark.sql(f"""
WITH esperado AS (
  SELECT carpeta_extraccion, archivo_celdas, celdas_escritas,
         regexp_extract(archivo_celdas, '([^/]+)$', 1) AS archivo
  FROM {destino}.`bronze_files`
  WHERE estado = 'descargado'
),
real AS (
  SELECT carpeta_extraccion, archivo, count(*) AS celdas
  FROM {destino}.`bronze_cells`
  GROUP BY carpeta_extraccion, archivo
)
SELECT 'celdas sin su archivo en el manifiesto' AS control,
       count(*) AS fallos
FROM real r LEFT ANTI JOIN esperado e
  ON r.carpeta_extraccion = e.carpeta_extraccion AND r.archivo = e.archivo
UNION ALL
SELECT 'archivos descargados sin ninguna celda cargada',
       count(*)
FROM esperado e LEFT ANTI JOIN real r
  ON r.carpeta_extraccion = e.carpeta_extraccion AND r.archivo = e.archivo
UNION ALL
SELECT 'recuento de celdas distinto del que anotó el extractor',
       count(*)
FROM esperado e JOIN real r
  ON r.carpeta_extraccion = e.carpeta_extraccion AND r.archivo = e.archivo
WHERE e.celdas_escritas <> r.celdas
UNION ALL
SELECT 'archivos cuyo período declarado no cuadra con el pedido',
       count(*)
FROM {destino}.`bronze_files`
WHERE estado = 'descargado' AND frecuencia = 'mensual'
  AND coalesce(date_format(try_to_date(periodo_declarado), 'yyyy-MM'), 'sin fecha') <> periodo
UNION ALL
SELECT 'archivos en estado fallido',
       count(*)
FROM {destino}.`bronze_files` WHERE estado = 'fallido'
""")

display(controles)

fallos = {f["control"]: f["fallos"] for f in controles.collect()}
malos = {k: v for k, v in fallos.items() if v}
if malos:
    raise RuntimeError("Bronze no pasó los controles de integridad: "
                       + "; ".join(f"{k}: {v}" for k, v in malos.items()))
print("Los cinco controles de integridad pasaron.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Resumen de la carga
# MAGIC
# MAGIC Las ausencias no son un problema: en 2015 el cuadro de castigos solo existe en marzo, junio,
# MAGIC setiembre y diciembre, porque esa estadística era trimestral.

# COMMAND ----------

display(spark.sql(f"""
SELECT carpeta_extraccion, cuadro,
       count(*)                                          AS pedidos,
       sum(CASE WHEN estado = 'descargado' THEN 1 END)    AS descargados,
       sum(CASE WHEN estado = 'ausente'    THEN 1 END)    AS ausentes,
       sum(CASE WHEN estado = 'fallido'    THEN 1 END)    AS fallidos,
       min(periodo)                                       AS primer_mes,
       max(periodo)                                       AS ultimo_mes,
       sum(celdas_escritas)                               AS celdas
FROM {destino}.`bronze_files`
GROUP BY carpeta_extraccion, cuadro
ORDER BY carpeta_extraccion, cuadro
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Aviso: denominaciones que no resuelven
# MAGIC
# MAGIC Esto **no** falla el notebook, porque normalizar la identidad es trabajo de silver y aquí solo se
# MAGIC mira por adelantado. Si aparece algo, es que la fuente introdujo una etiqueta nueva: hay que
# MAGIC regenerar la tabla de equivalencias con `construir_ref_entities.py` antes de pasar a silver.
# MAGIC
# MAGIC El cruce es **solo por denominación**, nunca por cuadro: una etiqueta vista en un cuadro puede
# MAGIC aparecer mañana en otro y sigue designando a la misma entidad.
# MAGIC
# MAGIC El filtro reconoce las tres siglas y, además, las dos formas escritas enteras: `^Caja Municipal de`,
# MAGIC que es como C-1101 nombra a la CMCP Lima, y `^TOTAL (CAJAS|CM)`, que son los dos agregados. No basta
# MAGIC con buscar `cmac`: comprobado sobre la extracción completa, ese filtro solo ve 26 de las 31
# MAGIC denominaciones. Los anclajes evitan a la vez los falsos positivos de `TOTAL ACTIVO` y de los títulos
# MAGIC que acaban en «por Caja Municipal».

# COMMAND ----------

try:
    display(spark.sql(f"""
    WITH candidatas AS (
      SELECT DISTINCT regexp_replace(trim(valor), '\\\\s+', ' ') AS denominacion
      FROM {destino}.`bronze_cells`
      WHERE tipo = 'texto' AND length(trim(valor)) BETWEEN 3 AND 60
        AND regexp_like(valor, '(?i)(cmac|cmcp|crac)|^Caja Municipal de|^TOTAL (CAJAS|CM)')
    )
    SELECT c.denominacion
    FROM candidatas c
    LEFT ANTI JOIN {destino}.`ref_entities` r ON c.denominacion = r.denominacion
    ORDER BY 1
    """))
except Exception as e:
    print(f"No se pudo cruzar contra ref_entities ({type(e).__name__}). "
          f"Cárgala desde la PC: python referencia/cargar_referencia.py")

# COMMAND ----------

print("Bronze cargado.")
print("Siguiente paso, desde la PC, para dejar el Volume vacío:")
print("  python extractor/limpiar_volume.py --carpeta <AAAA-MM-DD_HHMMSS>")
