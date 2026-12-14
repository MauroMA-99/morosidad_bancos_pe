# Databricks notebook source

# COMMAND ----------

# MAGIC %md
# MAGIC # Exploración de bronze — los problemas de la fuente, a la vista
# MAGIC
# MAGIC Este notebook **no forma parte de la cadena** `00 → 01 → 02 → 03`, y por eso lleva el 90: no
# MAGIC escribe ninguna tabla y el Job no lo ejecuta. Su trabajo es otro, y es el que suele faltar en un
# MAGIC proyecto de datos: **enseñar en qué estado llega la fuente** y, al lado de cada problema, dónde se
# MAGIC resuelve.
# MAGIC
# MAGIC Se ejecuta sobre `bronze_cells` y `bronze_files`, que son fieles: no interpretan nada. Eso es
# MAGIC precisamente lo que permite medir los defectos, porque una capa que ya los hubiera corregido no
# MAGIC podría mostrarlos.
# MAGIC
# MAGIC ## Cómo leerlo
# MAGIC
# MAGIC Cada sección tiene la misma forma: **el problema**, la evidencia, y **cómo se resuelve**. Catorce
# MAGIC de estos hallazgos están documentados en `PROYECTO_INVESTIGACION.md`; aquí se ven.
# MAGIC
# MAGIC Una nota sobre las figuras. Usan **un solo color** —azul— cuando lo que se compara son magnitudes,
# MAGIC porque una paleta de varios colores en ese caso solo añade ruido. El segundo color aparece
# MAGIC únicamente donde algo está mal o requiere atención, y **nunca va solo**: lleva siempre su rótulo
# MAGIC o su leyenda, de modo que la figura siga leyéndose sin distinguir colores.

# COMMAND ----------

dbutils.widgets.text("catalogo", "workspace", "Catálogo")
dbutils.widgets.text("esquema", "morosidad", "Esquema")

# COMMAND ----------

import re

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np

catalogo = dbutils.widgets.get("catalogo").strip()
esquema = dbutils.widgets.get("esquema").strip()
for etiqueta, valor in (("catalogo", catalogo), ("esquema", esquema)):
    if not re.fullmatch(r"[a-z0-9_]+", valor):
        raise ValueError(f"El widget '{etiqueta}' solo admite minúsculas, números y '_' (recibido: {valor!r})")
destino = f"`{catalogo}`.`{esquema}`"

faltan = [t for t in ("bronze_cells", "bronze_files")
          if not spark.catalog.tableExists(f"{catalogo}.{esquema}.{t}")]
if faltan:
    raise RuntimeError(f"No existen {', '.join(faltan)} en {catalogo}.{esquema}. "
                       f"Las crea el notebook 01_bronze.")

# Fichas de color. Una sola serie va en AZUL; ROJO solo marca lo que está mal, y siempre
# acompañado de su rótulo. Los grises son cuadrícula y tinta, nunca datos.
AZUL, NARANJA, ROJO = "#257de0", "#f47230", "#dc3c3d"
TINTA, TINTA_2 = "#191919", "#666666"
REJILLA, EJE, VACIO = "#e7e7e7", "#c2c2c2", "#efefef"

mpl.rcParams.update({
    "figure.facecolor": "white", "axes.facecolor": "white",
    "font.family": "sans-serif",
    "font.sans-serif": ["Segoe UI", "DejaVu Sans", "Arial"],
    "text.color": TINTA, "axes.labelcolor": TINTA_2, "axes.titlecolor": TINTA,
    "xtick.color": TINTA_2, "ytick.color": TINTA_2,
    "axes.edgecolor": EJE, "grid.color": REJILLA, "grid.linewidth": 0.8,
    "axes.titlesize": 12, "axes.titleweight": "semibold", "font.size": 9.5,
    "axes.spines.top": False, "axes.spines.right": False,
    "figure.dpi": 110, "savefig.bbox": "tight",
})


def mil(n):
    """Separador de miles a la española: 981 694, no 981,694."""
    return f"{n:,}".replace(",", "\u202f")


def limpiar(ax, eje="x", rejilla=True):
    """Deja los ejes recesivos: el dato manda, la cuadrícula acompaña."""
    if rejilla:
        ax.grid(axis=eje, zorder=0)
    ax.set_axisbelow(True)
    for lado in ("left", "bottom"):
        ax.spines[lado].set_linewidth(0.8)


print(f"Explorando {catalogo}.{esquema}")
print(f"  bronze_files: {spark.table(f'{catalogo}.{esquema}.bronze_files').count():,} filas")
print(f"  bronze_cells: {spark.table(f'{catalogo}.{esquema}.bronze_cells').count():,} filas")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1 · Los cuatro cuadros no pesan lo mismo, ni de lejos
# MAGIC
# MAGIC **El problema.** «Cuatro cuadros» suena a cuatro cosas comparables, y no lo son. Si se dimensiona
# MAGIC el trabajo contando cuadros, se dimensiona mal.

# COMMAND ----------

peso = spark.sql(f"""
SELECT cuadro, count(*) AS celdas, count(DISTINCT hoja) AS hojas,
       count(DISTINCT periodo) AS meses
FROM {destino}.`bronze_cells` GROUP BY cuadro ORDER BY celdas DESC
""").toPandas()
display(peso)

fig, ax = plt.subplots(figsize=(7.4, 2.9))
y = np.arange(len(peso))[::-1]
ax.barh(y, peso["celdas"], height=0.55, color=AZUL, zorder=3)
total = peso["celdas"].sum()
for yi, n in zip(y, peso["celdas"]):
    ax.text(n + total * 0.012, yi, f"{mil(n)}  ({n / total:.0%})",
            va="center", fontsize=9, color=TINTA_2)
ax.set_yticks(y, peso["cuadro"])
ax.set_xlim(0, peso["celdas"].max() * 1.30)
ax.set_xticks([])
ax.spines["bottom"].set_visible(False)
ax.set_title("Celdas en bronze_cells, por cuadro")
limpiar(ax, rejilla=False)
plt.show()

print(f"C-1101 aporta el {peso.iloc[0]['celdas'] / total:.0%} de todas las celdas del proyecto.")

# COMMAND ----------

# MAGIC %md
# MAGIC **Cómo se resuelve.** No se «resuelve»: se tiene en cuenta. `C-1101` trae **dos hojas** —balance y
# MAGIC estado de resultados— y un balance entero de más de 160 filas, así que concentra nueve de cada diez
# MAGIC celdas. Es también el cuadro de geometría más complicada, de modo que el esfuerzo de la capa silver
# MAGIC se reparte igual de desigual que las celdas.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2 · Ocho archivos no existen, y eso es lo correcto
# MAGIC
# MAGIC **El problema.** El extractor pidió 568 archivos y la fuente entregó 560. Ocho `404`. Un extractor
# MAGIC que trate todo `404` como un fallo daría la extracción por defectuosa; uno que los ignore perdería
# MAGIC los fallos de verdad. Hay que saber **cuáles** faltan.

# COMMAND ----------

cob = spark.sql(f"""
SELECT cuadro, periodo, estado, frecuencia
FROM {destino}.`bronze_files` ORDER BY cuadro, periodo
""").toPandas()

cuadros = sorted(cob["cuadro"].unique())
periodos = sorted(cob["periodo"].unique())
ix = {p: i for i, p in enumerate(periodos)}
malla = np.zeros((len(cuadros), len(periodos)))
for _, r in cob.iterrows():
    malla[cuadros.index(r["cuadro"]), ix[r["periodo"]]] = 1 if r["estado"] == "descargado" else 0

fig, ax = plt.subplots(figsize=(13, 2.3))
ax.imshow(malla, aspect="auto", interpolation="nearest",
          cmap=mpl.colors.ListedColormap([VACIO, AZUL]), vmin=0, vmax=1)
ax.set_yticks(range(len(cuadros)), cuadros)
marcas = [i for i, p in enumerate(periodos) if p.endswith("-01")]
ax.set_xticks(marcas, [periodos[i][:4] for i in marcas])
ax.set_xticks(range(len(periodos)), minor=True)
ax.tick_params(which="minor", length=2, color=EJE)
for s in ax.spines.values():
    s.set_visible(False)
ax.set_title("Un archivo por cuadro y mes · azul = descargado, "
             "gris con × = ausente (HTTP 404)")
# Marca directa de las ausencias: el color no lleva solo la información
for i, j in zip(*np.where(malla == 0)):
    ax.plot(j, i, marker="x", ms=4.5, mew=1.4, color=ROJO, zorder=5)
plt.show()

display(spark.sql(f"""
SELECT cuadro, periodo, estado, motivo
FROM {destino}.`bronze_files` WHERE estado <> 'descargado' ORDER BY cuadro, periodo
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC **Cómo se resuelve.** Las ocho ausencias están en la misma franja: `C-1253` entre enero y noviembre
# MAGIC de 2015, salvo marzo, junio, setiembre y diciembre. No es un hueco, es que **esa estadística era
# MAGIC trimestral** y pasó a mensual en enero de 2016. El extractor no las descarta: escribe una fila en
# MAGIC `bronze_files` con `estado = 'ausente'` y su motivo, de modo que la ausencia es un dato y no un
# MAGIC silencio. La consecuencia de fondo se ve en la sección 9.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3 · La extensión del archivo miente
# MAGIC
# MAGIC **El problema.** Los 560 archivos llegan con extensión `.XLS`. Dos **no son** `.XLS`: son XLSX con
# MAGIC la extensión equivocada. Dos de 560 es el peor caso posible, porque un extractor que decida el
# MAGIC lector por la extensión funciona 558 veces.

# COMMAND ----------

display(spark.sql(f"""
SELECT formato_real, count(*) AS archivos,
       concat_ws(', ', sort_array(collect_set(CASE WHEN formato_real = 'xlsx'
            THEN concat(cuadro, ' ', periodo) END))) AS cuales
FROM {destino}.`bronze_files` WHERE estado = 'descargado'
GROUP BY formato_real ORDER BY archivos DESC
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC **Cómo se resuelve.** El extractor reconoce el formato por **los primeros dos bytes** del archivo:
# MAGIC `PK` es un ZIP, y un XLSX es un ZIP. La extensión no se consulta nunca. Además `openpyxl` rechaza
# MAGIC el archivo por su nombre, así que se le entrega el contenido en memoria y no la ruta. El formato
# MAGIC que se reconoció queda escrito en `bronze_files.formato_real`, que es lo que hace comprobable esta
# MAGIC sección.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4 · La fila del encabezado se mueve
# MAGIC
# MAGIC **El problema.** No hay una fila fija donde empiecen los datos. En el cuadro de indicadores los
# MAGIC nombres de entidad están en la fila 4 en 124 archivos y en la 3 en los otros 18. Cualquier lector
# MAGIC que fije la fila funciona la mayoría de las veces, que es la peor forma de funcionar.

# COMMAND ----------

display(spark.sql(f"""
WITH coincidencias AS (
  SELECT c.cuadro, c.hoja, c.periodo, c.fila, count(*) AS entidades
  FROM {destino}.`bronze_cells` c
  JOIN {destino}.`ref_entities` r
    ON regexp_replace(trim(c.valor), '\\\\s+', ' ') = r.denominacion
  WHERE c.tipo = 'texto'
  GROUP BY c.cuadro, c.hoja, c.periodo, c.fila
), mejor AS (
  SELECT *, row_number() OVER (PARTITION BY cuadro, hoja, periodo
                               ORDER BY entidades DESC, fila) AS rn
  FROM coincidencias
)
SELECT cuadro, hoja, fila AS fila_clave,
       CASE WHEN entidades >= 3 THEN 'transpuesto (entidades en columnas)'
            ELSE 'entidades en filas' END AS geometria,
       count(*) AS archivos
FROM mejor WHERE rn = 1
GROUP BY cuadro, hoja, fila, geometria ORDER BY cuadro, hoja, fila_clave
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC **Cómo se resuelve.** No se fija la fila: **se busca**. La fila clave es aquella donde más celdas
# MAGIC coinciden con una denominación de `ref_entities`. Sobre las 568 hojas no falla en ninguna, y de
# MAGIC paso **deduce la geometría sola**: tres o más denominaciones en la misma fila significa que el
# MAGIC cuadro está transpuesto. Esa es la consulta de arriba, y es la misma que abre `02_silver`.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5 · Treinta y una etiquetas para catorce entidades
# MAGIC
# MAGIC **El problema.** Ninguna caja municipal cambió de nombre en doce años. Aun así la fuente las
# MAGIC escribe de treinta y una maneras distintas, por tres motivos mecánicos: la marca de nota al pie
# MAGIC pegada al nombre (`CMAC Piura 1/`, `CMAC Piura**`, `CMAC Piura /2`), el espaciado interno
# MAGIC (`CMAC⟨22 espacios⟩Arequipa`), y que cada cuadro escribe distinto (`CMCP Lima` frente a
# MAGIC `Caja Municipal de Crédito Popular Lima`). Cruzar por texto exacto perdería filas en silencio.

# COMMAND ----------

etq = spark.sql(f"""
SELECT r.nombre, r.tipo, count(DISTINCT r.denominacion) AS etiquetas
FROM {destino}.`ref_entities` r GROUP BY r.nombre, r.tipo
ORDER BY etiquetas DESC, nombre
""").toPandas()

fig, ax = plt.subplots(figsize=(7.6, 4.6))
y = np.arange(len(etq))[::-1]
ax.barh(y, etq["etiquetas"], height=0.6, color=AZUL, zorder=3)
for yi, n in zip(y, etq["etiquetas"]):
    ax.text(n + 0.08, yi, str(n), va="center", fontsize=9, color=TINTA_2)
ax.set_yticks(y, etq["nombre"])
ax.set_xticks([])
ax.set_xlim(0, etq["etiquetas"].max() * 1.18)
ax.spines["bottom"].set_visible(False)
ax.set_title(f"Cuántas etiquetas distintas usa la fuente para cada entidad\n"
             f"{etq['etiquetas'].sum()} etiquetas para {len(etq)} entidades")
limpiar(ax, rejilla=False)
plt.show()

display(spark.sql(f"""
SELECT nombre, tipo, etiquetas
FROM (
  -- el recuento se calcula aquí dentro y se usa fuera por su nombre: el motor serverless
  -- rechaza repetir count(*) en HAVING y en ORDER BY
  SELECT nombre, tipo, count(*) AS cuantas,
         concat_ws('  ·  ', sort_array(collect_list(denominacion))) AS etiquetas
  FROM {destino}.`ref_entities`
  GROUP BY nombre, tipo
)
WHERE cuantas > 1
ORDER BY cuantas DESC, nombre
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC **Cómo se resuelve.** Con `ref_entities`, una tabla de equivalencias curada a mano que lleva cuatro
# MAGIC columnas y **ninguna dice en qué cuadro ni en qué mes se vio la etiqueta**. Eso es deliberado: si
# MAGIC llevara una columna `cuadro`, el cruce de silver se haría por `(denominacion, cuadro)` y una
# MAGIC etiqueta que apareciera mañana en otro cuadro dejaría de resolverse, sin aviso. La equivalencia es
# MAGIC una propiedad del texto, no del sitio donde salió.
# MAGIC
# MAGIC Y antes de normalizar, silver **colapsa los blancos**, que es lo que convierte `CMAC⟨22 espacios⟩
# MAGIC Arequipa` en `CMAC Arequipa` y permite que el cruce sea por igualdad exacta. Una comparación exacta
# MAGIC falla ruidosamente; una aproximada acierta por casualidad.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6 · El salto de línea dentro de la celda
# MAGIC
# MAGIC **El problema.** Es el hallazgo más instructivo de todos, porque el fallo que provoca es
# MAGIC **silencioso**. Hay celdas cuyo texto contiene un salto de línea: así guarda el Excel un encabezado
# MAGIC de dos renglones (`En Cobranza⏎Judicial`) y así vienen las notas al pie. El extractor las
# MAGIC entrecomilla bien, pero un lector de CSV que no espere eso parte el registro en dos e **inventa
# MAGIC filas sin dar ningún error**.

# COMMAND ----------

salto = spark.sql(f"""
SELECT cuadro,
       count(*) AS celdas_con_salto,
       count(DISTINCT concat(cuadro, periodo, hoja)) AS hojas_afectadas
FROM {destino}.`bronze_cells`
WHERE locate(chr(10), valor) > 0 OR locate(chr(13), valor) > 0
GROUP BY cuadro ORDER BY celdas_con_salto DESC
""").toPandas()
display(salto)

print(f"celdas con salto de línea dentro del valor: {salto['celdas_con_salto'].sum():,}")
display(spark.sql(f"""
SELECT replace(replace(valor, chr(10), '⏎'), chr(13), '') AS valor_con_el_salto_visible,
       concat_ws(', ', sort_array(collect_set(cuadro))) AS cuadros, count(*) AS veces
FROM {destino}.`bronze_cells`
WHERE locate(chr(10), valor) > 0 AND length(valor) < 60
GROUP BY valor ORDER BY veces DESC LIMIT 12
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC **Cómo se resuelve.** Con dos opciones del lector, en `01_bronze`:
# MAGIC
# MAGIC - `multiLine => true`, para que un campo entrecomillado pueda cruzar el fin de línea.
# MAGIC - `escape => '"'`, porque el extractor escribe en RFC 4180, donde la comilla interna se **dobla**
# MAGIC   (`""`), mientras que Spark espera por omisión la barra invertida. Son 24 notas al pie con
# MAGIC   comillas, y entre ellas las de las adquisiciones de CRAC Luren y de Credinka.
# MAGIC
# MAGIC Pero la lección no es la opción, es que **hace falta un control que lo note**. El de `01_bronze`
# MAGIC compara, archivo por archivo, las filas cargadas contra las celdas que anotó el extractor. Sin él
# MAGIC la carga habría terminado «bien» con filas inventadas.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 7 · Todo es texto en bronze, y eso es una decisión
# MAGIC
# MAGIC **El problema.** Una celda del Excel que *parece* un número puede estar guardada como texto, y al
# MAGIC revés. Si la carga convierte por su cuenta, pierde la diferencia y nadie puede comprobarla después.

# COMMAND ----------

tipos = spark.sql(f"""
SELECT tipo, count(*) AS celdas FROM {destino}.`bronze_cells`
GROUP BY tipo ORDER BY celdas DESC
""").toPandas()

fig, ax = plt.subplots(figsize=(7.2, 2.6))
y = np.arange(len(tipos))[::-1]
ax.barh(y, tipos["celdas"], height=0.55, color=AZUL, zorder=3)
tot = tipos["celdas"].sum()
for yi, n in zip(y, tipos["celdas"]):
    ax.text(n + tot * 0.012, yi, mil(n), va="center", fontsize=9, color=TINTA_2)
ax.set_yticks(y, tipos["tipo"])
ax.set_xticks([])
ax.set_xlim(0, tipos["celdas"].max() * 1.22)
ax.spines["bottom"].set_visible(False)
ax.set_title("Cómo guardaba el Excel cada celda · el tipo se anota, no se aplica")
limpiar(ax, rejilla=False)
plt.show()
display(tipos)

# COMMAND ----------

# MAGIC %md
# COMMAND ----------

# Cuatro celdas de un millón son de tipo 'error': la fuente publica ahí un #N/A de Excel.
# Vale la pena saber dónde están, porque un #N/A en el sitio de una cifra sería otra cosa.
display(spark.sql(f"""
SELECT c.cuadro, c.periodo, c.hoja, c.fila, c.columna, c.valor AS codigo_de_error,
       (SELECT count(*) FROM {destino}.`bronze_cells` o
         WHERE o.periodo = c.periodo AND o.cuadro = c.cuadro AND o.hoja = c.hoja
           AND o.columna = c.columna) AS celdas_en_esa_columna
FROM {destino}.`bronze_cells` c
WHERE c.tipo = 'error' ORDER BY c.periodo
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC Las cuatro están en la **misma columna de `C-1301`**, y esa columna no tiene ni cabecera ni
# MAGIC ningún otro dato: es el hueco que dejó CMAC Sullana al desaparecer en julio de 2024, con una
# MAGIC fórmula suelta dentro. Como no es columna de valor, silver no la toca y no hay riesgo de que
# MAGIC una entidad herede el dato de otra. Si un `#N/A` apareciera en el sitio de una cifra real, la
# MAGIC columna sí sería de valor y la celda acabaría en `silver_quarantine` por no convertirse a número.

# COMMAND ----------

# MAGIC %md
# MAGIC **Cómo se resuelve.** Bronze guarda **el valor siempre como texto** y el tipo que tenía en el Excel
# MAGIC en una columna aparte. Un número se escribe con la representación completa del flotante, sin
# MAGIC redondear. La única conversión del extractor es la fecha, porque en el Excel es un número de días
# MAGIC desde el 30/12/1899 y sin resolverlo el dato no significa nada. Convertir es trabajo de silver, que
# MAGIC usa `try_cast` y manda a `silver_quarantine` lo que no se pueda convertir.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 8 · El total publicado no siempre es la suma de sus partes
# MAGIC
# MAGIC **El problema.** En `C-1207` las cinco columnas de situación deben sumar la columna de total. De
# MAGIC 1 960 filas de entidad cuadran 1 954. Los dos incidentes no se ven de ninguna otra manera: los
# MAGIC archivos se descargan, se abren y se transcriben sin el menor síntoma.

# COMMAND ----------

descuadre = spark.sql(f"""
WITH num AS (
  SELECT periodo, hoja, fila, columna, try_cast(valor AS DOUBLE) AS v
  FROM {destino}.`bronze_cells` WHERE cuadro = 'C-1207' AND tipo = 'numero'
), etq AS (
  SELECT periodo, hoja, fila, regexp_replace(trim(valor), '\\\\s+', ' ') AS entidad
  FROM {destino}.`bronze_cells` WHERE cuadro = 'C-1207' AND tipo = 'texto' AND columna = 0
), fila AS (
  SELECT n.periodo, n.hoja, n.fila, e.entidad,
         sum(CASE WHEN n.columna BETWEEN 1 AND 5 THEN n.v END) AS suma_partes,
         max(CASE WHEN n.columna = 6 THEN n.v END) AS total_publicado,
         count(CASE WHEN n.columna BETWEEN 1 AND 6 THEN 1 END) AS cols
  FROM num n JOIN etq e
    ON e.periodo = n.periodo AND e.hoja = n.hoja AND e.fila = n.fila
  GROUP BY n.periodo, n.hoja, n.fila, e.entidad
)
SELECT periodo, entidad,
       round(suma_partes, 3) AS suma_partes, round(total_publicado, 3) AS total_publicado,
       round(total_publicado - suma_partes, 3) AS diferencia
FROM fila
WHERE cols = 6 AND total_publicado <> 0
  AND abs(total_publicado - suma_partes) > abs(total_publicado) * 1e-9
ORDER BY periodo, abs(total_publicado - suma_partes) DESC
""")
display(descuadre)

# COMMAND ----------

# MAGIC %md
# MAGIC **Cómo se resuelve: no se corrige.** Lo revelador es la propagación. En los dos casos la **misma
# MAGIC diferencia, al céntimo**, reaparece en las dos filas de agregado del mismo archivo: eso demuestra
# MAGIC que la fuente construye el total del sistema **sumando los totales publicados** y no los
# MAGIC componentes, de modo que una inconsistencia en una entidad contamina la cifra contra la que se
# MAGIC comparan todas las demás. Corregirlo sería inventarse un dato que la fuente no publica. Silver lo
# MAGIC mide y lo deja anotado; la celda de avisos de `02_silver` muestra esta misma lista.
# MAGIC
# MAGIC La coincidencia que conviene no sobreinterpretar: la mayor de las dos es de **CMAC Sullana**, la
# MAGIC entidad cuyo desenlace es el caso de prueba del proyecto, seis años antes de su liquidación.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 9 · Un cuadro cambia de frecuencia, y lo dice en prosa
# MAGIC
# MAGIC **El problema.** El flujo de castigos es **trimestral en 2015** y mensual desde enero de 2016. Los
# MAGIC cuatro archivos trimestrales no traen fecha de cierre: declaran su período escribiéndolo,
# MAGIC «En el primer trimestre de 2015», y su encabezado dice `FLUJO TRIMESTRAL` donde los mensuales dicen
# MAGIC `FLUJO MENSUAL`. Sumar esas cuatro cifras como si fueran meses **subestimaría los castigos de 2015
# MAGIC en dos tercios**, y nada en los números lo delataría.

# COMMAND ----------

fre = spark.sql(f"""
SELECT periodo, estado, frecuencia, coalesce(celdas_escritas, 0) AS celdas
FROM {destino}.`bronze_files`
WHERE cuadro = 'C-1253' AND periodo < '2017-01' ORDER BY periodo
""").toPandas()

# Una línea de tiempo, no un gráfico de magnitud: todos los archivos traen unas 142 celdas,
# de modo que un eje vertical no diría nada y haría parecer que el tamaño es el tema. Lo que
# hay que leer es qué meses existen y qué frecuencia declara cada uno.
fig, ax = plt.subplots(figsize=(11, 1.9))
x = np.arange(len(fre))
hay = (fre["estado"] == "descargado").to_numpy()
tri = hay & (fre["frecuencia"] == "trimestral").to_numpy()
men = hay & ~tri
ax.axhline(0, color=REJILLA, lw=1.2, zorder=1)
ax.plot(x[men], np.zeros(men.sum()), "o", ms=7, color=AZUL, zorder=4,
        label="declara FLUJO MENSUAL")
ax.plot(x[tri], np.zeros(tri.sum()), "D", ms=8.5, color=NARANJA, zorder=5,
        label="declara FLUJO TRIMESTRAL")
ax.plot(x[~hay], np.zeros((~hay).sum()), "x", ms=7, mew=1.8, color=ROJO, zorder=5,
        label="no existe (HTTP 404)")
for xi in x[tri]:
    ax.annotate(fre["periodo"].iloc[xi], (xi, 0), textcoords="offset points",
                xytext=(0, 12), ha="center", fontsize=8.5, color=TINTA_2)
marcas = [i for i, p in enumerate(fre["periodo"]) if p.endswith(("-01", "-07"))]
ax.set_xticks(marcas, [fre["periodo"].iloc[i] for i in marcas], fontsize=8.5)
ax.set_yticks([])
ax.set_ylim(-0.6, 1.1)
ax.set_xlim(-1, len(fre))
for s in ax.spines.values():
    s.set_visible(False)
ax.set_title("C-1253 · un punto por mes pedido: cuatro archivos en 2015, doce en 2016")
ax.legend(frameon=False, fontsize=8.5, loc="lower center", ncol=3,
          bbox_to_anchor=(0.5, -0.42), labelcolor=TINTA_2, handletextpad=0.4)
plt.show()

display(spark.sql(f"""
SELECT frecuencia, count(*) AS archivos, min(periodo) AS desde, max(periodo) AS hasta
FROM {destino}.`bronze_files`
WHERE cuadro = 'C-1253' AND estado = 'descargado'
GROUP BY frecuencia ORDER BY frecuencia
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC **Cómo se resuelve.** El extractor lee el período que **declara el propio archivo** —número de
# MAGIC serie de Excel en los mensuales, prosa en los trimestrales— y escribe la frecuencia reconocida en
# MAGIC `bronze_files.frecuencia`. Silver la arrastra a cada fila de `silver_series`. Así la capa gold no
# MAGIC puede sumar un trimestre como un mes **por omisión**: tiene que mirar la columna.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 10 · Junio de 2024 trae filas sin etiqueta
# MAGIC
# MAGIC **El problema.** En `C-1101` el concepto de un número es el texto de la columna de etiqueta más
# MAGIC cercana a su izquierda. En 142 meses eso resuelve 914 418 valores. Las excepciones son 90 celdas,
# MAGIC **todas del mismo mes**: filas con números en las columnas de los agregados y sin etiqueta en
# MAGIC ninguna de las cinco columnas de etiqueta de su fila.

# COMMAND ----------

display(spark.sql(f"""
-- Las columnas de etiqueta NO se dan por fijas: se derivan, con la misma regla que usa
-- 02_silver. Una columna de etiqueta tiene texto por debajo del encabezado y no tiene
-- ningún número. Dar por hecho que son las múltiplos de 12 funcionaría con estos datos y
-- sería la clase de suposición que este proyecto no se permite.
WITH con_numeros AS (
  SELECT periodo, hoja, columna
  FROM {destino}.`bronze_cells`
  WHERE cuadro = 'C-1101' AND tipo = 'numero' AND fila > 6
  GROUP BY periodo, hoja, columna
), cols_etiqueta AS (
  SELECT c.periodo, c.hoja, c.columna
  FROM {destino}.`bronze_cells` c
  LEFT ANTI JOIN con_numeros n
    ON n.periodo = c.periodo AND n.hoja = c.hoja AND n.columna = c.columna
  WHERE c.cuadro = 'C-1101' AND c.tipo = 'texto' AND c.fila > 6
  GROUP BY c.periodo, c.hoja, c.columna
), etiquetas AS (
  SELECT c.periodo, c.hoja, c.fila
  FROM {destino}.`bronze_cells` c
  JOIN cols_etiqueta e
    ON e.periodo = c.periodo AND e.hoja = c.hoja AND e.columna = c.columna
  WHERE c.cuadro = 'C-1101' AND c.tipo = 'texto' AND c.fila > 6
  GROUP BY c.periodo, c.hoja, c.fila
), con_numero AS (
  SELECT periodo, hoja, fila, count(*) AS numeros,
         concat_ws(', ', sort_array(collect_set(valor))) AS valores
  FROM {destino}.`bronze_cells`
  WHERE cuadro = 'C-1101' AND tipo = 'numero' AND fila > 6
  GROUP BY periodo, hoja, fila
)
SELECT n.periodo, n.hoja, n.fila, n.numeros, left(n.valores, 40) AS valores
FROM con_numero n
LEFT ANTI JOIN etiquetas e
  ON e.periodo = n.periodo AND e.hoja = n.hoja AND e.fila = n.fila
ORDER BY n.periodo, n.hoja, n.fila
"""))

display(spark.sql(f"""
SELECT periodo, hoja, max(columna) + 1 AS columnas_de_la_hoja
FROM {destino}.`bronze_cells`
WHERE cuadro = 'C-1101' AND periodo BETWEEN '2024-04' AND '2024-09'
GROUP BY periodo, hoja ORDER BY hoja, periodo
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC **Cómo se resuelve: van a cuarentena.** Todos los valores huérfanos son `0.0`, así que no se pierde
# MAGIC ninguna cifra, y la segunda consulta explica el mes: en **julio de 2024 la hoja se estrecha**, de 56
# MAGIC a 52 columnas, porque CMAC Sullana deja de existir al absorberla CMAC Piura. Junio es el último
# MAGIC archivo preparado con la plantilla vieja, y esas filas en blanco parecen el rastro de una
# MAGIC transición hecha a mano sobre la hoja.
# MAGIC
# MAGIC Lo que importa es la decisión: esas 90 celdas **no se descartan**. Van a `silver_quarantine` con su
# MAGIC motivo, su fila y su columna, de manera que la cuenta cierra —914 522 celdas numéricas en la zona de
# MAGIC datos son 914 418 en la serie más 104 en cuarentena— y la anomalía queda disponible para mirarla.

# COMMAND ----------

# MAGIC %md
# MAGIC ## Resumen: cada problema y dónde se resuelve
# MAGIC
# MAGIC | Problema de la fuente | Dónde se resuelve | Qué lo delataría si se rompiera |
# MAGIC | --- | --- | --- |
# MAGIC | La extensión no dice el formato | extractor, por los dos primeros bytes | `formato_real` en `bronze_files` |
# MAGIC | Ocho archivos no existen | extractor: fila con `estado = 'ausente'` | el recuento 568 = 560 + 8 |
# MAGIC | Salto de línea dentro de la celda | `01_bronze`: `multiLine` y `escape` | control de recuento por archivo |
# MAGIC | Comilla doblada en las notas al pie | `01_bronze`: `escape => '"'` | el mismo control |
# MAGIC | La fila del encabezado se mueve | `02_silver`: se busca, no se fija | control de hojas sin geometría |
# MAGIC | Dos geometrías distintas | `02_silver`: se deduce del recuento de denominaciones | el mismo control |
# MAGIC | 31 etiquetas para 14 entidades | `ref_entities`, cruce por denominación sola | filas sin código de entidad |
# MAGIC | Texto que parece número | bronze lo guarda como texto con su tipo; silver usa `try_cast` | cuarentena por conversión |
# MAGIC | Totales que no cuadran | **no se corrigen**: se miden y se anotan | la celda de avisos de `02_silver` |
# MAGIC | Frecuencia trimestral en 2015 | `frecuencia` en `bronze_files`, arrastrada a silver | gold tiene que mirar la columna |
# MAGIC | Filas sin etiqueta en junio de 2024 | `silver_quarantine`, con motivo | la ley de conservación de celdas |
# MAGIC
# MAGIC La columna de la derecha es la que importa. Un problema resuelto sin un control que lo vigile está
# MAGIC resuelto solo hasta el próximo mes que publique la fuente.
