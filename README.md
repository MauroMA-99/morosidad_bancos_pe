# Deterioro financiero en las cajas municipales del Perú (datos de la SBS)

Proyecto de portafolio de ingeniería de datos con datos reales y públicos de la
Superintendencia de Banca, Seguros y AFP. Sigue mes a mes la calidad de cartera y la
solvencia de las doce cajas municipales del sistema, las compara contra el total que
publica el regulador, y detecta deterioros y datos dudosos.

Flujo: extractor local en Python → `landing/` en la PC → Volume de Unity Catalog, solo de
tránsito → Databricks Free Edition (tablas bronze, silver, gold) → agente que responde
preguntas en español.

**Los archivos viven en la PC.** En Databricks viven las tablas, no los archivos: lo que
sube al Volume se borra en cuanto bronze lo ha leído.

El planteamiento completo —problemática, antecedentes, metodología, diseño del agente,
casos de alerta y plan de trabajo— está en
[PROYECTO_INVESTIGACION.md](PROYECTO_INVESTIGACION.md). Este archivo es el manual de uso:
una sección por fase, con el paso a paso de cada una.

## Estado

| Fase | Contenido | Estado |
|------|-----------|--------|
| 0 | [Caracterización de la fuente y decisión de arquitectura](#fase-0) | **hecha** |
| 1 | [Extractor, zona de aterrizaje, transcripción y manifiesto](#fase-1) | **hecha** |
| 2 | [Tablas de referencia: entidades y hechos conocidos](#fase-2) | **hecha** |
| 3 | [Bronze: celdas y archivos](#fase-3) | **hecha** |
| 4 | [Silver: geometría, tipificado e identidad normalizada](#fase-4) | notebook escrito y comprobado en local, sin ejecutar |
| 5 | [Gold: indicadores, alertas y comparación contra el total](#fase-5) | pendiente |
| 6 | [Evaluación del detector contra los hechos conocidos](#fase-6) | pendiente |
| 7 | [Job que encadena los notebooks](#fase-7) | pendiente |
| 8 | [Agente](#fase-8) | pendiente |

Cada fase se cierra con su resultado verificado antes de abrir la siguiente. Las secciones
de las fases pendientes dicen qué van a producir y dónde está su diseño; el paso a paso se
escribe cuando la fase se ejecuta.

Al margen de la cadena hay un notebook de diagnóstico,
`notebooks_databricks/90_exploracion_bronze.py`, que no escribe ninguna tabla y el Job no
ejecuta. Lleva el 90 por eso. Enseña, con los datos ya cargados, en qué estado llega la fuente
y dónde se resuelve cada defecto: los catorce hallazgos sobre el formato, con su evidencia y
con el control que los vigila.

## Estructura

```
PROYECTO_INVESTIGACION.md      el proyecto de investigación completo
requirements.txt               dependencias de los scripts que corren en la PC
extractor/extraer_sbs.py       descarga los cuadros de la SBS a landing/
extractor/subir_a_volume.py    sube la transcripción de una extracción al Volume
extractor/limpiar_volume.py    borra del Volume una extracción ya cargada
extractor/subir_notebooks.py   sube los notebooks al workspace, o los convierte a .ipynb
referencia/ref_entities.csv    31 denominaciones -> 14 entidades canónicas
referencia/ref_events.csv       9 hechos regulatorios con su resolución
referencia/construir_ref_entities.py   regenera la tabla de equivalencias
referencia/cargar_referencia.py        carga las dos tablas en Databricks, sin Volume
extractor/credenciales.py      lee el .env con las credenciales de Databricks
extractor/consola.py           deja la consola de Windows en UTF-8 (acentos)
extractor/probar_databricks.py prueba de conexión a Databricks (solo lectura)
landing/AAAA-MM-DD_HHMMSS/     una carpeta por extracción; vive en la PC. En el repo hay una
                               de muestra (2026-12-08_200701): manifiesto y celdas, sin los Excel
notebooks_databricks/00_preparacion.py  crea el esquema y el Volume
notebooks_databricks/01_bronze.py       Volume -> bronze_cells + bronze_files
notebooks_databricks/02_silver.py       bronze -> silver_series + silver_quarantine
notebooks_databricks/90_exploracion_bronze.py  diagnóstico: los defectos de la fuente, a la vista
.env                           credenciales locales; NO se sube al repo
```

## El proceso de punta a punta

```
SBS (.XLS)  ->  extraer_sbs.py  ->  landing/<AAAA-MM-DD_HHMMSS>/   [la PC, permanente]
                                         |
                                    subir_a_volume.py
                                         v
                                    Volume de Unity Catalog         [tránsito]
                                         |
                                    notebook de bronze
                                         v
                                    workspace.morosidad.*           [Databricks, permanente]
                                         |
                                    limpiar_volume.py  ->  el Volume queda vacío
```

```
python -m pip install -r requirements.txt
python extractor/extraer_sbs.py            # 1. baja los cuadros a landing/, en la PC
# --- lo de abajo es la fase 3 y todavía no está hecho ---
python extractor/subir_a_volume.py         # 2. sube la transcripción al Volume
# 3. en Databricks: 00_preparacion (una sola vez) y luego los notebooks de capa
python extractor/limpiar_volume.py         # 4. vacía el Volume
```

## Dónde vive cada cosa

Es la regla de la que cuelga todo lo demás. **La PC es el sistema de registro; Databricks
tiene tablas, no archivos; el Volume es un pasillo, no un armario.**

| Qué | Dónde vive | Cuánto |
|---|---|---|
| Excel originales de la SBS | **la PC**, `landing/`, permanente | 66 MB |
| Transcripciones CSV | **la PC**, `landing/`, permanente | 51,7 MB |
| Copia temporal de los CSV | el Volume, **se borra tras cargar bronze** | 51,7 MB, después 0 |
| Tablas bronze, silver y gold | Databricks, permanente | lo que pesen las tablas |
| `ref_entities`, `ref_events` | Databricks, **sin pasar por el Volume** | 40 filas |

El dato entra por dos vías distintas según su tamaño:

- **Lo pequeño y curado a mano se inserta directo**, con `INSERT ... VALUES` por el
  conector SQL. Las dos tablas de referencia son cuarenta filas en cinco sentencias, y no
  generan ningún archivo en la plataforma.
- **Lo masivo pasa por el Volume, y el Volume se vacía.** Bronze son 1 067 336 filas: por
  el conector serían más de cincuenta mil sentencias, y con `read_files` sobre un CSV es
  una. El recurso racionado en Free Edition es el cómputo, no el almacenamiento.

Lo que sostiene la evidencia no es el archivo en la nube, sino la **huella SHA-256** que el
manifiesto guarda de cada original y que viaja a `bronze_files`. Importa porque la SBS
reexpresa el pasado —el cuadro de mayo de 2024 lleva «Actualizado al 24/07/2024»— y volver
a descargar un mes no garantiza recuperar lo que se descargó entonces.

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

El script solo lee: muestra el usuario, el catálogo actual y los esquemas visibles. En
Free Edition el warehouse es 2X-Small y puede tardar un minuto en arrancar si estaba apagado.

Comprobado el 2026-11-21: conexión correcta, catálogo `workspace`. Las tablas de este
proyecto van en el esquema `workspace.morosidad`, con la capa como prefijo del nombre.

### Los alcances del token

Un token no vale lo mismo para todo. Databricks le asigna **alcances**, y si lleva treinta días
sin usar una familia de APIs se la quita por su cuenta. Entonces las llamadas no fallan con
«token inválido» sino con un mensaje distinto, que nombra lo que falta:

```
403  {"error_code":403,"message":"Provided access token does not have required scopes: workspace"}
```

Al crear el token en **Settings › Developer › Access tokens** conviene marcar los alcances a
mano, porque hacerlo desactiva ese estrechamiento automático. Este proyecto usa cuatro:

| Alcance | Para qué |
| --- | --- |
| `workspace` | copiar los notebooks al workspace |
| `files` | subir y borrar en el Volume |
| `unity-catalog` | crear el esquema, el Volume y las tablas |
| `sql` | las dos tablas de referencia, que entran por `INSERT` |

## Los notebooks, sincronizados solos

La copia de los notebooks en el workspace debe reflejar el repositorio, no quedarse vieja. Hay
dos caminos y usan el mismo guion:

```
python extractor/subir_notebooks.py --subir
```

Sube los cuatro `.py` a `/Users/<tu usuario>/deterioroFinanc_cajas`, sobrescribiendo. El usuario
se le pregunta a Databricks al ejecutar, de modo que el correo no está escrito en ningún archivo
del repositorio, que es público.

Y en cada *push* a `main` que toque un notebook, el flujo
[`.github/workflows/notebooks-a-databricks.yml`](.github/workflows/notebooks-a-databricks.yml)
hace lo mismo sin que haya que acordarse. Necesita dos secretos en **Settings › Secrets and
variables › Actions**: `DATABRICKS_HOST` y `DATABRICKS_TOKEN`.

Dos decisiones que conviene conocer:

- **Sube solo los `.py`.** El guion reconoce un notebook por su primera línea, no por la
  extensión, así que los `.ipynb` de vista previa quedan fuera solos. Importa, porque Databricks
  guarda un notebook sin extensión: `01_bronze.py` y `01_bronze.ipynb` aterrizarían los dos como
  `01_bronze` y chocarían.
- **Manda el repositorio.** La subida va con `overwrite`, así que lo que se haya editado a mano
  en esa carpeta del workspace se pierde. Si experimentas en el navegador, hazlo en otra carpeta.

---

<a id="fase-0"></a>

## Fase 0 · Caracterización de la fuente y decisión de arquitectura

**Hecha.** No deja código: deja los hechos sobre los que se construyó todo lo demás. Todo
lo de esta sección se estableció descargando y abriendo los archivos reales los días 7 y 8
de diciembre de 2026. La SBS no documenta ninguno de estos puntos.

### Cómo se llega a un archivo

```
https://intranet2.sbs.gob.pe/estadistica/financiera/<año>/<Mes>/<cuadro>-<ab><año>.XLS
```

El mes va en español con mayúscula inicial, y su abreviatura de dos letras se repite en el
nombre del archivo:

| Mes | Carpeta | Abrev |
|---|---|---|
| 1 | `Enero` | `en` |
| 2 | `Febrero` | `fe` |
| 3 | `Marzo` | `ma` |
| 4 | `Abril` | `ab` |
| 5 | `Mayo` | `my` |
| 6 | `Junio` | `jn` |
| 7 | `Julio` | `jl` |
| 8 | `Agosto` | `ag` |
| 9 | `Setiembre` | `se` |
| 10 | `Octubre` | `oc` |
| 11 | `Noviembre` | `no` |
| 12 | `Diciembre` | `di` |

**Setiembre se escribe sin «p».** `Septiembre` responde 404.

Ejemplo: el cuadro de indicadores de mayo de 2024 está en
`https://intranet2.sbs.gob.pe/estadistica/financiera/2024/Mayo/C-1301-my2024.XLS`.

### Los cuatro cuadros del alcance

| Código | Contenido | Hojas |
|---|---|---|
| `C-1301` | Indicadores financieros por caja: 22 indicadores en seis grupos | `Indic-CM` |
| `C-1207` | Créditos directos según situación: vigentes, refinanciados, vencidos, judicial | `CM` |
| `C-1101` | Balance general y estado de ganancias y pérdidas | `bg_cm`, `gyp_cm` |
| `C-1253` | Flujo de créditos castigados por tipo de crédito | `CM` |

### Lo que hay que saber antes de escribir una línea de código

- **`curl` no puede descargar de este servidor y `requests` sí.** El servidor presenta un
  certificado autofirmado en su cadena; curl falla con el error 60 y Python lo acepta con
  la verificación activada. No hace falta desactivar la verificación en ningún punto.
- **El portal `www.sbs.gob.pe` rechaza el acceso automatizado** (403 o cuerpo vacío),
  aunque los archivos de `intranet2` se descarguen sin problema. Por eso la lista de
  cuadros está fijada en el código y no se descubre navegando.
- **La extensión no indica el formato.** Varios archivos `.XLS` son en realidad XLSX. Hay
  que mirar los dos primeros bytes: `PK` significa XLSX. `openpyxl` además decide por la
  extensión del nombre, así que hay que pasarle los bytes en memoria y no la ruta.
- **Solo `C-1301` está transpuesto**: entidades en columnas, indicadores en filas, y la
  hoja partida en dos bloques con la columna de etiquetas repetida en medio. En mayo de
  2024, las siete primeras entidades ocupan las columnas 1 a 7 y las siete restantes las
  columnas 10 a 16. `C-1207` y `C-1253` llevan las entidades en filas y los conceptos en
  columnas, con encabezado de dos niveles y celdas combinadas arriba.
- **Cada archivo declara su propio período** en las primeras filas de la primera columna,
  casi siempre como número de serie de Excel en una celda que ni siquiera está marcada
  como fecha. La fila exacta varía. Es la validación más barata del extractor.
- **`C-1253` fue trimestral durante 2015** y mensual desde enero de 2016. En 2015 solo
  existen marzo, junio, setiembre y diciembre; los otros ocho meses responden 404. Esos
  cuatro archivos declaran su período en prosa —«En el primer trimestre de 2015»— y cada
  cifra cubre tres meses. Sumarlas como mensuales subestimaría los castigos de ese año en
  dos tercios.
- **Último mes publicado al 8 de diciembre de 2026: octubre de 2026.** Noviembre da 404.

La lista completa de hallazgos, con sus consecuencias de diseño, está en
[Hallazgos sobre el formato](PROYECTO_INVESTIGACION.md#hallazgos-sobre-el-formato).

### La decisión que sale de aquí

Databricks no lee Excel, y Free Edition restringe la salida a internet. De ahí las dos
decisiones que gobiernan todo el proyecto: **la extracción corre en la PC**, y de cada
descarga se escriben dos archivos —el Excel original, como evidencia, y una transcripción
en CSV con una fila por celda, que es la que se procesa.

Al Volume sube **solo la transcripción**. Los originales se quedan en la PC: pesan 66 MB
frente a los 51,7 MB de los CSV y ningún notebook los abre. Su huella SHA-256 viaja en el
manifiesto, así que el Volume conserva la prueba de qué bytes entregó la fuente sin
conservar los bytes. El razonamiento completo está en
[El problema del formato, y su solución](PROYECTO_INVESTIGACION.md#el-problema-del-formato-y-su-solución).

---

<a id="fase-1"></a>

## Fase 1 · Extractor, zona de aterrizaje, transcripción y manifiesto

**Hecha.** Produce [extractor/extraer_sbs.py](extractor/extraer_sbs.py) y la adaptación de
[extractor/subir_a_volume.py](extractor/subir_a_volume.py).

### Paso 1: instalar las dependencias

```
python -m pip install -r requirements.txt
```

Son tres: `requests` para las descargas, `xlrd` para los `.XLS` antiguos y `openpyxl` para
los que llegan como XLSX pese a la extensión.

### Paso 2: bajar los cuadros

```
python extractor/extraer_sbs.py                                  # todo el período, ene-2015 a oct-2026
python extractor/extraer_sbs.py --desde 2024-01 --hasta 2024-06
python extractor/extraer_sbs.py --cuadro C-1301                  # un solo cuadro; se puede repetir
python extractor/extraer_sbs.py --desde 2024-05 --hasta 2024-05  # prueba rápida, 4 archivos
python extractor/extraer_sbs.py --pausa 0.5                      # acorta la espera entre peticiones
```

La corrida completa son unos 560 archivos y tarda alrededor de veinte minutos, casi todo en
la pausa de cortesía de 1,5 s entre peticiones. **Conviene probar con un mes antes de
lanzar el período completo.**

Qué hace con cada archivo:

1. Lo pide, reintentando tres veces ante errores de red o respuestas 429 y 5xx.
2. Reconoce su formato real por los primeros bytes, no por la extensión.
3. Lo abre y transcribe cada hoja a un CSV con una fila por celda no vacía:
   `cuadro, periodo, hoja, fila, columna, valor, tipo`. Los índices son de base cero y el
   valor va como texto, sin convertir ni redondear. El `tipo` registra cómo guardaba la
   celda su contenido en el origen: `texto`, `numero`, `fecha`, `booleano` o `error`.
4. Guarda también el Excel original byte por byte.
5. Anota en el manifiesto su huella SHA-256, su formato real, su frecuencia y las
   dimensiones de cada hoja.

### Paso 3: entender qué salió

```
landing/AAAA-MM-DD_HHMMSS/
  manifiesto.json               sube al Volume
  celdas/C-1301-2024-05.csv     sube al Volume · una fila por celda
  crudo/C-1301-2024-05.XLS      se queda en la PC · el original, byte a byte
```

Las celdas vacías no se escriben; el manifiesto guarda a cambio las dimensiones de cada
hoja. Así la ausencia de una celda **dentro** de esas dimensiones significa «vacía», que es
un dato, y queda distinguida de «fuera del cuadro», que no lo es.

Qué valida antes de dar un archivo por bueno:

| Control | Si no se cumple |
|---|---|
| El servidor responde con un cuerpo no vacío | Reintenta tres veces, luego `fallido` |
| El archivo se abre como libro de Excel | `fallido`, con el tipo de error |
| El período que declara coincide con el mes pedido | `fallido`, diciendo qué declara |
| Trae al menos veinte celdas con contenido | `fallido`, diciendo cuántas trajo |

Lo que no pasa una validación **no se escribe**: queda en el manifiesto con su motivo y la
corrida sigue. Un **404 no es un fallo**, es una ausencia, y así se registra.

La carpeta se construye con el nombre `.parcial_<sello>` y solo se renombra al definitivo
cuando la corrida termina entera. Una corrida interrumpida deja una carpeta marcada como
parcial, que `subir_a_volume.py` ignora.

Al terminar, el resumen del manifiesto dice cuántos se pidieron, cuántos llegaron, cuántos
faltaban y cuántos fallaron. **Si hay fallos, hay que mirarlos antes de subir.**

### Dónde queda el dato

**En la PC, y en ningún otro sitio.** La fase 1 no toca Databricks: `extraer_sbs.py` no lee
el `.env`, no usa token y no llama a ninguna API de la plataforma. Solo habla con
`intranet2.sbs.gob.pe` y escribe en disco.

Medido sobre cinco meses repartidos entre 2015 y 2026, el período completo ocupa:

| Qué | Por mes | 142 meses |
|---|---|---|
| `crudo/` · los cuatro Excel originales | ~463 KB | **66 MB** |
| `celdas/` · las cuatro transcripciones | ~360 KB | **51,7 MB**, de los que C-1101 son 46,7 |
| **Total en la PC** | ~753 KB | **107 MB** |

Estos archivos **no se guardan en Databricks**. La carga a la plataforma es parte de la
fase 3 y usa el Volume solo como tránsito: los archivos suben, bronze los lee, y se borran.
Lo que queda en la nube son las tablas, no los archivos. El detalle está en
[la fase 3](#fase-3).

---

<a id="preparacion"></a>

## Preparación · el esquema y el Volume

**SQL ejecutado; el notebook no se ha corrido todavía.**
[notebooks_databricks/00_preparacion.py](notebooks_databricks/00_preparacion.py) se ejecuta
**una sola vez**, y va antes que todo lo demás en Databricks: sin el esquema, ni
`cargar_referencia.py` de la fase 2 ni el notebook de bronze tienen dónde escribir.

![Flujo interno de 00_preparacion.py](imagenes/flujo_00_preparacion.svg)

Tres tramos, siete celdas. Lo que el diagrama no dice, y conviene saber:

- **Los tres nombres se validan contra `[a-z0-9_]+` antes de usarse.** No es ceremonia: van
  interpolados dentro de sentencias SQL, y un nombre con comillas o espacios es una
  inyección esperando a ocurrir. Si no casan, el notebook se detiene con `ValueError`.
- **El `COMMENT` va en una sentencia aparte.** `CREATE ... IF NOT EXISTS` no toca el
  comentario de algo que ya existe, así que si fuera dentro del `CREATE`, una corrección de
  la descripción no llegaría nunca al catálogo.
- **El Volume es gestionado, y por eso no lleva `LOCATION`.** `CREATE VOLUME` sin
  `EXTERNAL` basta; Free Edition no admite ubicaciones externas.
- **Las dos últimas celdas no crean nada.** `SHOW VOLUMES` confirma, el listado muestra qué
  extracciones hay ya, y va envuelto en `try/except` porque un fallo al listar no debe dar a
  entender que la creación falló.

Es idempotente: volver a ejecutarlo sobre un workspace ya preparado no cambia nada, y es la
forma prevista de actualizar los comentarios del catálogo.

Diseño: [Unity Catalog, esquemas y Volumes](PROYECTO_INVESTIGACION.md#unity-catalog-esquemas-y-volumes)
y [El Volume es tránsito, no almacén](PROYECTO_INVESTIGACION.md#el-volume-es-tránsito-no-almacén).

---

<a id="fase-2"></a>

## Fase 2 · Tablas de referencia: entidades y hechos conocidos

**Hecha.** Produce dos CSV en [referencia/](referencia/), versionados en el repositorio
porque son entrada del proceso y no salida de él. Van antes de bronze: sin
`ref_entities`, la capa silver no tiene contra qué normalizar los nombres, y
`ref_events` es lo que hace evaluable al detector en la fase 6.

### ref_entities.csv

**31 denominaciones para 14 entidades.** Ninguna caja cambió de nombre en doce años, pero
la fuente las escribe de treinta y una formas distintas, por tres motivos:

| Motivo | Ejemplo |
|---|---|
| La marca de nota al pie, pegada de forma inconsistente | `CMAC Piura`, `CMAC Piura 1/`, `CMAC Piura1/`, `CMAC Piura 2/`, `CMAC Piura /2`, `CMAC Piura**`, `CMAC Piura***` |
| El espaciado interno | `CMAC` + 22 espacios + `Arequipa`; `TOTAL` + salto de línea + `CMAC` |
| Cada cuadro escribe distinto | `CMCP Lima` en C-1301 y `Caja Municipal de Crédito Popular Lima` en C-1101; `CREDITO` en C-1101 y `CRÉDITO` en C-1207 |

**Cuidado con los dos totales.** El nombre más largo designa al conjunto más pequeño:

| Denominación | Qué es | Incluye CMCP Lima |
|---|---|---|
| `TOTAL CAJAS MUNICIPALES DE AHORRO Y CRÉDITO` · `TOTAL CMAC` | las once CMAC | no |
| `TOTAL CAJAS MUNICIPALES` · `TOTAL CM` | las doce entidades | **sí** |

Solo la posición lo revela: en C-1207 el largo está en la fila 18, antes de CMCP Lima, y
el corto en la 21, después. Confundirlos metería una entidad de régimen distinto dentro
del promedio contra el que se compara todo.

La tabla **no se teclea a mano**, se genera, porque una lista escrita a ojo se dejaría
alguna de las treinta y una:

```
python referencia/construir_ref_entities.py --carpeta 2026-12-08_200701
```

El script recoge toda cadena corta que mencione caja, CMAC, CMCP, CRAC o un total, y exige
que cada una esté emparejada con una entidad o declarada explícitamente como no-entidad.
**Si la fuente introduce una etiqueta nueva, el script falla y la nombra**, en vez de
ignorarla. Esa red es lo que destapó que `Caja Municipal de Crédito Popular Lima` faltaba.

La única normalización que se aplica al comparar es colapsar espacios y saltos de línea.
Las marcas de nota al pie **no** se limpian con una regla: cada forma es una fila de la
tabla, para que la equivalencia sea un dato auditable y no una expresión regular escondida
en el código.

### La equivalencia no depende del cuadro ni del mes

`ref_entities.csv` tiene **cuatro columnas** y ninguna dice dónde se vio la etiqueta:

```
denominacion,codigo,nombre,tipo
CMAC Piura /2,cmac_piura,CMAC Piura,cmac
```

Es deliberado. Que `CMAC Piura /2` se haya visto solo en C-1101 y solo en julio de 2024 es
una **observación, no una condición**: si mañana aparece en C-1301, sigue siendo CMAC
Piura. Si la tabla llevara una columna `cuadros` y silver cruzara por
`(denominacion, cuadro)`, esa fila no casaría y perderíamos el dato en silencio. **El cruce
es solo por `denominacion`.**

Lo observado se escribe aparte, en `denominaciones_observadas.csv`, con una columna
`extraccion` que dice de qué corrida es. Sirve para revisar; no entra en el proceso y puede
quedar desactualizado sin romper nada.

### ref_events.csv

**Nueve hechos regulatorios**, con su resolución y su fuente. Siete salieron de las notas
al pie de los propios archivos, que son la única fuente de varios de ellos.

| Fecha | Entidad | Hecho |
|---|---|---|
| 2015-06-19 | CMAC Arequipa | absorbe el bloque patrimonial de CRAC Señor de Luren (SBS 3501-2015) |
| 2018-12-31 | CMAC Arequipa | culmina la migración de esa cartera |
| 2020 | sistema | covid-19: se permite modificar condiciones sin reclasificar al deudor |
| 2022 | CMAC Sullana | accede al Programa de Fortalecimiento Patrimonial, S/ 202.4 M |
| 2024-07-11 | CMAC Sullana | régimen de intervención (SBS 2477-2024) |
| 2024-07-12 | CMAC Sullana | disolución e inicio de liquidación (SBS 2497-2024) |
| 2024-07-12 | CMAC Piura | absorbe el bloque patrimonial de CMAC Sullana (SBS 2494-2024) |
| 2024-09-20 | CMAC Arequipa | absorbe el bloque patrimonial de Financiera Credinka (SBS 3370-2024) |
| 2024-10 | sistema | nuevos criterios de tipificación de créditos (SBS 2368-2023) |

Las tres adquisiciones son el hallazgo que no esperábamos. **CMAC Arequipa absorbió dos
entidades fallidas durante el período y CMAC Piura una.** Eso altera el balance de la
adquirente sin que su cartera propia haya cambiado, y no aparece en ningún dato numérico:
solo en la prosa de la nota al pie. Un detector que las ignore leerá un salto contable
como un cambio de comportamiento, y señalará a tres entidades sanas.

La columna `precision_fecha` dice si la fecha es exacta al día, al mes o solo al año. Dos
hechos están datados solo por año porque la fuente no da más: inventar un día habría dado
una falsa precisión a la medición de antelación de la fase 6.

### Cargarlas en Databricks, sin pasar por el Volume

```
python referencia/cargar_referencia.py --probar    # muestra el SQL, no ejecuta
python referencia/cargar_referencia.py
```

Cuarenta filas entre las dos tablas, en **cinco sentencias**: dos `CREATE OR REPLACE
TABLE` y tres `INSERT ... VALUES` en lotes de veinte, por el conector SQL. Es el mismo
patrón que usa el logger del proyecto `gobierno_pe`, y aquí funciona porque las tablas son
diminutas.

**Esa vía no sirve para bronze**, y conviene saber por qué antes de intentarlo. Bronze son
1 067 336 filas: en lotes de veinte serían más de cincuenta mil sentencias, y aun en lotes
de quinientas pasarían de dos mil, cada una con su ida y vuelta contra un warehouse
2X-Small. Leer un CSV del Volume con `read_files` es **una** sentencia.

El recurso escaso de Free Edition es el cómputo, no el almacenamiento: la única cuota que
la documentación declara es de cómputo, y no publica ninguna cifra de almacenamiento.
Insertar fila a fila cambia 52 MB de archivos temporales por horas de warehouse, que es
justo el recurso que sí está limitado.

Diseño: [Referencia: lo que la fuente no dice](PROYECTO_INVESTIGACION.md#referencia-lo-que-la-fuente-no-dice).

---

<a id="fase-3"></a>

## Fase 3 · Bronze: celdas y archivos

**Notebook escrito, pendiente de ejecutar.** Produce
[notebooks_databricks/01_bronze.py](notebooks_databricks/01_bronze.py) y dos tablas.

![Flujo interno de 01_bronze.py](imagenes/flujo_01_bronze.svg)

| Tabla | Origen | Una fila por |
|---|---|---|
| `bronze_cells` | `celdas/*.csv` | celda no vacía: hoja, fila, columna |
| `bronze_files` | `manifiesto.json` | archivo **pedido**, incluidos los ausentes |

Bronze no cruza nada ni interpreta nada. Todos los valores siguen siendo texto, y la
columna `tipo` registra cómo guardaba la celda su contenido en el Excel de origen.
`bronze_cells` es deliberadamente tonta: no sabe qué es una entidad ni qué un indicador, y
esa ignorancia es la que permite demostrar después qué decía exactamente el archivo.

`bronze_files` incluye los **ausentes** con su motivo. Un mes que la fuente no publicó es
información: sin esa fila no habría forma de distinguir «la SBS no lo publicó» de «se nos
olvidó pedirlo».

### El ciclo de carga, en cuatro pasos

```
python extractor/subir_a_volume.py                             # 1
# 2. en Databricks: ejecutar 01_bronze de arriba abajo
python extractor/limpiar_volume.py --carpeta 2026-12-08_200701 # 3
```

| Paso | Qué hace | Qué deja en Databricks |
|---|---|---|
| 1 | Sube `celdas/` y el manifiesto al Volume | ~52 MB, temporales |
| 2 | El notebook construye las dos tablas | las tablas |
| 3 | Borra del Volume los archivos de esa extracción | nada |

Antes del paso 1, `00_preparacion` tiene que haber creado el esquema y el Volume, y conviene
tener cargada `ref_entities` con `referencia/cargar_referencia.py`: la última celda del
notebook la usa para avisar de etiquetas nuevas.

### Los cinco controles de integridad

Cada uno **falla el notebook**, no deja un aviso. Una tabla incompleta que termina en verde
es la peor salida posible, porque nadie vuelve a mirarla.

| Control | Qué detecta |
|---|---|
| Celdas sin su archivo en el manifiesto | se subió una transcripción sin su manifiesto |
| Archivos descargados sin ninguna celda | la subida quedó incompleta |
| Recuento de celdas distinto del que anotó el extractor | la transcripción se truncó o se duplicó |
| Período declarado que no cuadra con el pedido | el servidor devolvió otro mes |
| Archivos en estado fallido | la extracción traía algo que no pasó su validación |

El control del período usa `try_to_date` y solo mira los archivos mensuales: los cuatro
trimestrales de 2015 declaran `2015-T1`, que no es una fecha, y con ANSI activado `to_date`
lanzaría un error en lugar de devolver nulo.

### Simulado en local antes de ejecutarlo

La lógica de las dos cargas y los cinco controles se reprodujeron en la PC contra los 560
archivos reales, para no gastar cuota descubriendo un error de lógica:

```
bronze_files   568 filas  (560 descargados, 8 ausentes)
bronze_cells     1 067 336 filas esperadas, 1 067 336 reales
los cinco controles        0 fallos
denominaciones sin resolver 0 de 31
```

Esa simulación destapó un fallo en la última celda: el aviso de denominaciones buscaba solo
`cmac|cmcp|crac` y así veía 26 de las 31 etiquetas. Se le añadieron `^Caja Municipal de`,
que es como C-1101 nombra a la CMCP Lima, y `^TOTAL (CAJAS|CM)`, que son los dos agregados.
Los anclajes evitan los falsos positivos de `TOTAL ACTIVO` y de los títulos que terminan en
«por Caja Municipal».

### Lo que no está en bronze, y por qué

La fecha de actualización y las notas al pie **no** son columnas de `bronze_files`. Son
celdas, y están en `bronze_cells` como cualquier otra. Extraerlas exige saber en qué fila
están —la fecha de actualización aparece en la fila 0 de un cuadro y en la 2 de otro, y la
posición de las notas cambia entre años— y eso es interpretar una posición, justo lo que
bronze no hace. Las eleva a columna la capa silver.

Diseño: [Bronze: celdas, sin interpretar](PROYECTO_INVESTIGACION.md#bronze-celdas-sin-interpretar).

---

<a id="fase-4"></a>

## Fase 4 · Silver: geometría, tipificado e identidad normalizada

**Pendiente.** Resuelve la geometría de cada cuadro —que es distinta en cada uno—, convierte
las celdas a número y fecha, normaliza los nombres de entidad contra `ref_entities`, y
aparta en `silver_quarantine` toda fila que no cumpla las reglas, con su motivo. El resultado
es `silver_series`: entidad × mes × concepto, en formato largo.

Es la fase donde se concentra la dificultad real del proyecto.

Diseño: [El problema de la geometría, y su solución](PROYECTO_INVESTIGACION.md#el-problema-de-la-geometría-y-su-solución)
y [Silver: tipificar, identificar y apartar](PROYECTO_INVESTIGACION.md#silver-tipificar-identificar-y-apartar).

---

<a id="fase-5"></a>

## Fase 5 · Gold: indicadores, alertas y comparación contra el total

**Pendiente.** `gold_indicators` entrega, por entidad y mes, los indicadores de calidad de
cartera y solvencia, el valor del total del sistema, la diferencia contra ese total, la
variación respecto a doce meses antes, y el castigo y la venta de cartera del período.
`gold_alerts` registra cada anomalía detectada.

Diseño: [Gold: responder preguntas](PROYECTO_INVESTIGACION.md#gold-responder-preguntas).

---

<a id="fase-6"></a>

## Fase 6 · Evaluación del detector contra los hechos conocidos

**Pendiente.** `gold_evaluation` cruza las alertas contra `ref_events` y responde con una
cifra: cuántos meses antes de un desenlace conocido se levantó la primera alerta sobre la
entidad involucrada, y cuántas alertas se levantaron sobre entidades que no tuvieron
desenlace.

Es la fase que convierte el trabajo en investigación y no solo en una canalización de
datos: es donde el proyecto declara si su detector sirve.

Diseño: [Cómo se evaluará](PROYECTO_INVESTIGACION.md#cómo-se-evaluará).

---

<a id="fase-7"></a>

## Fase 7 · Job que encadena los notebooks

**Pendiente.** Tres tareas secuenciales —bronze, silver, gold— encadenadas por dependencia.
La extracción y la subida no pueden ser tareas del Job porque corren en la PC. Cada tarea
depende del éxito de la anterior, y las validaciones fallan la tarea en vez de registrar un
aviso.

Diseño: [Diseño del Job](PROYECTO_INVESTIGACION.md#diseño-del-job).

---

<a id="fase-8"></a>

## Fase 8 · Agente

**Pendiente.** Dos etapas: primero Genie sobre las tablas gold, que no requiere código, y
después —si la plataforma lo permite— un agente propio con funciones de Unity Catalog como
herramientas, que fija las definiciones de negocio en vez de dejarlas a la interpretación
del modelo.

Diseño: [Diseño del agente](PROYECTO_INVESTIGACION.md#diseño-del-agente).

---

## Free Edition: qué está confirmado y qué sigue en VERIFICAR

### Confirmado en la documentación

| Dato | Fuente |
|---|---|
| Solo cómputo serverless: «Free Edition users only have access to serverless compute resources. Custom compute configurations are not supported» | [free-edition-limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) |
| «One SQL warehouse, limited to a `2X-Small` cluster size» | [free-edition-limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) |
| Cuota diaria sin cifra publicada: si se excede, «your workspace's compute resources will be shut down and unavailable for the rest of the day». Los datos no se borran | [free-edition-limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) |
| Salida a internet «restricted to a limited set of trusted domains» (sin lista de dominios). **Por esto la extracción se hace en la PC** | [free-edition-limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) |
| «Max of 5 concurrent job tasks per account» (afecta al diseño del Job, fase 7) | [free-edition-limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) |
| R y Scala no soportados (el proyecto usa Python y SQL, así que no afecta) | [free-edition-limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) |
| `CREATE [EXTERNAL] VOLUME [IF NOT EXISTS]`; sin `EXTERNAL` es gestionado y no lleva `LOCATION`. Permisos: `USE CATALOG`, `USE SCHEMA` y `CREATE VOLUME` | [sql-ref-syntax-ddl-create-volume](https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-ddl-create-volume) |
| `read_files` expone `_metadata` con `file_path`, `file_name`, `file_size`, `file_modification_time`; no sale en `SELECT *` y hay que pedirla explícitamente | [read_files](https://docs.databricks.com/aws/en/sql/language-manual/functions/read_files) |
| Notebook como `.py`: primera línea `# Databricks notebook source`, celdas separadas por `# COMMAND ----------` | [notebook-export-import](https://docs.databricks.com/aws/en/notebooks/notebook-export-import) |

### Confirmado probándolo en este workspace (2026-11-21), no en la documentación

- **La API de archivos funciona en Free Edition** con un token personal:
  `PUT /api/2.0/fs/directories` y `PUT /api/2.0/fs/files?overwrite=true` subieron archivos
  al Volume. Las páginas de Free Edition no mencionan ni la Files API ni los tokens personales.
- **Se pueden crear esquemas y Volumes gestionados** desde el SQL warehouse, de forma idempotente.
- `read_files` con `_metadata.file_path` lee bien los archivos del Volume desde el warehouse 2X-Small.
- Las celdas markdown de un notebook guardado como `.py` se marcan con `# MAGIC %md`. La
  página de notebooks no documenta cómo marcarlas.

### Sigue en VERIFICAR

- **Si un notebook de Free Edition puede leer Excel**, instalando una librería de Python en
  el entorno serverless. De ahí la transcripción a CSV en la PC, que es la vía segura. Si
  resultara viable, el cambio afectaría solo a bronze.
- **Los notebooks como tal no se han ejecutado.** El SQL de preparación corrió contra el
  warehouse, pero `dbutils.widgets`, `dbutils.fs.ls` y `display()` solo funcionan dentro de
  un notebook de Databricks. Al abrirlo por primera vez, ejecútalo de arriba abajo.
- **Genie**: la página de Free Edition menciona «Use Genie to interact with and visualize
  your data using natural-language prompts» en el apartado de dashboards, pero no nombra los
  *Genie spaces* ([free-edition](https://docs.databricks.com/aws/en/getting-started/free-edition)).
  Queda por confirmar en la fase 8.
- **Agente propio con funciones de Unity Catalog como herramientas** y Mosaic AI Agent
  Framework: ninguna de las dos páginas de Free Edition los menciona.
- **Cuota diaria**: no hay cifra publicada, así que no se puede dimensionar por adelantado.
  Conviene no reconstruir las tablas más veces de las necesarias.
