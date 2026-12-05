# Morosidad bancaria en Perú (datos del BCRP)

Proyecto de portafolio de ingeniería de datos con datos reales y públicos del BCRP.
Mide la morosidad (cartera atrasada neta / colocaciones netas, %) por banco y mes,
la compara contra el sistema y detecta datos dudosos.

Flujo previsto: extractor local (Python) → `landing/` → Databricks Free Edition
(notebooks bronce, plata, oro) → agente que responde preguntas en español.

El planteamiento completo (problemática, antecedentes, metodología, diseño del agente,
casos de alerta y plan de trabajo) está en [PROYECTO_INVESTIGACION.md](PROYECTO_INVESTIGACION.md).

## Estado

| Fase | Contenido | Estado |
|------|-----------|--------|
| 1 | Extractor local y landing | **hecha** |
| 2 | Notebooks de bronce | **hecha** |
| 3 | Notebooks de plata | pendiente |
| 4 | Notebooks de oro | pendiente |
| 5 | Diseño del Job que los encadena (solo descripción) | pendiente |
| 6 | Agente | pendiente |

## Estructura

```
PROYECTO_INVESTIGACION.md      el proyecto de investigación completo
config/series.csv              códigos de series (codigo, nombre)
extractor/extraer_bcrp.py      extractor: baja los datos del BCRP a landing/
extractor/credenciales.py      lee el .env con las credenciales de Databricks
extractor/consola.py           deja la consola de Windows en UTF-8 (acentos)
extractor/probar_databricks.py prueba de conexión a Databricks (solo lectura)
extractor/subir_a_volume.py    sube una extracción de landing/ al Volume
landing/AAAA-MM-DD_HHMMSS/     una carpeta por extracción: lote_N.json + manifiesto.json
notebooks_databricks/00_preparacion.py  crea el esquema y el Volume
notebooks_databricks/01_bronce.py       Volume -> tablas de bronce
.env                           credenciales locales; NO se sube al repo
```

## El proceso de punta a punta

```
BCRP (API)  ->  extraer_bcrp.py  ->  landing/<AAAA-MM-DD_HHMMSS>/
            ->  subir_a_volume.py  ->  /Volumes/workspace/morosidad/landing/<misma carpeta>/
            ->  notebook 01_bronce  ->  workspace.morosidad.bronce_valores + bronce_series
```

```
python extractor/extraer_bcrp.py        # 1. baja los datos a landing/
python extractor/subir_a_volume.py      # 2. sube la extracción más reciente al Volume
# 3. en Databricks: ejecutar 00_preparacion (una sola vez) y luego 01_bronce
```

## Uso (Fase 1)

Requiere Python 3 y `requests` (`pip install requests`).

```
python extractor/extraer_bcrp.py                          # 2015-1 hasta el mes actual
python extractor/extraer_bcrp.py --inicio 2015-1 --fin 2026-3
```

- Para agregar un banco, añade una línea `codigo,nombre` a `config/series.csv`. No hay que tocar código.
- Llama a la API pública del BCRP (sin clave) en lotes de hasta 10 códigos, siempre en formato `json`.
- Guarda cada respuesta tal cual en `landing/AAAA-MM-DD_HHMMSS/lote_N.json`; nunca sobrescribe extracciones previas.
- Reintenta 3 veces si falla la red. Si la respuesta no trae las series pedidas, falla con un mensaje claro
  y no escribe nada en `landing/`.
- Al terminar muestra cuántas series y cuántos meses bajó.

## Credenciales de Databricks

El archivo `.env` de la raíz (excluido por `.gitignore`, nunca se sube) necesita:

```
DATABRICKS_HOST=dbc-xxxx.cloud.databricks.com
DATABRICKS_HTTP_PATH=/sql/1.0/warehouses/xxxx
DATABRICKS_TOKEN=dapi...
```

Para comprobar que funcionan (requiere `pip install databricks-sql-connector`):

```
python extractor/probar_databricks.py
```

El script solo lee: muestra el usuario, el catálogo actual y los esquemas visibles.
En Free Edition el warehouse es 2X-Small y puede tardar un minuto en arrancar si estaba apagado.

Estado comprobado el 2026-11-21: conexión correcta, catálogo `workspace`, con los esquemas
`default, genai_m1, information_schema, logs, logs_gold, logs_silver, pipeline_repaso, repaso, repaso_dev, repaso_prod`.
Las tablas de este proyecto irán en un esquema propio, aún por definir en la Fase 2.

## Formato de la respuesta del BCRP (para la fase de bronce)

- `config.series[]`: una entrada por serie, **en el mismo orden en que se pidieron los códigos**.
  El JSON no incluye el código, solo el nombre largo, así que el orden es la única forma de asociar
  cada columna con su código (`series.csv`).
- `periods[]`: un objeto por mes, `name` = `"Ene.2015"` (mes en español) y `values` = un valor por serie, como texto.
  Los faltantes vienen como `"n.d."`.
- Cada archivo es **un solo objeto JSON repartido en muchas líneas**, no JSON-lines: al leerlo hace falta
  `multiLine => true`.
- Si se pide un código inexistente junto con códigos válidos, la API lo omite en silencio; el extractor lo
  detecta porque llegan menos series de las pedidas.
- El último mes disponible puede ser anterior al `--fin` pedido (en la primera prueba, `--fin` era 2026-11 y el último dato fue Sep.2026).

### manifiesto.json

Como el JSON del BCRP no trae el código, el extractor escribe además un `manifiesto.json` por extracción,
con la posición, el código, el nombre corto (`series.csv`) y el nombre largo que devolvió la API:

```json
{"fecha_extraccion": "2026-11-21T17:36:54", "carpeta": "2026-11-21_173654",
 "periodo_pedido": {"inicio": "2015-1", "fin": "2026-11"},
 "lotes": [{"archivo": "lote_1.json", "meses": 141,
            "series": [{"posicion": 0, "codigo": "PN07729EM", "nombre": "BCP",
                        "nombre_api": "... - Crédito"}]}]}
```

Así cada extracción se interpreta sola, sin depender de cómo esté `series.csv` en el futuro. Guardar el
`nombre_api` permite además comprobar que la posición sigue alineada, que es uno de los controles del bronce.

## Fase 2: bronce en Databricks

Destino: un solo esquema por proyecto, `workspace.morosidad`, con la capa como prefijo de tabla
(igual criterio que `workspace.desastres` del proyecto anterior).

| Tabla | Origen | Una fila por | Contenido |
|---|---|---|---|
| `bronce_valores` | `lote_N.json` | archivo, mes y posición | `valor_texto` tal cual, incluidos los `n.d.` |
| `bronce_series` | `manifiesto.json` | archivo y posición | `codigo`, `banco`, `nombre_api`, periodo pedido |

Hay dos tablas en vez de una porque bronce no cruza nada: cada archivo de origen tiene su tabla, sin
transformar. El cruce por `(carpeta_extraccion, _archivo, posicion)` lo hará la capa de plata.

Trazabilidad en las dos tablas: `carpeta_extraccion`, `_archivo`, `_fecha_extraccion` (del nombre de la
carpeta, hora local del PC, sin zona horaria) y `_cargado_en` (cuándo corrió el notebook).

`01_bronce` usa `CREATE OR REPLACE TABLE` y relee **todas** las extracciones del Volume, así que es
idempotente y se puede ejecutar las veces que haga falta. Antes de dar por buena la carga comprueba tres cosas,
y falla si alguna no cuadra:

1. Las filas de cada archivo son exactamente `meses × series`.
2. Ningún valor se queda sin su fila en el manifiesto (si pasa, esa extracción se subió sin `manifiesto.json`).
3. El nombre largo del BCRP coincide en las dos tablas, lo que confirma que la posición está bien alineada.

## Free Edition: qué está confirmado y qué sigue en VERIFICAR

### Confirmado en la documentación

| Dato | Fuente |
|---|---|
| Solo cómputo serverless: «Free Edition users only have access to serverless compute resources. Custom compute configurations are not supported» | [free-edition-limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) |
| «One SQL warehouse, limited to a `2X-Small` cluster size» | [free-edition-limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) |
| Cuota diaria sin cifra publicada: si se excede, «your workspace's compute resources will be shut down and unavailable for the rest of the day». Los datos no se borran | [free-edition-limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) |
| Salida a internet «restricted to a limited set of trusted domains» (sin lista de dominios). **Por esto la extracción se hace en el PC** | [free-edition-limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) |
| «Max of 5 concurrent job tasks per account» (afecta al diseño del Job, Fase 5) | [free-edition-limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) |
| R y Scala no soportados (usamos Python y SQL, así que no afecta) | [free-edition-limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) |
| `CREATE [EXTERNAL] VOLUME [IF NOT EXISTS]`; sin `EXTERNAL` es gestionado y no lleva `LOCATION`. Permisos: `USE CATALOG`, `USE SCHEMA` y `CREATE VOLUME` | [sql-ref-syntax-ddl-create-volume](https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-ddl-create-volume) |
| `read_files` expone `_metadata` con `file_path`, `file_name`, `file_size`, `file_modification_time`; no sale en `SELECT *` y hay que pedirla explícitamente | [read_files](https://docs.databricks.com/aws/en/sql/language-manual/functions/read_files) |
| Opción `multiLine => true` para JSON de varias líneas | [api-options](https://docs.databricks.com/aws/en/spark/api-options) |
| Notebook como `.py`: primera línea `# Databricks notebook source`, celdas separadas por `# COMMAND ----------` | [notebook-export-import](https://docs.databricks.com/aws/en/notebooks/notebook-export-import) |

### Confirmado probándolo en este workspace (2026-11-21), no en la documentación

- **La API de archivos funciona en Free Edition** con un token personal: `PUT /api/2.0/fs/directories`
  y `PUT /api/2.0/fs/files?overwrite=true` subieron los archivos al Volume. Las páginas de Free Edition
  no mencionan ni la Files API ni los tokens personales, así que esto es comprobación propia, no documentación.
- **Se pueden crear esquemas y Volumes gestionados**: `CREATE SCHEMA IF NOT EXISTS` y
  `CREATE VOLUME IF NOT EXISTS` funcionaron. La documentación de Free Edition no dice nada al respecto.
- `read_files` con `multiLine => true` y `_metadata.file_path` lee bien los JSON del Volume desde el
  warehouse 2X-Small.
- Las celdas markdown se marcan con `# MAGIC %md`. La página de notebooks no documenta cómo marcarlas;
  este formato es el que ya funciona en los notebooks del proyecto anterior.

### Sigue en VERIFICAR

- **Las consultas de los notebooks están probadas; los notebooks como tal, no.** Todo el SQL de `01_bronce`
  se ejecutó contra los datos reales a través del SQL warehouse, y las dos tablas de bronce están creadas
  y comprobadas. Lo que no se ha ejecutado es el notebook en sí: `dbutils.widgets`, `dbutils.fs.ls`,
  `display()` y `spark.table()` solo corren en un notebook de Databricks. Al abrirlo por primera vez,
  ejecútalo de arriba abajo y avisa si algo falla.
- **Genie**: la página de Free Edition menciona «Use Genie to interact with and visualize your data using
  natural-language prompts» en el apartado de dashboards, pero no nombra los *Genie spaces*
  ([free-edition](https://docs.databricks.com/aws/en/getting-started/free-edition)). Queda por confirmar en la Fase 6.
- **Agente propio con funciones de Unity Catalog como herramientas** y Mosaic AI Agent Framework: ninguna de
  las dos páginas de Free Edition los menciona. Sin confirmar.
- **Cuota diaria**: no hay cifra publicada, así que no se puede dimensionar por adelantado. Conviene no
  reconstruir las tablas más veces de las necesarias.
