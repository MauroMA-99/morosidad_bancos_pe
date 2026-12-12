# Databricks notebook source
# MAGIC %md
# MAGIC # 00 · Preparación
# MAGIC
# MAGIC Crea lo mínimo que el proyecto necesita tener en Databricks antes de que exista ningún dato:
# MAGIC un **esquema** y un **Volume**.
# MAGIC
# MAGIC Aquí no hay entradas ni salidas de datos, porque **no pasa ningún dato por este notebook**.
# MAGIC Solo deja creada la estructura, vacía, para que exista antes que nada. Por eso se puede
# MAGIC repetir las veces que haga falta sin consecuencias.
# MAGIC
# MAGIC - **Qué lee:** nada.
# MAGIC - **Qué deja creado:** dos recipientes **vacíos**.
# MAGIC   - esquema `workspace.morosidad` — donde vivirán todas las tablas del proyecto. Las capas
# MAGIC     conviven en un solo esquema, con el nombre de la capa como prefijo de la tabla
# MAGIC     (`bronze_*`, `silver_*`, `gold_*`), en vez de un esquema por capa.
# MAGIC   - Volume `workspace.morosidad.landing`, en `/Volumes/workspace/morosidad/landing` — la
# MAGIC     única vía por la que un archivo puede entrar en Databricks: la plataforma no lee el
# MAGIC     disco de la PC, y Free Edition no admite ubicaciones de almacenamiento propias.
# MAGIC - **Idempotente:** se puede ejecutar las veces que haga falta; si ya existen, no cambia nada.
# MAGIC - **Orden:** se ejecuta una vez, antes que ningún otro notebook.
# MAGIC
# MAGIC El Volume es **tránsito, no almacén**. Lo que se deposite en él se borra en cuanto esté
# MAGIC cargado en las tablas: lo que persiste en la plataforma son las tablas, y los archivos viven
# MAGIC en la PC. Por eso aquí se crea vacío, y lo normal es que vuelva a estarlo.

# COMMAND ----------

# Parámetros del notebook: catálogo, esquema y Volume (los valores por defecto son los del proyecto)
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
print(f"Esquema: {catalogo}.{esquema}")
print(f"Volume:  {catalogo}.{esquema}.{volume}  ->  {ruta_volume}")

# COMMAND ----------

# Crea el esquema donde vivirán todas las tablas del proyecto (si ya existe, no hace nada)
spark.sql(f"""
    CREATE SCHEMA IF NOT EXISTS `{catalogo}`.`{esquema}`
    COMMENT 'Deterioro financiero de las cajas municipales del Perú, con la estadística mensual de la SBS. Contiene las capas bronze, silver y gold del proceso.'
""")

# CREATE ... IF NOT EXISTS no toca el comentario de algo que ya existe, así que el texto se
# vuelve a poner aparte: si no, una corrección de la descripción nunca llegaría al catálogo.
spark.sql(f"COMMENT ON SCHEMA `{catalogo}`.`{esquema}` IS 'Deterioro financiero de las cajas municipales del Perú, con la estadística mensual de la SBS. Contiene las capas bronze, silver y gold del proceso.'")

# COMMAND ----------

# Crea el Volume por donde entrarán los archivos (si ya existe, no hace nada).
# Sin EXTERNAL es un Volume gestionado, así que no lleva LOCATION.
spark.sql(f"""
    CREATE VOLUME IF NOT EXISTS `{catalogo}`.`{esquema}`.`{volume}`
    COMMENT 'Tránsito de carga, no almacén: una carpeta por extracción (AAAA-MM-DD_HHMMSS) con manifiesto.json y celdas/*.csv. Se vacía en cuanto su contenido está cargado en las tablas.'
""")

spark.sql(f"COMMENT ON VOLUME `{catalogo}`.`{esquema}`.`{volume}` IS 'Tránsito de carga, no almacén: una carpeta por extracción (AAAA-MM-DD_HHMMSS) con manifiesto.json y celdas/*.csv. Se vacía en cuanto su contenido está cargado en las tablas.'")

# COMMAND ----------

# Comprueba que el Volume existe: debe aparecer una fila con el nombre
display(spark.sql(f"SHOW VOLUMES IN `{catalogo}`.`{esquema}`"))

# COMMAND ----------

# Muestra lo que ya hay en el Volume: una carpeta por extracción y, dentro, los archivos
def listar(ruta, nivel=0, max_nivel=1):
    for f in dbutils.fs.ls(ruta):
        es_carpeta = f.name.endswith("/")
        print("  " * nivel + f.name + ("" if es_carpeta else f"  ({f.size:,} bytes)"))
        if es_carpeta and nivel < max_nivel:
            listar(f.path, nivel + 1, max_nivel)


# (celda solo informativa: si el listado falla no afecta a lo ya creado; revisa el Volume en Catalog)
try:
    if dbutils.fs.ls(ruta_volume):
        listar(ruta_volume)
    else:
        print("El Volume está vacío: aún no se ha subido ninguna extracción.")
        print("En tu PC: python extractor/extraer_sbs.py  y luego  python extractor/subir_a_volume.py")
except Exception as e:
    print(f"No se pudo listar {ruta_volume}: {type(e).__name__}. Revísalo en Catalog > {catalogo} > {esquema} > {volume}.")

# COMMAND ----------

# Resumen y siguiente paso
print(f"Listo. Esquema {catalogo}.{esquema} y Volume {ruta_volume} preparados.")
print("Siguiente paso: subir una extracción desde la PC con subir_a_volume.py.")
