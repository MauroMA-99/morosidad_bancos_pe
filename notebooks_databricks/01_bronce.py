# Databricks notebook source
# MAGIC %md
# MAGIC # 01 · Bronce
# MAGIC
# MAGIC Carga los JSON del Volume **tal cual**, sin convertir ni limpiar nada, añadiendo columnas de trazabilidad.
# MAGIC
# MAGIC - **Entradas:** `/Volumes/workspace/morosidad/landing/<AAAA-MM-DD_HHMMSS>/lote_N.json` y `manifiesto.json`.
# MAGIC - **Salidas:** `workspace.morosidad.bronce_valores` y `workspace.morosidad.bronce_series`.
# MAGIC - **Idempotente:** usa `CREATE OR REPLACE TABLE`, así que reconstruye las tablas desde cero leyendo
# MAGIC   **todas** las extracciones del Volume. Se puede ejecutar las veces que haga falta.
# MAGIC - **Orden:** después de `00_preparacion` y de subir al menos una extracción.
# MAGIC
# MAGIC ## Por qué hay dos tablas
# MAGIC
# MAGIC El JSON del BCRP **no trae el código de la serie**: solo un nombre largo, y el de BCP llega como
# MAGIC `... - Crédito`. Lo único que une cada valor con su banco es **la posición** dentro del array `values`.
# MAGIC Por eso el extractor escribe un `manifiesto.json` por extracción, que dice qué código y qué banco
# MAGIC corresponde a cada posición. Cada archivo de origen tiene su tabla de bronce, sin cruces:
# MAGIC
# MAGIC | Tabla | Origen | Una fila por |
# MAGIC |---|---|---|
# MAGIC | `bronce_valores` | `lote_N.json` | archivo, mes y posición |
# MAGIC | `bronce_series` | `manifiesto.json` | archivo y posición |
# MAGIC
# MAGIC El cruce de las dos lo hará la capa de plata. Aquí todos los valores quedan como **texto**,
# MAGIC incluidos los `n.d.` y los decimales largos: convertirlos es trabajo de plata.
# MAGIC
# MAGIC ## Nota sobre `_fecha_extraccion`
# MAGIC
# MAGIC Sale del nombre de la carpeta, que el extractor escribe con la hora local del PC. Se guarda sin zona
# MAGIC horaria, así que sirve para trazabilidad y para ordenar extracciones, no para cálculos horarios finos.

# COMMAND ----------

# Parámetros del notebook (los valores por defecto son los del proyecto)
dbutils.widgets.text("catalogo", "workspace", "Catálogo")
dbutils.widgets.text("esquema", "morosidad", "Esquema")
dbutils.widgets.text("volume", "landing", "Volume de aterrizaje")

# COMMAND ----------

# Lee los widgets y valida los nombres (solo minúsculas, números y "_"), porque se usan dentro de sentencias SQL
import re

catalogo = dbutils.widgets.get("catalogo").strip()
esquema = dbutils.widgets.get("esquema").strip()
volume = dbutils.widgets.get("volume").strip()

for etiqueta, valor in (("catalogo", catalogo), ("esquema", esquema), ("volume", volume)):
    if not re.fullmatch(r"[a-z0-9_]+", valor):
        raise ValueError(f"El widget '{etiqueta}' solo admite minúsculas, números y '_' (recibido: {valor!r})")

ruta_volume = f"/Volumes/{catalogo}/{esquema}/{volume}"
print(f"Leyendo de: {ruta_volume}")
print(f"Escribiendo en: {catalogo}.{esquema}.bronce_valores y .bronce_series")

# COMMAND ----------

# Comprueba que hay algo que cargar antes de reemplazar las tablas
try:
    carpetas = [f.name.rstrip("/") for f in dbutils.fs.ls(ruta_volume) if f.name.endswith("/")]
except Exception as e:
    raise RuntimeError(f"No se pudo leer {ruta_volume}. Ejecuta antes el notebook 00_preparacion. ({type(e).__name__})")

if not carpetas:
    raise RuntimeError(f"{ruta_volume} está vacío: sube una extracción desde tu PC con "
                       f"python extractor/subir_a_volume.py")

print(f"Extracciones en el Volume ({len(carpetas)}): {', '.join(sorted(carpetas))}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## bronce_valores
# MAGIC
# MAGIC `read_files` con `multiLine => true`, porque cada `lote_N.json` es **un solo objeto JSON repartido en
# MAGIC muchas líneas** (no es JSON-lines). Se abre en dos pasos: `explode(periods)` da una fila por mes y
# MAGIC `posexplode(values)` da una fila por serie **conservando la posición**, que es lo que luego permite
# MAGIC saber de qué banco es el valor. `series[pos].name` recupera el nombre largo que puso el BCRP.

# COMMAND ----------

spark.sql(f"""
    CREATE OR REPLACE TABLE `{catalogo}`.`{esquema}`.`bronce_valores`
    COMMENT 'Bronce: valores tal cual de los lote_N.json del BCRP. Una fila por archivo, mes y posición. Nada convertido: todo texto, incluidos los n.d.'
    AS
    WITH crudo AS (
      SELECT _metadata.file_path AS _archivo, config.series AS series, periods
      FROM read_files('{ruta_volume}/*/lote_*.json', format => 'json', multiLine => true)
    ),
    por_mes AS (
      SELECT _archivo, series, p.name AS periodo_texto, p.values AS valores
      FROM crudo LATERAL VIEW explode(periods) x AS p
    )
    SELECT
      regexp_extract(_archivo, '([^/]+)/[^/]+$', 1)                                    AS carpeta_extraccion,
      to_timestamp(regexp_extract(_archivo, '([^/]+)/[^/]+$', 1), 'yyyy-MM-dd_HHmmss') AS _fecha_extraccion,
      regexp_extract(_archivo, '([^/]+)$', 1)                                          AS _archivo,
      periodo_texto,
      CAST(pos AS INT)                                                                 AS posicion,
      series[pos].name                                                                 AS nombre_api,
      valor                                                                            AS valor_texto,
      current_timestamp()                                                              AS _cargado_en
    FROM por_mes LATERAL VIEW posexplode(valores) y AS pos, valor
""")

print("bronce_valores reconstruida.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## bronce_series
# MAGIC
# MAGIC Del `manifiesto.json` de cada extracción: qué código y qué banco corresponde a cada posición,
# MAGIC más el periodo que se pidió a la API. Sin esto, los valores de `bronce_valores` no se pueden interpretar.

# COMMAND ----------

spark.sql(f"""
    CREATE OR REPLACE TABLE `{catalogo}`.`{esquema}`.`bronce_series`
    COMMENT 'Bronce: manifiesto de cada extracción. Dice qué código y qué banco corresponde a cada posición de los valores, porque el JSON del BCRP no trae el código.'
    AS
    WITH m AS (
      SELECT _metadata.file_path AS _ruta, fecha_extraccion, carpeta, fuente, periodo_pedido, lotes
      FROM read_files('{ruta_volume}/*/manifiesto.json', format => 'json', multiLine => true)
    )
    SELECT
      carpeta                   AS carpeta_extraccion,
      to_timestamp(fecha_extraccion) AS _fecha_extraccion,
      l.archivo                 AS _archivo,
      CAST(s.posicion AS INT)   AS posicion,
      s.codigo                  AS codigo,
      s.nombre                  AS banco,
      s.nombre_api              AS nombre_api,
      CAST(l.meses AS INT)      AS meses_declarados,
      periodo_pedido.inicio     AS periodo_inicio,
      periodo_pedido.fin        AS periodo_fin,
      fuente                    AS fuente,
      current_timestamp()       AS _cargado_en
    FROM m LATERAL VIEW explode(lotes) a AS l LATERAL VIEW explode(l.series) b AS s
""")

print("bronce_series reconstruida.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Comprobaciones
# MAGIC
# MAGIC Bronce no limpia datos, pero sí debe avisar si la carga está incompleta. Tres controles:
# MAGIC
# MAGIC 1. Las filas de cada archivo deben ser exactamente `meses × series`.
# MAGIC 2. Todo valor debe tener su fila en `bronce_series`; si no, esa extracción se subió sin `manifiesto.json`.
# MAGIC 3. El nombre largo del BCRP debe coincidir en las dos tablas, lo que confirma que la posición está bien alineada.

# COMMAND ----------

# 1. Resumen por extracción y archivo
display(spark.sql(f"""
    SELECT v.carpeta_extraccion, v._archivo, v._fecha_extraccion,
           count(*)                           AS filas,
           count(DISTINCT v.periodo_texto)    AS meses,
           count(DISTINCT v.posicion)         AS series,
           count(DISTINCT v.periodo_texto) * count(DISTINCT v.posicion) AS filas_esperadas,
           CASE WHEN count(*) = count(DISTINCT v.periodo_texto) * count(DISTINCT v.posicion)
                THEN 'OK' ELSE 'REVISAR' END  AS cuadra,
           sum(CASE WHEN v.valor_texto = 'n.d.' THEN 1 ELSE 0 END) AS valores_nd
    FROM `{catalogo}`.`{esquema}`.`bronce_valores` v
    GROUP BY 1, 2, 3
    ORDER BY 1, 2
"""))

# COMMAND ----------

# 2 y 3. Valores sin manifiesto, y desalineación entre posición y nombre. Las dos cifras deben ser 0.
resumen = spark.sql(f"""
    SELECT
      sum(CASE WHEN s.posicion IS NULL THEN 1 ELSE 0 END)                        AS sin_manifiesto,
      sum(CASE WHEN s.posicion IS NOT NULL AND v.nombre_api <> s.nombre_api
               THEN 1 ELSE 0 END)                                                AS nombre_distinto
    FROM `{catalogo}`.`{esquema}`.`bronce_valores` v
    LEFT JOIN `{catalogo}`.`{esquema}`.`bronce_series` s
      ON v.carpeta_extraccion = s.carpeta_extraccion
     AND v._archivo = s._archivo
     AND v.posicion = s.posicion
""").first()

print(f"Valores sin fila en el manifiesto: {resumen['sin_manifiesto']}")
print(f"Valores con nombre distinto al del manifiesto: {resumen['nombre_distinto']}")

if resumen["sin_manifiesto"]:
    raise ValueError("Hay valores sin manifiesto: alguna extracción del Volume no tiene manifiesto.json. "
                     "Vuelve a extraer con el extractor actual y súbela de nuevo.")
if resumen["nombre_distinto"]:
    raise ValueError("El nombre de la serie no coincide con el del manifiesto: la posición está desalineada. "
                     "No sigas a plata hasta revisarlo.")
print("Comprobaciones OK.")

# COMMAND ----------

# Vista previa del cruce que hará la capa de plata (aquí solo para mirar, no se guarda)
display(spark.sql(f"""
    SELECT s.banco, s.codigo, v.periodo_texto, v.valor_texto
    FROM `{catalogo}`.`{esquema}`.`bronce_valores` v
    JOIN `{catalogo}`.`{esquema}`.`bronce_series` s
      ON v.carpeta_extraccion = s.carpeta_extraccion
     AND v._archivo = s._archivo
     AND v.posicion = s.posicion
    WHERE v.periodo_texto IN ('Ene.2015', 'Dic.2017', 'Ene.2018', 'Feb.2026', 'Mar.2026')
    ORDER BY s.banco, v.periodo_texto
"""))

# COMMAND ----------

# Resumen y siguiente paso
filas = spark.table(f"`{catalogo}`.`{esquema}`.`bronce_valores`").count()
series = spark.table(f"`{catalogo}`.`{esquema}`.`bronce_series`").count()
print(f"Listo. bronce_valores: {filas:,} filas | bronce_series: {series:,} filas.")
print("Siguiente paso: notebook 02_plata (convertir el mes español a fecha, el valor a número, "
      "los n.d. a nulo y apartar en cuarentena lo que no pase las reglas).")
