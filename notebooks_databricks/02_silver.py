# Databricks notebook source
# MAGIC %md
# MAGIC # Silver — geometría, tipificado e identidad normalizada
# MAGIC
# MAGIC Entrada: `bronze_cells`, `bronze_files` y `ref_entities`.
# MAGIC Salida: `silver_series` y `silver_quarantine`.
# MAGIC
# MAGIC Bronze guarda una fila por celda sin saber qué significa ninguna. Aquí se interpreta, y toda la
# MAGIC interpretación del proyecto vive en este notebook: dónde está el encabezado, qué columna es una
# MAGIC entidad y qué columna un concepto, qué texto es un número, y a qué entidad canónica corresponde
# MAGIC cada una de las treinta y una denominaciones que usa la fuente.
# MAGIC
# MAGIC ## La regla que no supone posiciones
# MAGIC
# MAGIC Nada aquí fija una fila ni una columna por número, porque ninguna es constante en los 142 meses.
# MAGIC La única cosa que se busca es **la fila donde más celdas coinciden con una denominación de
# MAGIC `ref_entities`**, y de ahí sale todo lo demás, incluida la geometría:
# MAGIC
# MAGIC - **tres o más denominaciones en esa misma fila** ⇒ el cuadro está **transpuesto**: las entidades
# MAGIC   ocupan columnas y los conceptos filas. Es el caso de `C-1301` y de `C-1101`.
# MAGIC - **una sola** ⇒ las **entidades van en filas** y los conceptos en columnas, con encabezado de dos
# MAGIC   niveles. Es el caso de `C-1207` y de `C-1253`.
# MAGIC
# MAGIC Comprobado sobre las 568 hojas de la extracción completa: la regla no falla en ninguna, y acierta
# MAGIC la geometría de los cuatro cuadros sin que haya que decírsela.
# MAGIC
# MAGIC ## Qué no hace
# MAGIC
# MAGIC No renombra conceptos. Las etiquetas llegan con la redacción de la fuente, y decidir que
# MAGIC `Vencidos` significa *cartera vencida* le toca a gold o al analista, no al código. Tampoco corrige
# MAGIC los totales que no cuadran: los mide y los deja anotados.
# MAGIC
# MAGIC Lo que sí hace es **no propagar un subnivel que no reparte nada**. La fila de subniveles de
# MAGIC `C-1207` trae `Hasta 4 meses` bajo `Vencidos` y `Reestruct. y Refinanciados` bajo
# MAGIC `En Cobranza Judicial`, y ninguna de las dos describe su columna: cruzadas contra el balance del
# MAGIC `C-1101`, esas columnas resultan ser **todos** los vencidos y la cobranza judicial entera, en 1533
# MAGIC de 1533 pares entidad·mes. Descartar ese subnivel no es renombrar: es dejar de afirmar algo que la
# MAGIC propia fuente desmiente cuando publica sus indicadores. La regla que lo decide está más abajo, en
# MAGIC la rama con entidades en filas.

# COMMAND ----------

dbutils.widgets.text("catalogo", "workspace", "Catálogo")
dbutils.widgets.text("esquema", "morosidad", "Esquema")

# COMMAND ----------

import re

catalogo = dbutils.widgets.get("catalogo").strip()
esquema = dbutils.widgets.get("esquema").strip()

for etiqueta, valor in (("catalogo", catalogo), ("esquema", esquema)):
    if not re.fullmatch(r"[a-z0-9_]+", valor):
        raise ValueError(f"El widget '{etiqueta}' solo admite minúsculas, números y '_' (recibido: {valor!r})")

destino = f"`{catalogo}`.`{esquema}`"
print(f"Leyendo y escribiendo en {catalogo}.{esquema}")

# COMMAND ----------

# Comprueba que existe todo lo que hace falta ANTES de calcular nada: si falta ref_entities el
# notebook correría entero y produciría una tabla vacía sin decir por qué.
faltan = [t for t in ("bronze_cells", "bronze_files", "ref_entities")
          if not spark.catalog.tableExists(f"{catalogo}.{esquema}.{t}")]
if faltan:
    raise RuntimeError(
        f"No existen estas tablas en {catalogo}.{esquema}: {', '.join(faltan)}. "
        "bronze_cells y bronze_files las crea el notebook 01_bronze; ref_entities y ref_events "
        "se cargan desde la PC con: python referencia/cargar_referencia.py")

for t in ("bronze_cells", "bronze_files", "ref_entities"):
    print(f"  {t}: {spark.table(f'{catalogo}.{esquema}.{t}').count():,} filas")

# COMMAND ----------

# MAGIC %md
# MAGIC ## El texto, normalizado una sola vez
# MAGIC
# MAGIC `CMAC⟨22 espacios⟩Arequipa` y `TOTAL⟎CMAC` son la misma etiqueta que `CMAC Arequipa` y
# MAGIC `TOTAL CMAC`, y el salto de línea dentro del valor es corriente en los encabezados. Colapsar los
# MAGIC blancos aquí, una vez, es lo que permite que el cruce contra `ref_entities` sea por igualdad
# MAGIC exacta y no por parecido: una comparación exacta falla ruidosamente, una aproximada acierta por
# MAGIC casualidad.

# COMMAND ----------

spark.sql(f"""
CREATE OR REPLACE TEMP VIEW celdas AS
SELECT carpeta_extraccion, cuadro, periodo, hoja, fila, columna, valor, tipo,
       regexp_replace(trim(valor), '\\\\s+', ' ') AS texto
FROM {destino}.`bronze_cells`
""")

spark.sql(f"""
CREATE OR REPLACE TEMP VIEW celdas_entidad AS
SELECT c.carpeta_extraccion, c.cuadro, c.periodo, c.hoja, c.fila, c.columna,
       c.texto AS denominacion, r.codigo, r.nombre, r.tipo AS tipo_entidad
FROM celdas c
JOIN {destino}.`ref_entities` r ON c.texto = r.denominacion
WHERE c.tipo = 'texto'
""")

# La fila clave: la que más denominaciones reconocidas tiene. En un cuadro transpuesto es la fila
# del encabezado; en uno con entidades en filas es la primera fila de datos. El empate se rompe por
# la fila más alta, que es la que la fuente usa para el encabezado.
spark.sql("""
CREATE OR REPLACE TEMP VIEW geometria AS
WITH cuenta AS (
  SELECT carpeta_extraccion, cuadro, periodo, hoja, fila, count(*) AS entidades
  FROM celdas_entidad
  GROUP BY carpeta_extraccion, cuadro, periodo, hoja, fila
), ordenado AS (
  SELECT *, row_number() OVER (
      PARTITION BY carpeta_extraccion, cuadro, periodo, hoja
      ORDER BY entidades DESC, fila) AS rn
  FROM cuenta
)
SELECT carpeta_extraccion, cuadro, periodo, hoja,
       fila AS fila_clave, entidades, entidades >= 3 AS transpuesto
FROM ordenado WHERE rn = 1
""")

display(spark.sql("""
SELECT cuadro, hoja, transpuesto, fila_clave, entidades, count(*) AS hojas
FROM geometria GROUP BY 1,2,3,4,5 ORDER BY 1,2,4,5
"""))

# COMMAND ----------

# Control: toda hoja de bronze tiene que haber recibido una geometría. Una hoja sin ninguna
# denominación reconocida no se puede interpretar, y callarlo produciría una serie incompleta.
sin_geometria = spark.sql("""
SELECT c.cuadro, c.periodo, c.hoja
FROM (SELECT DISTINCT carpeta_extraccion, cuadro, periodo, hoja FROM celdas) c
LEFT ANTI JOIN geometria g
  ON  g.carpeta_extraccion = c.carpeta_extraccion AND g.cuadro = c.cuadro
  AND g.periodo = c.periodo AND g.hoja = c.hoja
""").collect()
if sin_geometria:
    raise RuntimeError(
        f"{len(sin_geometria)} hoja(s) sin ninguna denominación reconocible, así que no se puede "
        f"saber dónde está su encabezado: "
        + ", ".join(f"{r['cuadro']} {r['periodo']} {r['hoja']}" for r in sin_geometria[:10])
        + ". Es señal de que la fuente introdujo etiquetas nuevas: regenera la tabla de "
          "equivalencias con python referencia/construir_ref_entities.py")
print(f"Las {spark.table('geometria').count()} hojas tienen geometría.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Rama transpuesta — `C-1301` y `C-1101`
# MAGIC
# MAGIC Las entidades están en la fila clave y los conceptos bajan por una **columna de etiqueta**. La
# MAGIC hoja se parte en bloques puestos uno al lado del otro, con la columna de etiqueta repetida en
# MAGIC cada bloque: dos bloques en `C-1301`, cinco en `C-1101`. En lugar de buscar dónde está el corte,
# MAGIC cada columna se clasifica por lo que contiene:
# MAGIC
# MAGIC - **columna de valor**: tiene números debajo de la fila clave y arrastra una entidad desde su
# MAGIC   izquierda. En `C-1101` tiene además una moneda (`MN`, `ME`, `TOTAL`) en la fila siguiente al
# MAGIC   nombre, porque allí cada entidad ocupa tres columnas y el nombre solo aparece sobre la primera.
# MAGIC - **columna de etiqueta**: tiene texto y no es de valor.
# MAGIC
# MAGIC El concepto de cada número es el texto de la columna de etiqueta **más cercana a su izquierda en
# MAGIC su misma fila**, que es exactamente `last_value(... ignore nulls)` sobre la fila. Así el corte
# MAGIC entre bloques deja de importar: si aparece un tercer bloque el mes que viene, se lee igual.

# COMMAND ----------

# Qué contiene cada columna por debajo de la fila clave
spark.sql("""
CREATE OR REPLACE TEMP VIEW col_contenido AS
SELECT c.carpeta_extraccion, c.cuadro, c.periodo, c.hoja, c.columna,
       max(CASE WHEN c.tipo = 'numero' THEN 1 ELSE 0 END) AS tiene_numero,
       max(CASE WHEN c.tipo = 'texto'  THEN 1 ELSE 0 END) AS tiene_texto
FROM celdas c
JOIN geometria g
  ON  g.carpeta_extraccion = c.carpeta_extraccion AND g.cuadro = c.cuadro
  AND g.periodo = c.periodo AND g.hoja = c.hoja
WHERE g.transpuesto AND c.fila > g.fila_clave
GROUP BY c.carpeta_extraccion, c.cuadro, c.periodo, c.hoja, c.columna
""")

# La entidad de cada columna, arrastrada desde su izquierda: en C-1101 el nombre solo está sobre la
# primera de las tres columnas de la entidad, de modo que el arrastre es imprescindible, y en C-1301
# es inofensivo porque cada entidad tiene una sola columna.
spark.sql("""
CREATE OR REPLACE TEMP VIEW entidad_por_columna AS
WITH marco AS (
  SELECT DISTINCT carpeta_extraccion, cuadro, periodo, hoja, columna FROM celdas
), en_fila_clave AS (
  SELECT e.carpeta_extraccion, e.cuadro, e.periodo, e.hoja, e.columna,
         e.denominacion, e.codigo, e.nombre, e.tipo_entidad
  FROM celdas_entidad e
  JOIN geometria g
    ON  g.carpeta_extraccion = e.carpeta_extraccion AND g.cuadro = e.cuadro
    AND g.periodo = e.periodo AND g.hoja = e.hoja
  WHERE g.transpuesto AND e.fila = g.fila_clave
)
SELECT m.carpeta_extraccion, m.cuadro, m.periodo, m.hoja, m.columna,
  last_value(h.denominacion, true) OVER (
    PARTITION BY m.carpeta_extraccion, m.cuadro, m.periodo, m.hoja
    ORDER BY m.columna ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS denominacion,
  last_value(h.codigo, true) OVER (
    PARTITION BY m.carpeta_extraccion, m.cuadro, m.periodo, m.hoja
    ORDER BY m.columna ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS codigo,
  last_value(h.nombre, true) OVER (
    PARTITION BY m.carpeta_extraccion, m.cuadro, m.periodo, m.hoja
    ORDER BY m.columna ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS nombre,
  last_value(h.tipo_entidad, true) OVER (
    PARTITION BY m.carpeta_extraccion, m.cuadro, m.periodo, m.hoja
    ORDER BY m.columna ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS tipo_entidad
FROM marco m
LEFT JOIN en_fila_clave h
  ON  h.carpeta_extraccion = m.carpeta_extraccion AND h.cuadro = m.cuadro
  AND h.periodo = m.periodo AND h.hoja = m.hoja AND h.columna = m.columna
""")

# La moneda, solo en C-1101: está en la fila siguiente a los nombres
spark.sql("""
CREATE OR REPLACE TEMP VIEW moneda_por_columna AS
SELECT c.carpeta_extraccion, c.cuadro, c.periodo, c.hoja, c.columna, c.texto AS moneda
FROM celdas c
JOIN geometria g
  ON  g.carpeta_extraccion = c.carpeta_extraccion AND g.cuadro = c.cuadro
  AND g.periodo = c.periodo AND g.hoja = c.hoja
WHERE g.transpuesto AND c.cuadro = 'C-1101'
  AND c.fila = g.fila_clave + 1 AND c.tipo = 'texto'
""")

spark.sql("""
CREATE OR REPLACE TEMP VIEW columnas AS
SELECT t.carpeta_extraccion, t.cuadro, t.periodo, t.hoja, t.columna,
       t.tiene_numero, t.tiene_texto,
       e.denominacion, e.codigo, e.nombre, e.tipo_entidad, mo.moneda,
       (t.tiene_numero = 1 AND e.codigo IS NOT NULL
        AND (t.cuadro <> 'C-1101' OR mo.moneda IS NOT NULL)) AS es_valor
FROM col_contenido t
LEFT JOIN entidad_por_columna e
  ON  e.carpeta_extraccion = t.carpeta_extraccion AND e.cuadro = t.cuadro
  AND e.periodo = t.periodo AND e.hoja = t.hoja AND e.columna = t.columna
LEFT JOIN moneda_por_columna mo
  ON  mo.carpeta_extraccion = t.carpeta_extraccion AND mo.cuadro = t.cuadro
  AND mo.periodo = t.periodo AND mo.hoja = t.hoja AND mo.columna = t.columna
""")

display(spark.sql("""
SELECT cuadro, hoja,
       count(*) AS columnas,
       sum(CASE WHEN es_valor THEN 1 ELSE 0 END) AS de_valor,
       sum(CASE WHEN NOT es_valor AND tiene_texto = 1 THEN 1 ELSE 0 END) AS de_etiqueta
FROM columnas GROUP BY 1,2 ORDER BY 1,2
"""))

# COMMAND ----------

# El número y su etiqueta se mezclan en un solo flujo ordenado por columna dentro de la fila, y el
# arrastre de la etiqueta resuelve «la más cercana a mi izquierda» sin saber dónde está el bloque.
spark.sql("""
CREATE OR REPLACE TEMP VIEW etiquetas_transpuesto AS
SELECT c.carpeta_extraccion, c.cuadro, c.periodo, c.hoja, c.fila, c.columna, c.texto
FROM celdas c
JOIN columnas k
  ON  k.carpeta_extraccion = c.carpeta_extraccion AND k.cuadro = c.cuadro
  AND k.periodo = c.periodo AND k.hoja = c.hoja AND k.columna = c.columna
JOIN geometria g
  ON  g.carpeta_extraccion = c.carpeta_extraccion AND g.cuadro = c.cuadro
  AND g.periodo = c.periodo AND g.hoja = c.hoja
WHERE c.tipo = 'texto' AND NOT k.es_valor AND k.tiene_texto = 1 AND c.fila > g.fila_clave
""")

spark.sql("""
CREATE OR REPLACE TEMP VIEW valores_transpuesto AS
SELECT c.carpeta_extraccion, c.cuadro, c.periodo, c.hoja, c.fila, c.columna,
       c.valor AS crudo, try_cast(c.valor AS DOUBLE) AS valor,
       k.denominacion, k.codigo, k.nombre, k.tipo_entidad, k.moneda
FROM celdas c
JOIN columnas k
  ON  k.carpeta_extraccion = c.carpeta_extraccion AND k.cuadro = c.cuadro
  AND k.periodo = c.periodo AND k.hoja = c.hoja AND k.columna = c.columna
JOIN geometria g
  ON  g.carpeta_extraccion = c.carpeta_extraccion AND g.cuadro = c.cuadro
  AND g.periodo = c.periodo AND g.hoja = c.hoja
WHERE c.tipo = 'numero' AND k.es_valor AND c.fila > g.fila_clave
""")

# El grupo de C-1301 (SOLVENCIA, CALIDAD DE ACTIVOS, ...) es una fila que solo tiene etiqueta y
# ningún número, y manda sobre las filas que vienen debajo hasta el grupo siguiente.
spark.sql("""
CREATE OR REPLACE TEMP VIEW grupo_por_fila AS
WITH marco AS (
  SELECT DISTINCT carpeta_extraccion, cuadro, periodo, hoja, fila FROM celdas
), cabeceras AS (
  SELECT e.carpeta_extraccion, e.cuadro, e.periodo, e.hoja, e.fila, min(e.texto) AS grupo
  FROM etiquetas_transpuesto e
  LEFT ANTI JOIN valores_transpuesto v
    ON  v.carpeta_extraccion = e.carpeta_extraccion AND v.cuadro = e.cuadro
    AND v.periodo = e.periodo AND v.hoja = e.hoja AND v.fila = e.fila
  GROUP BY e.carpeta_extraccion, e.cuadro, e.periodo, e.hoja, e.fila
)
SELECT m.carpeta_extraccion, m.cuadro, m.periodo, m.hoja, m.fila,
  last_value(h.grupo, true) OVER (
    PARTITION BY m.carpeta_extraccion, m.cuadro, m.periodo, m.hoja
    ORDER BY m.fila ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS grupo
FROM marco m
LEFT JOIN cabeceras h
  ON  h.carpeta_extraccion = m.carpeta_extraccion AND h.cuadro = m.cuadro
  AND h.periodo = m.periodo AND h.hoja = m.hoja AND h.fila = m.fila
""")

spark.sql("""
CREATE OR REPLACE TEMP VIEW largo_transpuesto AS
WITH mezcla AS (
  SELECT carpeta_extraccion, cuadro, periodo, hoja, fila, columna,
         texto AS etiqueta, CAST(NULL AS STRING) AS crudo, CAST(NULL AS DOUBLE) AS valor,
         CAST(NULL AS STRING) AS denominacion, CAST(NULL AS STRING) AS codigo,
         CAST(NULL AS STRING) AS nombre, CAST(NULL AS STRING) AS tipo_entidad,
         CAST(NULL AS STRING) AS moneda
  FROM etiquetas_transpuesto
  UNION ALL
  SELECT carpeta_extraccion, cuadro, periodo, hoja, fila, columna,
         CAST(NULL AS STRING) AS etiqueta, crudo, valor,
         denominacion, codigo, nombre, tipo_entidad, moneda
  FROM valores_transpuesto
), arrastrado AS (
  SELECT *,
    last_value(etiqueta, true) OVER (
      PARTITION BY carpeta_extraccion, cuadro, periodo, hoja, fila
      ORDER BY columna ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS concepto
  FROM mezcla
)
SELECT a.carpeta_extraccion, a.cuadro, a.periodo, a.hoja, a.fila, a.columna,
       a.crudo, a.valor, a.denominacion, a.codigo, a.nombre, a.tipo_entidad, a.moneda,
       a.concepto AS concepto_nivel_1,
       CAST(NULL AS STRING) AS concepto_nivel_2,
       gf.grupo
FROM arrastrado a
LEFT JOIN grupo_por_fila gf
  ON  gf.carpeta_extraccion = a.carpeta_extraccion AND gf.cuadro = a.cuadro
  AND gf.periodo = a.periodo AND gf.hoja = a.hoja AND gf.fila = a.fila
WHERE a.valor IS NOT NULL OR a.crudo IS NOT NULL
""")

print(f"rama transpuesta: {spark.table('largo_transpuesto').count():,} valores")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Rama con entidades en filas — `C-1207` y `C-1253`
# MAGIC
# MAGIC Cada fila es una entidad y cada columna un concepto, con **dos niveles de encabezado** y celdas
# MAGIC combinadas en el nivel de arriba, de modo que la etiqueta de grupo solo aparece sobre la primera
# MAGIC columna del grupo. Las dos filas de encabezado tampoco se fijan por número: son las que están por
# MAGIC encima de la primera fila de datos y tienen texto en alguna columna distinta de la cero. En
# MAGIC `C-1207` resultan ser la 4 y la 5; en `C-1253`, la 4 y la 5 también, aunque su primera fila de
# MAGIC datos está una más abajo.
# MAGIC
# MAGIC El nivel de arriba se arrastra a la derecha, porque la celda combinada guarda su texto solo en la
# MAGIC primera columna. El de abajo **no se arrastra**: cuando falta, es que esa columna no tiene
# MAGIC subnivel, y rellenarlo inventaría una distinción que la fuente no hace.
# MAGIC
# MAGIC Y para usarse, el de abajo tiene una condición más: **solo cuenta cuando su etiqueta de arriba
# MAGIC abarca más de una columna**. Si `Vigentes` se reparte entre dos, el subnivel es lo único que las
# MAGIC distingue y hace falta; si `Vencidos` ocupa una sola, la etiqueta de arriba ya identifica la
# MAGIC columna entera y lo que haya debajo no está partiendo nada. La regla mira la estructura, nunca el
# MAGIC texto, y de ahí sale su virtud: descarta los dos subniveles falsos de `C-1207` sin nombrarlos ni
# MAGIC conocerlos, deja intactos los siete de `C-1253` —donde `FLUJO MENSUAL DE CASTIGOS` sí cubre siete
# MAGIC columnas—, sigue valiendo si la SBS reescribe esas etiquetas, y recuperaría el subnivel solo el día
# MAGIC en que pasara a repartir de verdad.

# COMMAND ----------

spark.sql("""
CREATE OR REPLACE TEMP VIEW filas_datos AS
SELECT e.carpeta_extraccion, e.cuadro, e.periodo, e.hoja, e.fila,
       e.denominacion, e.codigo, e.nombre, e.tipo_entidad
FROM celdas_entidad e
JOIN geometria g
  ON  g.carpeta_extraccion = e.carpeta_extraccion AND g.cuadro = e.cuadro
  AND g.periodo = e.periodo AND g.hoja = e.hoja
WHERE NOT g.transpuesto AND e.columna = 0
""")

spark.sql("""
CREATE OR REPLACE TEMP VIEW filas_cabecera AS
WITH primera AS (
  SELECT carpeta_extraccion, cuadro, periodo, hoja, min(fila) AS fila_1
  FROM filas_datos GROUP BY carpeta_extraccion, cuadro, periodo, hoja
), candidatas AS (
  SELECT DISTINCT c.carpeta_extraccion, c.cuadro, c.periodo, c.hoja, c.fila
  FROM celdas c
  JOIN primera p
    ON  p.carpeta_extraccion = c.carpeta_extraccion AND p.cuadro = c.cuadro
    AND p.periodo = c.periodo AND p.hoja = c.hoja
  WHERE c.fila < p.fila_1 AND c.columna >= 1 AND c.tipo = 'texto'
)
SELECT *, row_number() OVER (
    PARTITION BY carpeta_extraccion, cuadro, periodo, hoja ORDER BY fila) AS nivel
FROM candidatas
""")

# Control: si alguna hoja trajera tres niveles de encabezado, quedarse con dos perdería información
# en silencio. Mejor pararse y mirarla.
tres = spark.sql("SELECT cuadro, periodo, hoja, fila FROM filas_cabecera WHERE nivel >= 3").collect()
if tres:
    raise RuntimeError(
        f"{len(tres)} fila(s) de encabezado por encima del segundo nivel, que este notebook no sabe "
        f"leer: " + ", ".join(f"{r['cuadro']} {r['periodo']} {r['hoja']} fila {r['fila']}" for r in tres[:10]))

spark.sql("""
CREATE OR REPLACE TEMP VIEW concepto_por_columna AS
WITH marco AS (
  SELECT DISTINCT carpeta_extraccion, cuadro, periodo, hoja, columna FROM celdas
), nivel_1 AS (
  SELECT c.carpeta_extraccion, c.cuadro, c.periodo, c.hoja, c.columna, c.texto
  FROM celdas c JOIN filas_cabecera h
    ON  h.carpeta_extraccion = c.carpeta_extraccion AND h.cuadro = c.cuadro
    AND h.periodo = c.periodo AND h.hoja = c.hoja AND h.fila = c.fila AND h.nivel = 1
  WHERE c.tipo = 'texto' AND c.columna >= 1
), nivel_2 AS (
  SELECT c.carpeta_extraccion, c.cuadro, c.periodo, c.hoja, c.columna, c.texto
  FROM celdas c JOIN filas_cabecera h
    ON  h.carpeta_extraccion = c.carpeta_extraccion AND h.cuadro = c.cuadro
    AND h.periodo = c.periodo AND h.hoja = c.hoja AND h.fila = c.fila AND h.nivel = 2
  WHERE c.tipo = 'texto' AND c.columna >= 1
), propagado AS (
  SELECT m.carpeta_extraccion, m.cuadro, m.periodo, m.hoja, m.columna,
    last_value(a.texto, true) OVER (
      PARTITION BY m.carpeta_extraccion, m.cuadro, m.periodo, m.hoja
      ORDER BY m.columna ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS nivel_1,
    b.texto AS nivel_2
  FROM marco m
  LEFT JOIN nivel_1 a
    ON  a.carpeta_extraccion = m.carpeta_extraccion AND a.cuadro = m.cuadro
    AND a.periodo = m.periodo AND a.hoja = m.hoja AND a.columna = m.columna
  LEFT JOIN nivel_2 b
    ON  b.carpeta_extraccion = m.carpeta_extraccion AND b.cuadro = m.cuadro
    AND b.periodo = m.periodo AND b.hoja = m.hoja AND b.columna = m.columna
)
-- Un subnivel solo distingue algo si su etiqueta de arriba se reparte entre varias columnas. Si
-- ocupa una sola, lo de abajo no parte nada y no se propaga; se guarda en nivel_2_fuente para
-- poder contarlo después, y no entra en silver_series.
SELECT carpeta_extraccion, cuadro, periodo, hoja, columna, nivel_1,
  CASE WHEN count(*) OVER (
         PARTITION BY carpeta_extraccion, cuadro, periodo, hoja, nivel_1) > 1
       THEN nivel_2 END AS nivel_2,
  nivel_2 AS nivel_2_fuente
FROM propagado
""")

spark.sql("""
CREATE OR REPLACE TEMP VIEW largo_filas AS
SELECT c.carpeta_extraccion, c.cuadro, c.periodo, c.hoja, c.fila, c.columna,
       c.valor AS crudo, try_cast(c.valor AS DOUBLE) AS valor,
       d.denominacion, d.codigo, d.nombre, d.tipo_entidad,
       CAST(NULL AS STRING) AS moneda,
       k.nivel_1 AS concepto_nivel_1, k.nivel_2 AS concepto_nivel_2, k.nivel_2_fuente,
       CAST(NULL AS STRING) AS grupo
FROM celdas c
JOIN filas_datos d
  ON  d.carpeta_extraccion = c.carpeta_extraccion AND d.cuadro = c.cuadro
  AND d.periodo = c.periodo AND d.hoja = c.hoja AND d.fila = c.fila
JOIN concepto_por_columna k
  ON  k.carpeta_extraccion = c.carpeta_extraccion AND k.cuadro = c.cuadro
  AND k.periodo = c.periodo AND k.hoja = c.hoja AND k.columna = c.columna
WHERE c.tipo = 'numero' AND c.columna >= 1
""")

print(f"rama con entidades en filas: {spark.table('largo_filas').count():,} valores")

# COMMAND ----------

# MAGIC %md
# MAGIC ## `silver_series`
# MAGIC
# MAGIC Una fila por (entidad, concepto, período). Lleva `fila` y `columna` para poder volver a la celda
# MAGIC exacta de bronze de la que salió, `denominacion` con el texto original junto al código canónico
# MAGIC —para no perder de vista cuál de las treinta y una etiquetas se vio—, y `es_agregado` ya resuelto,
# MAGIC porque sumar los agregados oficiales junto a las entidades es el error más fácil de cometer aquí.

# COMMAND ----------

spark.sql(f"""
CREATE OR REPLACE TABLE {destino}.`silver_series` (
  carpeta_extraccion STRING  COMMENT 'carpeta de la extracción de la que viene el dato',
  cuadro             STRING  COMMENT 'código del cuadro de la SBS',
  periodo            STRING  COMMENT 'mes pedido, AAAA-MM',
  fecha_cierre       DATE    COMMENT 'cierre que declara el propio archivo, no el mes pedido',
  frecuencia         STRING  COMMENT 'mensual o trimestral; C-1253 es trimestral en 2015',
  hoja               STRING  COMMENT 'hoja del Excel: bg_cm y gyp_cm son las dos de C-1101',
  entidad_codigo     STRING  COMMENT 'identificador canónico de la entidad',
  entidad_nombre     STRING  COMMENT 'nombre legible de la entidad',
  entidad_tipo       STRING  COMMENT 'cmac, cmcp o agregado',
  es_agregado        BOOLEAN COMMENT 'TRUE en los dos totales oficiales: nunca se suman con las entidades',
  denominacion       STRING  COMMENT 'la etiqueta de la fuente con los blancos colapsados; el texto literal, con sus 22 espacios o su salto de línea, sigue en bronze_cells en la misma fila y columna',
  concepto_nivel_1   STRING  COMMENT 'concepto con la redacción de la fuente, sin renombrar ni mapear; solo con los blancos colapsados',
  concepto_nivel_2   STRING  COMMENT 'subnivel del encabezado, solo cuando reparte un concepto entre varias columnas; NULL si el concepto ocupa una sola columna, porque entonces el subnivel no parte nada, y NULL también si el cuadro no tiene subniveles. El texto descartado sigue en bronze_cells, en la misma fila y columna',
  grupo              STRING  COMMENT 'sección del cuadro (SOLVENCIA, CALIDAD DE ACTIVOS...), solo C-1301',
  moneda             STRING  COMMENT 'MN, ME o TOTAL; solo C-1101, que separa moneda',
  valor              DOUBLE  COMMENT 'el número, sin redondear ni reescalar',
  fila               INT     COMMENT 'fila de origen en la hoja, para volver a bronze_cells',
  columna            INT     COMMENT 'columna de origen en la hoja',
  cargado_en         TIMESTAMP COMMENT 'cuándo corrió este notebook'
)
COMMENT 'Silver: una fila por entidad, concepto y período. Geometría resuelta, valores tipificados e identidad normalizada contra ref_entities. Los conceptos conservan la redacción de la fuente.'
""")

spark.sql(f"""
INSERT INTO {destino}.`silver_series`
WITH todo AS (
  SELECT * FROM largo_transpuesto
  UNION ALL
  SELECT carpeta_extraccion, cuadro, periodo, hoja, fila, columna, crudo, valor,
         denominacion, codigo, nombre, tipo_entidad, moneda,
         concepto_nivel_1, concepto_nivel_2, grupo
  FROM largo_filas
)
SELECT t.carpeta_extraccion, t.cuadro, t.periodo,
       try_to_date(a.periodo_declarado) AS fecha_cierre,
       a.frecuencia, t.hoja,
       t.codigo, t.nombre, t.tipo_entidad, t.tipo_entidad = 'agregado' AS es_agregado,
       t.denominacion, t.concepto_nivel_1, t.concepto_nivel_2, t.grupo, t.moneda,
       t.valor, CAST(t.fila AS INT), CAST(t.columna AS INT),
       current_timestamp() AS cargado_en
FROM todo t
LEFT JOIN {destino}.`bronze_files` a
  ON  a.carpeta_extraccion = t.carpeta_extraccion
  AND a.cuadro = t.cuadro AND a.periodo = t.periodo
WHERE t.valor IS NOT NULL AND t.concepto_nivel_1 IS NOT NULL
""")

print(f"silver_series: {spark.table(f'{catalogo}.{esquema}.silver_series').count():,} filas")

# COMMAND ----------

# MAGIC %md
# MAGIC ## `silver_quarantine`
# MAGIC
# MAGIC Lo que no se pudo resolver **no se descarta**: va aquí con su motivo y su celda de origen. Una fila
# MAGIC descartada en silencio es un dato perdido que nadie echa en falta; una fila en cuarentena es una
# MAGIC pregunta con dirección postal. Tres motivos la traen aquí: un número que no se pudo convertir, un
# MAGIC número de una columna de valor sin concepto a su izquierda, y un número que no cae en ninguna de
# MAGIC las dos geometrías —porque su fila no es de datos o su columna no es de valor—, que es lo que
# MAGIC ocurre con los totales de fila que la fuente escribe con una etiqueta que no está en
# MAGIC `ref_entities`.

# COMMAND ----------

spark.sql(f"""
CREATE OR REPLACE TABLE {destino}.`silver_quarantine` (
  carpeta_extraccion STRING  COMMENT 'carpeta de la extracción',
  cuadro             STRING  COMMENT 'código del cuadro',
  periodo            STRING  COMMENT 'mes pedido, AAAA-MM',
  hoja               STRING  COMMENT 'hoja del Excel',
  fila               INT     COMMENT 'fila de origen, para volver a bronze_cells',
  columna            INT     COMMENT 'columna de origen',
  valor_crudo        STRING  COMMENT 'el texto tal como estaba en bronze_cells',
  motivo             STRING  COMMENT 'por qué no entró en silver_series'
)
COMMENT 'Silver: celdas numéricas que la interpretación no pudo resolver, con el motivo. No se descarta nada: lo que no entra en silver_series queda aquí con su dirección de origen.'
""")

spark.sql(f"""
INSERT INTO {destino}.`silver_quarantine`
WITH resueltas AS (
  SELECT carpeta_extraccion, cuadro, periodo, hoja, fila, columna, crudo, valor, concepto_nivel_1
  FROM largo_transpuesto
  UNION ALL
  SELECT carpeta_extraccion, cuadro, periodo, hoja, fila, columna, crudo, valor, concepto_nivel_1
  FROM largo_filas
),
-- 1 y 2: la celda llegó a una rama pero no se pudo usar
fallidas AS (
  SELECT carpeta_extraccion, cuadro, periodo, hoja, fila, columna, crudo AS valor_crudo,
         CASE WHEN valor IS NULL THEN 'el texto no se pudo convertir a número'
              ELSE 'columna de valor sin ningún concepto a su izquierda' END AS motivo
  FROM resueltas
  WHERE valor IS NULL OR concepto_nivel_1 IS NULL
),
-- 3: la celda es numérica, está por debajo de la fila clave y no la recogió ninguna rama
huerfanas AS (
  SELECT c.carpeta_extraccion, c.cuadro, c.periodo, c.hoja, c.fila, c.columna,
         c.valor AS valor_crudo,
         'celda numérica fuera de la geometría: ni fila de entidad ni columna de valor' AS motivo
  FROM celdas c
  JOIN geometria g
    ON  g.carpeta_extraccion = c.carpeta_extraccion AND g.cuadro = c.cuadro
    AND g.periodo = c.periodo AND g.hoja = c.hoja
  LEFT ANTI JOIN resueltas r
    ON  r.carpeta_extraccion = c.carpeta_extraccion AND r.cuadro = c.cuadro
    AND r.periodo = c.periodo AND r.hoja = c.hoja AND r.fila = c.fila AND r.columna = c.columna
  -- En la rama transpuesta la fila clave ES el encabezado, así que los datos empiezan debajo.
  -- En la otra, la fila clave es ya la PRIMERA FILA DE DATOS y hay que incluirla: tratarlas
  -- igual dejaría fuera una fila de entidad por hoja sin que nada lo notara.
  WHERE c.tipo = 'numero'
    AND CASE WHEN g.transpuesto THEN c.fila > g.fila_clave ELSE c.fila >= g.fila_clave END
)
SELECT carpeta_extraccion, cuadro, periodo, hoja, CAST(fila AS INT), CAST(columna AS INT),
       valor_crudo, motivo
FROM (SELECT * FROM fallidas UNION ALL SELECT * FROM huerfanas)
""")

print(f"silver_quarantine: {spark.table(f'{catalogo}.{esquema}.silver_quarantine').count():,} filas")
display(spark.sql(f"""
SELECT motivo, cuadro, count(*) AS celdas, count(DISTINCT periodo) AS meses
FROM {destino}.`silver_quarantine` GROUP BY 1,2 ORDER BY 3 DESC
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Controles de integridad
# MAGIC
# MAGIC El primero es una **ley de conservación** y es el que de verdad protege la capa: toda celda
# MAGIC numérica de bronze que esté por debajo de la fila clave tiene que acabar en `silver_series` o en
# MAGIC `silver_quarantine`, nunca evaporada. Las de más arriba son el bloque de título —donde la fuente
# MAGIC guarda la fecha de cierre como número de serie de Excel— y se excluyen a propósito, así que se
# MAGIC cuentan aparte en vez de ignorarse.
# MAGIC
# MAGIC La ley cubre **solo las celdas de tipo `numero`**, y conviene decir por qué. Las de tipo `texto`
# MAGIC son etiquetas, títulos y notas al pie, no medidas, y ya se usan como conceptos; las de tipo `fecha`
# MAGIC son la fecha de cierre, que viaja por `bronze_files`. Quedan las de tipo `error`, que son las que
# MAGIC la fuente publica como `#N/A`: sobre la extracción completa son **cuatro**, las cuatro en una
# MAGIC columna de `C-1301` que no tiene ni cabecera ni ningún otro dato —el hueco que dejó CMAC Sullana al
# MAGIC desaparecer— y por eso ninguna cae en una columna de valor. Si algún día un `#N/A` apareciera en el
# MAGIC sitio de una cifra real, la columna sí sería de valor y la celda iría a cuarentena por no poder
# MAGIC convertirse a número, que es el comportamiento que se quiere.

# COMMAND ----------

controles = spark.sql(f"""
WITH numericas AS (
  SELECT c.carpeta_extraccion, c.cuadro, c.periodo, c.hoja, c.fila, c.columna,
         CASE WHEN g.transpuesto THEN c.fila > g.fila_clave
              ELSE c.fila >= g.fila_clave END AS en_zona_de_datos
  FROM celdas c
  JOIN geometria g
    ON  g.carpeta_extraccion = c.carpeta_extraccion AND g.cuadro = c.cuadro
    AND g.periodo = c.periodo AND g.hoja = c.hoja
  WHERE c.tipo = 'numero'
)
SELECT 'celdas numéricas perdidas entre bronze y silver' AS control,
       (SELECT count(*) FROM numericas WHERE en_zona_de_datos)
       - (SELECT count(*) FROM {destino}.`silver_series`)
       - (SELECT count(*) FROM {destino}.`silver_quarantine`) AS fallos
UNION ALL
SELECT 'filas de silver_series sin código de entidad',
       (SELECT count(*) FROM {destino}.`silver_series` WHERE entidad_codigo IS NULL)
UNION ALL
SELECT 'filas de silver_series sin concepto',
       (SELECT count(*) FROM {destino}.`silver_series` WHERE concepto_nivel_1 IS NULL)
UNION ALL
SELECT 'filas de silver_series sin fecha de cierre',
       (SELECT count(*) FROM {destino}.`silver_series` WHERE fecha_cierre IS NULL)
UNION ALL
SELECT 'valores de C-1101 sin moneda',
       (SELECT count(*) FROM {destino}.`silver_series` WHERE cuadro = 'C-1101' AND moneda IS NULL)
UNION ALL
SELECT 'meses de bronze que silver perdió por completo',
       (SELECT count(*) FROM (
          SELECT DISTINCT cuadro, periodo FROM {destino}.`bronze_files` WHERE estado = 'descargado'
          EXCEPT SELECT DISTINCT cuadro, periodo FROM {destino}.`silver_series`))
""")
display(controles)

fallos = {f["control"]: f["fallos"] for f in controles.collect()}
malos = {k: v for k, v in fallos.items() if v}
if malos:
    raise RuntimeError("Silver no pasó los controles de integridad: "
                       + "; ".join(f"{k}: {v}" for k, v in malos.items()))
print("Los seis controles de integridad pasaron.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Aviso: totales que no cuadran
# MAGIC
# MAGIC Esto **no** falla el notebook, porque la fuente es la que publica esas cifras y silver no está
# MAGIC autorizada a corregirlas. En `C-1207` las cinco columnas de situación deben sumar el total
# MAGIC publicado. Sobre la extracción completa se conocen dos incidentes, y los dos se propagan a las dos
# MAGIC filas de agregado del mismo archivo con la diferencia idéntica al céntimo: eso demuestra que la
# MAGIC fuente construye el total del sistema sumando totales publicados y no componentes, de modo que el
# MAGIC error de una entidad contamina la cifra contra la que se comparan todas las demás.
# MAGIC
# MAGIC Si aquí aparece algo distinto de **CMAC Sullana en 2018-10** y **CMAC Maynas en 2020-03**, es un
# MAGIC caso nuevo y hay que mirarlo antes de usar la serie.

# COMMAND ----------

display(spark.sql(f"""
WITH por_fila AS (
  SELECT periodo, entidad_nombre, es_agregado, fila,
         sum(CASE WHEN columna BETWEEN 1 AND 5 THEN valor END) AS suma_partes,
         max(CASE WHEN columna = 6 THEN valor END) AS total_publicado
  FROM {destino}.`silver_series`
  WHERE cuadro = 'C-1207'
  GROUP BY periodo, entidad_nombre, es_agregado, fila
)
SELECT periodo, entidad_nombre, es_agregado,
       round(suma_partes, 3) AS suma_partes,
       round(total_publicado, 3) AS total_publicado,
       round(total_publicado - suma_partes, 3) AS diferencia
FROM por_fila
WHERE suma_partes IS NOT NULL AND total_publicado IS NOT NULL
  AND abs(total_publicado - suma_partes) > abs(total_publicado) * 1e-9
ORDER BY abs(total_publicado - suma_partes) DESC
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Aviso: subniveles descartados y lectura de las columnas
# MAGIC
# MAGIC Tres comprobaciones que **no fallan el notebook**, porque ninguna delataría un error de este
# MAGIC código: delatarían que la fuente cambió y que hay que volver a mirarla antes de usar la serie.
# MAGIC
# MAGIC La primera cuenta los subniveles que la regla del ancho descartó. Hoy son **3 920**: las columnas
# MAGIC de `Vencidos` y de `En Cobranza Judicial` de `C-1207`, 1 960 cada una, repartidas por los 142
# MAGIC meses. Si baja a cero, la SBS arregló su encabezado; si sube, hay un cuadro nuevo con el mismo
# MAGIC defecto.
# MAGIC
# MAGIC Las otras dos cruzan `C-1207` contra los otros dos cuadros, que es justo lo que ningún control
# MAGIC interno alcanza: comparar un cuadro consigo mismo no ve un error que afecte por igual a la parte y
# MAGIC al total, como ocurre con los dos incidentes conocidos. Contra el balance del `C-1101` no debería
# MAGIC salir **nada salvo esos dos**, y los dos en la suma de vigentes. Contra el `C-1301` no debería
# MAGIC salir nada en absoluto: ese es el que confirma que las columnas 4 y 5 siguen siendo los vencidos y
# MAGIC la cobranza judicial, porque la propia SBS las suma para publicar su ratio de atraso.

# COMMAND ----------

descartados = spark.sql("""
SELECT cuadro, concepto_nivel_1 AS concepto, nivel_2_fuente AS subnivel_descartado, count(*) AS filas
FROM largo_filas
WHERE nivel_2_fuente IS NOT NULL AND concepto_nivel_2 IS NULL
GROUP BY cuadro, concepto_nivel_1, nivel_2_fuente
ORDER BY filas DESC
""")
print(f"subniveles descartados por la regla del ancho: "
      f"{descartados.agg({'filas': 'sum'}).first()[0] or 0:,}")
display(descartados)

# COMMAND ----------

display(spark.sql(f"""
WITH situacion AS (
  SELECT periodo, entidad_codigo, entidad_nombre,
         sum(CASE WHEN concepto_nivel_1 = 'Vigentes'                              THEN valor END) AS vigentes,
         max(CASE WHEN concepto_nivel_1 LIKE 'Reestructurados y Refinanciados%'   THEN valor END) AS refinanciados,
         max(CASE WHEN concepto_nivel_1 LIKE 'Vencidos%'                          THEN valor END) AS vencidos,
         max(CASE WHEN concepto_nivel_1 LIKE 'En Cobranza Judicial%'              THEN valor END) AS judicial
  FROM {destino}.`silver_series`
  WHERE cuadro = 'C-1207'
  GROUP BY periodo, entidad_codigo, entidad_nombre
), balance AS (
  SELECT periodo, entidad_codigo,
         max(CASE WHEN concepto_nivel_1 LIKE 'Vigentes%'                          THEN valor END) AS vigentes,
         max(CASE WHEN concepto_nivel_1 LIKE 'Refinanciados y Reestructurados%'   THEN valor END) AS refinanciados,
         max(CASE WHEN concepto_nivel_1 LIKE 'Vencidos%'                          THEN valor END) AS vencidos,
         max(CASE WHEN concepto_nivel_1 LIKE 'En Cobranza Judicial%'              THEN valor END) AS judicial
  FROM {destino}.`silver_series`
  WHERE cuadro = 'C-1101' AND hoja = 'bg_cm' AND moneda = 'TOTAL'
  GROUP BY periodo, entidad_codigo
)
SELECT s.periodo, s.entidad_nombre, x.concepto,
       round(x.en_c1207, 5)                AS en_c1207,
       round(x.en_balance, 5)              AS en_balance,
       round(x.en_c1207 - x.en_balance, 5) AS diferencia
FROM situacion s
JOIN balance b USING (periodo, entidad_codigo)
-- stack exige el mismo tipo en las tres columnas de cada fila; el CAST lo asegura
LATERAL VIEW stack(4,
  'Vigentes (col 1 + col 2)',        CAST(s.vigentes AS DOUBLE),      CAST(b.vigentes AS DOUBLE),
  'Reestructurados y Refinanciados', CAST(s.refinanciados AS DOUBLE), CAST(b.refinanciados AS DOUBLE),
  'Vencidos',                        CAST(s.vencidos AS DOUBLE),      CAST(b.vencidos AS DOUBLE),
  'En Cobranza Judicial',            CAST(s.judicial AS DOUBLE),      CAST(b.judicial AS DOUBLE)
) x AS concepto, en_c1207, en_balance
WHERE x.en_c1207 IS NOT NULL AND x.en_balance IS NOT NULL
  AND abs(x.en_c1207 - x.en_balance) > greatest(abs(x.en_balance) * 1e-9, 1e-6)
ORDER BY abs(x.en_c1207 - x.en_balance) DESC
"""))

# COMMAND ----------

display(spark.sql(f"""
WITH publicado AS (
  SELECT periodo, entidad_codigo,
         max(valor) AS ratio_sbs
  FROM {destino}.`silver_series`
  WHERE cuadro = 'C-1301'
    AND concepto_nivel_1 LIKE 'Créditos Atrasados%'
    AND concepto_nivel_1 NOT LIKE '%90%'
    AND (concepto_nivel_1 LIKE '%Créditos Directos'
      OR concepto_nivel_1 LIKE '%Créditos Directos (%')
  GROUP BY periodo, entidad_codigo
), situacion AS (
  SELECT periodo, entidad_codigo, entidad_nombre,
         max(CASE WHEN concepto_nivel_1 LIKE 'Vencidos%'             THEN valor END)
       + max(CASE WHEN concepto_nivel_1 LIKE 'En Cobranza Judicial%' THEN valor END) AS atrasados,
         max(CASE WHEN concepto_nivel_1 LIKE 'Total Créditos Directos%' THEN valor END) AS directos
  FROM {destino}.`silver_series`
  WHERE cuadro = 'C-1207'
  GROUP BY periodo, entidad_codigo, entidad_nombre
)
SELECT s.periodo, s.entidad_nombre,
       round(s.atrasados / s.directos * 100, 4) AS ratio_reconstruido,
       round(p.ratio_sbs, 4)                    AS ratio_sbs,
       round(s.atrasados / s.directos * 100 - p.ratio_sbs, 4) AS diferencia
FROM situacion s
JOIN publicado p USING (periodo, entidad_codigo)
WHERE s.directos IS NOT NULL AND s.directos <> 0 AND s.atrasados IS NOT NULL
  AND abs(s.atrasados / s.directos * 100 - p.ratio_sbs) > 0.02
ORDER BY abs(s.atrasados / s.directos * 100 - p.ratio_sbs) DESC
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Resumen de la carga

# COMMAND ----------

display(spark.sql(f"""
SELECT cuadro, hoja,
       count(*) AS valores,
       count(DISTINCT periodo) AS meses,
       count(DISTINCT entidad_codigo) AS entidades,
       count(DISTINCT concepto_nivel_1) AS conceptos,
       min(periodo) AS desde, max(periodo) AS hasta
FROM {destino}.`silver_series`
GROUP BY cuadro, hoja ORDER BY cuadro, hoja
"""))

# COMMAND ----------

print("Silver cargada.")
print("Siguiente paso: la capa gold, que calcula los indicadores por entidad y mes,")
print("los compara contra el total del sistema y cruza las alertas con ref_events.")
