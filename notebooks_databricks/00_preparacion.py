# Databricks notebook source
# MAGIC %md
# MAGIC # 00 · Preparación
# MAGIC
# MAGIC Crea lo mínimo para que el proceso funcione: el **esquema** donde vivirán todas las tablas del proyecto
# MAGIC (`workspace.morosidad`) y el **Volume** `landing`, donde el extractor sube los JSON del BCRP.
# MAGIC
# MAGIC - **Entradas:** ninguna.
# MAGIC - **Salidas:** esquema `workspace.morosidad` y Volume `workspace.morosidad.landing`
# MAGIC   (ruta `/Volumes/workspace/morosidad/landing`).
# MAGIC - **Idempotente:** se puede ejecutar las veces que haga falta; si ya existen, no cambia nada.
# MAGIC - **Orden:** se ejecuta una vez, **antes** de subir la primera extracción.
# MAGIC
# MAGIC Estructura dentro del Volume: `<AAAA-MM-DD_HHMMSS>/lote_N.json` y `<AAAA-MM-DD_HHMMSS>/manifiesto.json`,
# MAGIC con una carpeta por extracción. Las capas bronce, plata y oro conviven en el mismo esquema, con el
# MAGIC nombre de la capa como prefijo de la tabla (`bronce_*`, `plata_*`, `oro_*`).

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

# Crea el esquema donde vivirán las tablas de bronce, plata y oro (si ya existe, no hace nada)
spark.sql(f"""
    CREATE SCHEMA IF NOT EXISTS `{catalogo}`.`{esquema}`
    COMMENT 'Morosidad de la banca peruana (BCRP): cartera atrasada neta / colocaciones netas, %. Contiene las capas bronce, plata y oro del proceso.'
""")

# COMMAND ----------

# Crea el Volume gestionado donde el extractor sube los JSON (si ya existe, no hace nada).
# Sin EXTERNAL es un Volume gestionado, así que no lleva LOCATION.
spark.sql(f"""
    CREATE VOLUME IF NOT EXISTS `{catalogo}`.`{esquema}`.`{volume}`
    COMMENT 'Aterrizaje de los JSON crudos del BCRP que sube el extractor: una carpeta por extracción (AAAA-MM-DD_HHMMSS) con lote_N.json y manifiesto.json.'
""")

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
        print("En tu PC: python extractor/extraer_bcrp.py  y luego  python extractor/subir_a_volume.py")
except Exception as e:
    print(f"No se pudo listar {ruta_volume}: {type(e).__name__}. Revísalo en Catalog > {catalogo} > {esquema} > {volume}.")

# COMMAND ----------

# Resumen y siguiente paso
print(f"Listo. Esquema {catalogo}.{esquema} y Volume {ruta_volume} preparados.")
print("Siguiente paso: subir una extracción desde tu PC (python extractor/subir_a_volume.py)")
print("y después ejecutar el notebook 01_bronce.")
