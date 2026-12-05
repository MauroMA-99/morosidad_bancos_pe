# Seguimiento y detección de anomalías en la morosidad bancaria del Perú con datos del BCRP

5 de diciembre de 2026 · Mauro

Proyecto de investigación aplicada en ingeniería de datos

Misma versión, en línea y comentable: <https://claude.ai/artifact/X1rp5YsdGGwdQnZsVwP4nJ>

## Resumen

El proyecto mide la morosidad de la banca peruana mes a mes con datos públicos del BCRP, y la expone a través de un agente que responde preguntas en español y advierte cuándo un dato es dudoso.

El indicador es cartera atrasada neta / colocaciones netas (%), que el BCRP publica como serie mensual por banco. Los datos se extraen con un script en Python que corre en una PC, se depositan versionados en una zona de aterrizaje y se suben a un Volume de Unity Catalog. Allí se procesan en Databricks Free Edition con notebooks en arquitectura medallion: bronce conserva el dato crudo, plata lo tipifica y lo valida, oro responde preguntas de negocio.

La detección de datos dudosos no es un añadido, es parte del objetivo. La serie del BCRP contiene quiebres, valores negativos imposibles para un ratio de mora y tramos de valores repetidos. El sistema los marca en lugar de ocultarlos, y el agente lo advierte al responder.

Cobertura actual: 3 bancos y 141 meses, de enero de 2015 a septiembre de 2026. El diseño admite bancos adicionales sin cambios de código. De las seis fases previstas, las dos primeras están terminadas y verificadas contra datos reales.

## Planteamiento del problema

La morosidad es el indicador que avisa primero cuando un banco se deteriora, pero la serie pública que la contiene no se puede usar tal como llega.

Un ratio de mora creciente anticipa mayores provisiones, menor utilidad y, si el deterioro es general, contracción del crédito. Por eso interesa seguirlo banco por banco y compararlo contra el sistema. El BCRP publica esa información de forma gratuita y mensual, así que el dato existe; el problema es llegar a usarlo.

### El dato público no viene listo para analizar

La API del BCRP entrega la serie en un formato pensado para mostrarse en pantalla, no para procesarse:

- Los meses llegan como texto en español abreviado ("Ene.2015"), no como fecha.
- Los valores llegan como texto, con hasta quince decimales en los años antiguos y dos en los recientes.
- Los faltantes llegan como la cadena "n.d.", que cualquier conversión numérica ingenua convierte en cero.
- La respuesta admite como máximo diez series por llamada, lo que obliga a trocear la extracción.
- La respuesta no incluye el código de la serie, solo un nombre largo, y el de un banco grande llega como "Crédito".

### Los valores mismos son sospechosos en tramos conocidos

Más grave que el formato es el contenido. La serie real contiene al menos tres anomalías identificadas:

1. Hay valores negativos entre 2015 y 2017, que solo serían legítimos si el numerador estuviera neto de provisiones. La metodología exacta del indicador queda como pregunta abierta de este proyecto.
2. En enero de 2018 la serie salta de esos valores negativos a cerca de 3, lo que apunta a un cambio de metodología o a un quiebre de serie, no a un deterioro real del crédito.
3. Hay valores que se repiten mes a mes en tramos de 2015 y 2016, patrón típico de un dato arrastrado en lugar de medido.

A esto se suma un salto de 1,7 puntos a la baja en un banco entre febrero y marzo de 2026, demasiado brusco para un indicador que normalmente se mueve por centésimas.

### El problema a resolver

Cualquier análisis que trate esta serie como un dato limpio hereda esos errores en silencio: un promedio del sistema contaminado por valores negativos, o un "banco que mejoró mucho" que en realidad es un quiebre de serie.

El problema tiene entonces dos mitades inseparables. Primero, construir un proceso reproducible que lleve el dato crudo desde la fuente pública hasta tablas consultables, sin perder la trazabilidad de lo que vino del origen. Segundo, no confiar en él: marcar explícitamente los valores dudosos y hacer que quien pregunte reciba la advertencia junto con la cifra.

## Antecedentes

La morosidad bancaria peruana está bien estudiada y bien publicada, pero no existe un indicador único ni una definición única, y esa es la primera dificultad que hereda este proyecto.

### Quién publica los datos

La Superintendencia de Banca, Seguros y AFP (SBS) es la fuente primaria: publica la información financiera mensual de cada entidad, a partir de la cual se calculan los indicadores de calidad de cartera. El BCRP recoge parte de esa información y la expone como series mensuales por banco en su portal de estadísticas, con una API pública y sin clave. Este proyecto usa la vía del BCRP, porque es la que ofrece acceso programático directo.

### No hay un solo indicador de morosidad

El estudio de referencia sobre el tema en el Perú es el informe de [Análisis de la Morosidad en el Sistema Bancario Peruano](https://cies.org.pe/wp-content/uploads/2016/07/analisis-de-la-morosidad-en-el-sistema-bancario-peruano.pdf), de Giovanna Aguilar, Gonzalo Camargo y Rosa Morales Saravia, publicado por el Instituto de Estudios Peruanos en octubre de 2004. Ese trabajo advierte que "no existe unanimidad en la discusión sobre cuál es el indicador más adecuado para evaluar los niveles de morosidad que exhibe la cartera de una entidad crediticia", y trabaja con tres medidas distintas.

| Indicador | Numerador | Denominador |
| --- | --- | --- |
| Cartera atrasada o morosa | Colocaciones vencidas y en cobranza judicial | Colocaciones totales |
| Cartera de alto riesgo | Lo anterior más refinanciadas y reestructuradas | Colocaciones totales |
| Cartera pesada | Colocaciones y créditos contingentes clasificados como deficientes, dudosos y pérdidas | Total de créditos directos y contingentes |

El mismo informe precisa qué cuenta como vencido: "los créditos vencidos comprenden las colocaciones que no han sido canceladas dentro de los quince días adicionales a la fecha pactada". Esa precisión importa, porque fija el umbral temporal del indicador.

### La literatura ya advierte que estas cifras son frágiles

El informe del IEP dedica un apartado a las limitaciones de estos indicadores, y lo que dice sostiene directamente el objetivo de detección de este proyecto. Sobre su confiabilidad, citando a Aguilar y Camargo (2004): "Dado que el registro de las colocaciones vencidas, refinanciadas, reestructuradas, así como las clasificaciones de créditos de las entidades financieras, se basan en criterios netamente contables y regulatorios (debido a que no existen mecanismos de registro a valores de mercado), la confiabilidad y exactitud de estas cifras estará en función del grado de cumplimiento de la normatividad vigente por cada entidad financiera".

Señala además dos prácticas que reducen el indicador sin que la cartera mejore. La primera es sacar del balance las colocaciones más deterioradas vendiéndolas a precios simbólicos, normalmente a una entidad vinculada. La segunda son los castigos contables de colocaciones deterioradas.

Esto cambia la lectura de una caída brusca. Una mejora repentina en la morosidad de un banco puede ser una venta de cartera o un castigo contable, no una recuperación de sus deudores. Con la serie del BCRP no se puede distinguir un caso del otro, pero sí se puede señalar el salto para que quien pregunte lo tenga en cuenta.

### El vacío que deja la literatura consultada

Las tres medidas anteriores usan **colocaciones totales** en el denominador, es decir, cifras brutas. La serie que publica el BCRP y que este proyecto consume se llama en cambio "Cartera atrasada neta / Colocaciones netas (%)".

El informe del IEP no define esa variante neta, y el portal del BCRP rechaza las consultas automatizadas a sus páginas de metodología, de modo que no fue posible confirmar qué se descuenta para llegar a las cifras netas. Es, con toda probabilidad, el descuento de provisiones. Si así fuera, los valores negativos de la serie dejarían de ser un error y pasarían a significar que las provisiones superan la cartera atrasada. Mientras no se confirme, el proyecto trata esos valores como sospechosos y los marca, sin corregirlos ni descartarlos.

### Literatura localizada para la revisión

De las fuentes siguientes solo se consultó en detalle el informe del IEP citado arriba. Las demás quedan identificadas para la revisión de literatura, y ninguna conclusión de este documento se apoya en ellas.

- [Documento de Trabajo 11-1999, BCRP](https://www.bcrp.gob.pe/docs/Publicaciones/Documentos-de-Trabajo/1999/Documento-Trabajo-11-1999.pdf): factores macroeconómicos asociados a la calidad de la cartera bancaria.
- [Documento de Trabajo 05-2001, BCRP](https://www.bcrp.gob.pe/docs/Publicaciones/Documentos-de-Trabajo/2001/Documento-Trabajo-05-2001.pdf): morosidad crediticia con un modelo de datos de panel de bancos.
- [Documento de Trabajo 2024-015, BCRP](https://www.bcrp.gob.pe/docs/Publicaciones/Documentos-de-Trabajo/2024/documento-de-trabajo-015-2024.pdf): predicción del riesgo de crédito en el sistema financiero peruano.
- [Determinantes de la morosidad crediticia del Sistema Bancario Peruano, 1998-2018](https://repositorio.pucp.edu.pe/index/handle/123456789/177190): tesis, PUCP.

### Antecedente técnico

En el plano de la ingeniería, el proyecto no parte de cero. Reutiliza el patrón ya probado en un proyecto previo del mismo autor sobre el gasto del MEF en emergencias y desastres: extracción en una PC, zona de aterrizaje versionada por fecha y hora, subida a un Volume de Unity Catalog y procesamiento en notebooks por capas. De ese proyecto se reutilizan también el módulo de subida por API de archivos y el criterio de un solo esquema por proyecto, con la capa como prefijo de tabla.

## Justificación

Las cifras de morosidad ya se publican, pero se publican sueltas y sin advertencias. Lo que falta no es el dato, es el aparato que lo vuelve comparable, trazable y cuestionable.

Una nota de prensa dice que la morosidad del sistema está en 3,1 por ciento. Con eso no se puede responder qué banco se deterioró más en los últimos doce meses, ni qué bancos están sobre el promedio del sistema, ni en qué meses la serie hace algo raro. Para eso hace falta la serie completa, por banco, con el mismo criterio en todos los meses.

### Qué aporta este proyecto

- **Comparabilidad.** Una tabla única, banco por mes, con el mismo indicador y el mismo tratamiento de faltantes, que permite ordenar, promediar y comparar contra el sistema.
- **Trazabilidad.** Cada cifra conserva de qué archivo y de qué extracción salió, así que siempre se puede volver al JSON crudo que entregó el BCRP.
- **Advertencia explícita.** Ningún publicador marca sus propios datos como dudosos. Aquí, los valores que no superan las reglas quedan apartados en cuarentena y el agente lo dice al responder.
- **Reproducibilidad.** El proceso completo se puede volver a correr desde cero, y una extracción nueva no sobrescribe las anteriores.

### Por qué importa la parte de calidad

La literatura ya advirtió que estas cifras dependen del cumplimiento normativo de cada entidad, y que una venta de cartera o un castigo contable bajan el indicador sin que ningún deudor haya pagado. Un sistema que presente la serie como un hecho limpio induce a error. Uno que marque los tramos sospechosos es útil incluso cuando no puede explicar la causa.

### Valor como proyecto de ingeniería de datos

El caso reúne, sobre datos reales y públicos, los problemas que normalmente se estudian por separado: una fuente que no entrega claves, un formato pensado para pantalla, faltantes codificados como texto, un límite de diez series por llamada, una fuente que bloquea el acceso automático cuando se la consulta demasiado seguido, y una plataforma de destino con cuota diaria y sin salida a internet.

Ninguna de esas dificultades es artificial, y resolverlas obliga a decisiones de diseño defendibles en lugar de a un guión de ejemplo.

## Objetivos

### Objetivo general

Construir un proceso reproducible que mida la morosidad de la banca peruana por banco y mes a partir de los datos públicos del BCRP, marque explícitamente los datos dudosos, y permita consultar el resultado en lenguaje natural.

### Objetivos específicos

1. **Extraer** las series mensuales del BCRP de forma automatizada y versionada, de modo que agregar un banco solo requiera una línea en un archivo de configuración y ninguna modificación de código.
2. **Conservar el dato crudo** en Databricks sin transformarlo, con el archivo y la extracción de origen registrados en cada fila, de forma que toda cifra se pueda rastrear hasta el JSON que entregó la fuente.
3. **Tipificar y validar** la serie: convertir el mes en español a fecha, el valor de texto a número y los faltantes a nulo, apartando en una tabla de cuarentena toda fila que no cumpla las reglas, en lugar de descartarla en silencio.
4. **Calcular los indicadores de negocio**: morosidad por banco y mes, promedio del sistema por mes, posición de cada banco frente a ese promedio y variación en los últimos doce meses.
5. **Detectar y marcar anomalías**, con el criterio de que el sistema debe reconocer por sí solo los tres casos ya identificados: los valores negativos de 2015 a 2017, el quiebre de enero de 2018 y los tramos de valores repetidos.
6. **Encadenar el proceso** en un Job que ejecute los notebooks en orden y falle de forma visible cuando una validación no pase.
7. **Exponer las tablas a un agente** que responda preguntas en español y advierta cuándo la cifra que entrega se apoya en un dato marcado como dudoso.

### Criterio de éxito

El proyecto se considera logrado si un tercero puede clonar el repositorio, ejecutar la extracción y los notebooks sobre una cuenta propia de Databricks Free Edition, obtener las mismas tablas, y preguntarle al agente cuáles son los bancos más deteriorados recibiendo una respuesta correcta y con sus advertencias.

## Preguntas de investigación

Las preguntas se agrupan en tres niveles: las que el agente debe responder, las que el sistema debe hacerse sobre su propio dato, y las que aún no tienen respuesta.

### Preguntas de negocio

Son el criterio de aceptación del agente. Si no las responde bien, el proyecto no cumplió su objetivo.

1. ¿Qué bancos empeoraron más su morosidad en los últimos doce meses?
2. ¿Qué bancos están por encima del promedio del sistema, y por cuánto?
3. ¿En qué meses hay saltos atípicos o datos sospechosos?
4. ¿Cómo evolucionó la morosidad de un banco dado, mes a mes, frente al sistema?

### Preguntas sobre la calidad del dato

Estas las responde la capa de validación, y su respuesta queda escrita en las tablas, no solo en un informe.

1. ¿Qué valores no son convertibles a número, y cuántos faltantes trae cada serie?
2. ¿Hay meses duplicados o ausentes dentro de una misma serie?
3. ¿Qué variaciones mensuales son demasiado grandes para ser creíbles en este indicador?
4. ¿Qué tramos repiten el mismo valor más meses de lo que cabe esperar?
5. ¿Coincide el valor de un mes entre dos extracciones distintas, o la fuente revisó el pasado?

La última merece énfasis. Como cada extracción se guarda por separado, el sistema puede detectar que el BCRP cambió retroactivamente un dato ya publicado, algo que se perdería si cada carga sobrescribiera la anterior.

### Preguntas abiertas

No tienen respuesta al cierre de este documento y condicionan la interpretación de los resultados.

1. ¿Qué se descuenta exactamente para obtener la "cartera atrasada neta" y las "colocaciones netas" de la serie del BCRP? Si es el descuento de provisiones, los valores negativos son legítimos y el sistema deberá dejar de tratarlos como sospechosos.
2. ¿El quiebre de enero de 2018 corresponde a un cambio de metodología del publicador, y afecta por igual a todos los bancos o solo a algunos?
3. ¿Permite Databricks Free Edition montar un agente propio con funciones de Unity Catalog como herramientas, o solo la consulta en lenguaje natural sobre tablas?

## Marco conceptual

### El indicador

La morosidad, o cartera atrasada, es la proporción de la cartera de créditos que no se está pagando. En su forma estándar, según el informe del IEP, es el ratio entre las colocaciones vencidas y en cobranza judicial sobre las colocaciones totales. Un crédito se considera vencido cuando no se canceló dentro de los quince días posteriores a la fecha pactada.

La serie que este proyecto consume es la variante neta que publica el BCRP: cartera atrasada neta sobre colocaciones netas, expresada en porcentaje. Lo que se descuenta para llegar a las cifras netas no está confirmado, y por eso figura entre las preguntas abiertas.

### Arquitectura medallion

Es la convención de organizar el procesamiento en tres capas sucesivas, cada una con una responsabilidad única. Su utilidad está en que el dato original nunca se pierde: cada capa deja un rastro al que se puede volver.

- **Bronce**: el dato tal como llegó, sin convertir ni corregir nada, más columnas que registran de dónde salió.
- **Plata**: el dato con tipos correctos, limpio y validado, y lo que no cumple las reglas apartado en cuarentena.
- **Oro**: tablas construidas para responder preguntas de negocio, ya agregadas y calculadas.

La separación importa cuando el dato de origen es dudoso. Si la limpieza ocurriera en la extracción, no habría forma de demostrar qué entregó realmente la fuente.

### Zona de aterrizaje y cuarentena

La **zona de aterrizaje** es la carpeta donde el extractor deposita los archivos crudos antes de que nada los toque. Aquí cada corrida escribe en su propia subcarpeta con fecha y hora, de modo que ninguna extracción sobrescribe otra y se puede comparar lo que la fuente dijo en dos momentos distintos.

La **cuarentena** es una tabla aparte donde van las filas que no pasan las reglas de validación, junto con el motivo del rechazo. Es lo contrario de filtrar: la fila no desaparece, cambia de sitio y queda contabilizada.

### Unity Catalog, esquemas y Volumes

Unity Catalog es la capa de gobierno de datos de Databricks. Organiza los objetos en tres niveles, catálogo, esquema y tabla, y añade los **Volumes**, que son ubicaciones gobernadas para archivos que no son tablas, como los JSON crudos de este proyecto. Un Volume gestionado se crea con `CREATE VOLUME` sin la cláusula `EXTERNAL`, y sus archivos se leen bajo la ruta `/Volumes/catalogo/esquema/volume/`, según la [documentación de CREATE VOLUME](https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-ddl-create-volume).

### Agente de datos

Un agente de datos traduce una pregunta en lenguaje natural a consultas sobre tablas y devuelve una respuesta redactada. Este proyecto contempla dos formas, en este orden:

- **Genie**, la consulta en lenguaje natural que Databricks ofrece sobre tablas existentes. La página de Free Edition menciona la capacidad de "usar Genie para interactuar y visualizar datos mediante indicaciones en lenguaje natural" ([Free Edition](https://docs.databricks.com/aws/en/getting-started/free-edition)).
- **Agente propio con herramientas**, donde las reglas de negocio se escriben como funciones de Unity Catalog y el agente las invoca en lugar de redactar SQL libre. Es la opción más controlable, porque la definición de "empeoró" o "dato dudoso" queda fijada en una función y no en la interpretación del modelo.

## Fuente de datos

La fuente es la API de series estadísticas del BCRP, pública y sin clave de acceso. Su formato es:

```
https://estadisticas.bcrp.gob.pe/estadisticas/series/api/[códigos separados por -]/json/[inicio]/[fin]
```

Sus reglas de uso, comprobadas contra la API en servicio: admite como máximo diez códigos por llamada, todos de la misma frecuencia, y hay que pedir siempre el formato `json`, porque el `csv` llega envuelto en HTML.

### Series utilizadas

Todas corresponden al indicador "Cartera atrasada neta / Colocaciones netas (%)" del grupo "Indicadores de las empresas bancarias", en frecuencia mensual.

| Código | Banco | Nombre que devuelve la API |
| --- | --- | --- |
| PN07729EM | BCP | Indicadores de las empresas bancarias - Cartera atrasada neta / Colocaciones netas (%) - Crédito |
| PN07730EM | Interbank | ... - Interbank |
| PN07735EM | Financiero | ... - Financiero |

La cobertura actual es parcial y deliberada: se verificaron tres códigos antes de ampliar. El diseño admite el resto de los bancos agregando una línea por código en el archivo de configuración.

Periodo obtenido: 141 meses, de enero de 2015 a septiembre de 2026. El último mes disponible puede ser anterior al solicitado, porque la fuente publica con rezago.

### Hallazgos sobre el formato de la respuesta

Ninguno de estos puntos está documentado por la fuente. Todos se establecieron probando la API, y cada uno obligó a una decisión de diseño.

1. **La respuesta no incluye el código de la serie.** Solo trae un nombre largo por serie, y el orden en que aparecen es el orden en que se pidieron los códigos. La posición es, por tanto, la única llave entre un valor y su banco.
2. **El nombre no identifica al banco de forma obvia.** La serie de BCP llega como "Crédito", por Banco de Crédito, de modo que emparejar por nombre tampoco es fiable.
3. **Los meses vienen como texto en español abreviado**, del tipo "Ene.2015".
4. **Los faltantes vienen como la cadena "n.d."**, no como nulo ni como campo ausente.
5. **Cada archivo es un solo objeto JSON repartido en muchas líneas**, no un JSON por línea, lo que obliga a leerlo en modo multilínea.
6. **La respuesta llega con tipo de contenido `text/html`** aunque el cuerpo sea JSON válido.
7. **Un código inexistente se omite en silencio** si va acompañado de códigos válidos. Se detecta solo porque llegan menos series de las pedidas.
8. **Si todos los códigos son inexistentes, la respuesta es una página HTML** de protección contra robots, no un error estructurado.
9. **La fuente bloquea el acceso automático** cuando se la consulta con demasiada frecuencia, devolviendo HTTP 403 incluso para códigos válidos que antes funcionaban. El bloqueo es temporal y alcanza también a las páginas web de metodología.

El noveno punto tiene consecuencias de método, no solo técnicas: limita la frecuencia con que se puede verificar la fuente y fue lo que impidió confirmar la definición del indicador neto durante la redacción de este documento.

## Metodología y arquitectura

El proyecto se construye por fases, y cada fase se valida contra los datos reales antes de pasar a la siguiente. No se avanza sobre una capa cuyo resultado no se haya comprobado.

```text
ZONA 1 — PC (on-premise): depende de la fuente pública

┌────────────────────────────────────────────────────────────────────┐
│ BCRP · API pública de estadísticas                                 │
│ series mensuales por banco, sin clave de acceso                    │
└────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────┐
│ extraer_bcrp.py                                                    │
│ lotes de hasta 10 códigos; descarga y valida TODO                  │
│ antes de escribir nada en disco                                    │
└────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────┐
│ landing/AAAA-MM-DD_HHMMSS/                                         │
│ lote_N.json (JSON crudo, byte a byte)                              │
│ manifiesto.json (qué banco es cada posición)                       │
└────────────────────────────────────────────────────────────────────┘

══════════════════════════════════════════════════════════════════════
  FRONTERA · ÚNICO CRUCE: subir_a_volume.py → PUT /api/2.0/fs/files
══════════════════════════════════════════════════════════════════════

ZONA 2 — Databricks Free Edition: depende solo de archivos ya bajados

┌────────────────────────────────────────────────────────────────────┐
│ Volume gestionado de Unity Catalog                                 │
│ /Volumes/workspace/morosidad/landing/<AAAA-MM-DD_HHMMSS>/          │
└────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────┐
│ BRONCE · bronce_valores + bronce_series                            │
│ el dato crudo como texto, con columnas de trazabilidad             │
└────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────┐
│ PLATA · plata_morosidad + plata_cuarentena                         │
│ mes español → fecha, texto → número, n.d. → nulo,                  │
│ y a cuarentena lo que no pase las reglas                           │
└────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────┐
│ ORO · tablas listas para responder                                 │
│ morosidad por banco y mes, promedio del sistema, alertas           │
└────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────┐
│ AGENTE · etapa 1 Genie, etapa 2 funciones de Unity Catalog         │
│ responde en español y advierte cuando el dato es dudoso            │
└────────────────────────────────────────────────────────────────────┘
```

Los archivos cruzan la frontera una sola vez, en el cruce marcado. Todo lo que ocurre encima de ella depende de la fuente pública; todo lo que ocurre debajo depende solo de archivos ya descargados.

### Por qué la extracción no corre en Databricks

Esta es la decisión de arquitectura que determina todo lo demás. Databricks Free Edition restringe la salida a internet: el acceso "está restringido a un conjunto limitado de dominios de confianza", según sus [limitaciones publicadas](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations), y el BCRP no está entre ellos.

En consecuencia, la extracción corre en una PC y Databricks recibe archivos, no llamadas a la fuente. El efecto secundario es favorable: la plataforma nunca depende de la disponibilidad del BCRP, y el bloqueo temporal por exceso de consultas no interrumpe el procesamiento de lo ya descargado.

### Decisiones de diseño y su motivo

| Decisión | Motivo |
| --- | --- |
| Una subcarpeta por extracción, con fecha y hora | Ninguna corrida sobrescribe otra; permite detectar que la fuente revisó el pasado |
| Guardar el JSON byte por byte, sin reformatear | El crudo es la evidencia de lo que entregó la fuente |
| Validar antes de escribir en disco | Una extracción fallida no deja una carpeta a medias |
| Un manifiesto por extracción | La respuesta no trae códigos; sin él la extracción no se puede interpretar en el futuro |
| Reconstruir las tablas completas en cada corrida | A este volumen es más simple y más auditable que una carga incremental |
| Fallar de forma visible si una validación no cuadra | Una tabla incompleta que no avisa es peor que un proceso detenido |

### Cómo se verifica

La verificación distingue tres grados, y el documento es explícito sobre cuál aplica a cada afirmación:

1. **Documentado**: respaldado por una página de la documentación oficial, citada.
2. **Comprobado**: ejecutado contra los datos o la plataforma reales, aunque la documentación no lo cubra.
3. **Sin verificar**: supuesto razonable todavía no contrastado, marcado como tal.

Las consultas de transformación se probaron ejecutándolas contra los datos reales en el SQL warehouse antes de escribirlas en los notebooks, de modo que el código entregado no es código supuesto. Los controles de integridad acompañan a cada carga: el número de filas debe igualar meses por series, toda cifra debe tener su entrada en el manifiesto, y el nombre de la serie debe coincidir entre las dos tablas de bronce.

## Diseño de las capas

Todas las tablas viven en un solo esquema, `workspace.morosidad`, con la capa como prefijo del nombre. Un esquema por proyecto mantiene junto lo que se consulta junto y evita multiplicar permisos.

| Capa | Tabla | Una fila por | Estado |
| --- | --- | --- | --- |
| Bronce | `bronce_valores` | archivo, mes y posición | Construida |
| Bronce | `bronce_series` | archivo y posición | Construida |
| Plata | `plata_morosidad` | banco y mes | Diseñada |
| Plata | `plata_cuarentena` | fila rechazada y motivo | Diseñada |
| Oro | `oro_morosidad_mensual` | banco y mes, con el sistema y la variación | Diseñada |
| Oro | `oro_alertas` | anomalía detectada | Diseñada |

### Bronce: dos tablas, ningún cruce

Bronce carga los archivos tal cual, sin convertir nada: todos los valores siguen siendo texto y los `n.d.` permanecen intactos. Hay dos tablas porque hay dos tipos de archivo de origen, y bronce no cruza información.

Cada fila lleva cuatro columnas de trazabilidad: la carpeta de extracción, el archivo, la fecha de extracción y el momento en que el notebook cargó la fila.

### El problema de la posición, y su solución

Este es el hallazgo técnico central del proyecto. Como la respuesta del BCRP no trae el código de la serie, lo único que une un valor con su banco es su posición en el arreglo de valores. Y esa posición depende del orden en que estaban los códigos en el archivo de configuración en el momento de extraer.

La consecuencia es seria: si más adelante se inserta un banco en medio de ese archivo, los JSON ya descargados quedan sin forma fiable de interpretarse, y las cifras históricas se atribuirían al banco equivocado sin que nada falle de manera visible.

La solución es que cada extracción se autodescriba. El extractor escribe, junto a los JSON crudos, un manifiesto que registra para cada posición el código, el nombre corto del banco y el nombre largo que devolvió la API. Guardar también ese nombre largo permite un control adicional: si el nombre que trae el valor no coincide con el que registró el manifiesto, la posición se desalineó y la carga se detiene.

### Plata: tipificar y apartar

Plata convierte y valida, y es donde el dato se vuelve utilizable:

- El mes en español abreviado pasa a fecha.
- El valor de texto pasa a número decimal, con el punto como separador.
- Los `n.d.` pasan a nulo, nunca a cero.
- Las dos tablas de bronce se cruzan por carpeta, archivo y posición, con lo que cada cifra queda asociada a su banco y su código.
- Si un mes aparece en varias extracciones, se conserva el de la extracción más reciente y se registra la discrepancia.

Lo que no cumple una regla no se descarta: va a la tabla de cuarentena con el motivo, y el recuento de cuarentena forma parte del resultado de la corrida.

### Oro: responder preguntas

Oro existe para las preguntas de negocio, y su forma se deriva de ellas. La tabla principal entrega, por banco y mes, la morosidad, el promedio del sistema de ese mes, la diferencia contra ese promedio y la variación respecto a doce meses antes. La tabla de alertas entrega una fila por anomalía detectada, con el banco, el mes, el tipo de anomalía y su magnitud.

Una advertencia metodológica sobre el promedio del sistema: con tres bancos no es representativo de la banca peruana, y conviene calcularlo como promedio simple de los bancos cargados, declarando cuántos son. Confundirlo con la morosidad del sistema que publica el regulador sería un error de lectura.

## Diseño del agente

El agente es la capa que convierte las tablas en respuestas, y se construye en dos etapas deliberadamente desiguales: primero la que no requiere código, después la que da control.

### Etapa 1: Genie sobre las tablas de oro

Genie responde en lenguaje natural sobre tablas existentes, sin que haya que programar nada. Se usa primero por una razón de método: si Genie no logra responder las preguntas de negocio, el problema está en la forma de las tablas de oro, no en el agente. Es, en ese sentido, una prueba de diseño de la capa de oro.

Lo que Genie necesita no es código sino contexto, y eso se prepara desde la capa de oro:

- Comentarios en cada tabla y cada columna, en español, que digan qué mide y en qué unidad.
- Nombres de columna sin ambigüedad, que distingan la morosidad del banco de la del sistema.
- Las definiciones de negocio resueltas en la tabla, no dejadas al modelo: la variación a doce meses ya calculada, la diferencia contra el promedio ya calculada.
- Preguntas de ejemplo registradas en el espacio de Genie, tomadas de las preguntas de investigación.

La limitación esperada es que Genie redacta SQL libre, de modo que la definición de "empeoró" o de "dato sospechoso" queda a su criterio en cada consulta.

### Etapa 2: agente propio con funciones de Unity Catalog como herramientas

La segunda etapa fija esas definiciones. Cada regla de negocio se escribe como una función de Unity Catalog, y el agente invoca funciones en lugar de redactar consultas. La definición deja de ser una interpretación y pasa a ser código versionado.

| Función | Devuelve | Pregunta que atiende |
| --- | --- | --- |
| `morosidad_banco(banco, desde, hasta)` | La serie mensual del banco con su marca de calidad | Evolución de un banco |
| `empeoraron_ultimos_12m(n)` | Los n bancos con mayor aumento, en puntos porcentuales | Qué bancos empeoraron más |
| `sobre_promedio_sistema(mes)` | Bancos por encima del promedio y su diferencia | Qué bancos están sobre el promedio |
| `alertas(banco, desde, hasta)` | Las anomalías detectadas, con tipo y magnitud | En qué meses hay datos sospechosos |

La ventaja práctica es la reproducibilidad de la respuesta: dos preguntas equivalentes devuelven la misma cifra, porque ejecutan la misma función.

### La advertencia no es opcional

El requisito de avisar cuando un dato es dudoso no se resuelve con una instrucción al modelo, que puede omitirla. Se resuelve en la estructura de los datos: cada función devuelve, junto a la cifra, la marca de calidad y su motivo, y las filas en cuarentena nunca entran en los cálculos sin quedar contabilizadas.

Así, el agente no puede entregar una cifra marcada sin tener la marca delante. Un ejemplo del comportamiento esperado: ante la caída del banco Financiero entre febrero y marzo de 2026, la respuesta debe dar los 1,7 puntos y señalar que la magnitud del salto es atípica para este indicador, en lugar de presentarla como una mejora.

### Cómo se evaluará

La evaluación usa casos con respuesta conocida, no una impresión de calidad:

1. Las cuatro preguntas de negocio, contrastadas contra el resultado de la consulta SQL equivalente.
2. Los tres casos de alerta conocidos, que el agente debe señalar sin que se le pregunte por ellos explícitamente.
3. Una pregunta sobre un banco que no está cargado, ante la cual debe decir que no tiene el dato en lugar de estimarlo.

### Lo que falta confirmar

Que Genie esté disponible en Free Edition está sugerido pero no afirmado por la documentación: la página de la edición menciona el uso de Genie para consultar datos en lenguaje natural, sin nombrar los espacios de Genie. Que se puedan registrar funciones de Unity Catalog como herramientas de un agente, y la disponibilidad del marco de agentes de Mosaic AI, no aparecen en ninguna de las dos páginas de Free Edition consultadas. Ambos puntos se verificarán al llegar a esta fase, y el diseño prevé que la etapa 1 sea útil por sí sola si la etapa 2 no fuera posible.

## Restricciones de la plataforma

El proyecto corre sobre Databricks Free Edition, cuyas limitaciones no son un detalle de implementación: condicionan la arquitectura. Lo que sigue separa lo que la documentación afirma de lo que hubo que comprobar.

### Documentado

Todas estas afirmaciones provienen de las [limitaciones de Free Edition](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations), salvo donde se indica otra fuente.

| Restricción | Efecto en el proyecto |
| --- | --- |
| Solo cómputo serverless; "las configuraciones de cómputo personalizadas no son compatibles" | No hay clústeres a medida; los notebooks corren sobre el cómputo que la plataforma asigna |
| "Un SQL warehouse, limitado a un tamaño de clúster `2X-Small`" | Suficiente para este volumen; obliga a no abusar de reconstrucciones |
| Salida a internet restringida a un conjunto limitado de dominios de confianza | **Determinante**: la extracción debe correr fuera de la plataforma |
| Cuota diaria sin cifra publicada; al excederla, el cómputo "se apagará y quedará no disponible por el resto del día" | No se puede dimensionar por adelantado; conviene no repetir cargas sin motivo |
| Máximo de 5 tareas de job concurrentes por cuenta | Suficiente para una cadena secuencial de notebooks |
| R y Scala no soportados | Sin efecto: el proyecto usa Python y SQL |
| Sin acuerdo de nivel de servicio y sin uso comercial permitido | El proyecto es de portafolio, no operativo |

Además, la sintaxis y los permisos para crear un Volume gestionado están documentados: hacen falta `USE CATALOG`, `USE SCHEMA` y `CREATE VOLUME` sobre el esquema ([CREATE VOLUME](https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-ddl-create-volume)). La lectura de archivos desde el Volume usa `read_files`, que expone el origen de cada fila en una columna `_metadata` con `file_path`, `file_name` y `file_modification_time`, y que no aparece en un `SELECT *` sino que debe pedirse explícitamente ([read_files](https://docs.databricks.com/aws/en/sql/language-manual/functions/read_files)).

### Comprobado, no documentado

Las páginas de Free Edition no mencionan estos puntos. Se establecieron ejecutándolos sobre el entorno real el 21 de noviembre de 2026.

- **La API de archivos funciona** con un token personal de acceso: las operaciones de creación de carpeta y subida de archivo al Volume se completaron correctamente.
- **Se pueden crear esquemas y Volumes gestionados** desde el SQL warehouse, de forma idempotente.
- **`read_files` con lectura multilínea y columna de metadatos** lee sin problema los JSON del Volume en el warehouse `2X-Small`.
- **Las celdas de texto de un notebook guardado como archivo `.py`** se marcan con un comentario de notebook; la página de importación y exportación de notebooks documenta el separador de celdas y la primera línea, pero no cómo marcar una celda de texto ([notebooks](https://docs.databricks.com/aws/en/notebooks/notebook-export-import)).

### Restricción del lado de la fuente

A las limitaciones de la plataforma se suma una de la fuente, descubierta durante la redacción de este documento: el BCRP bloquea temporalmente el acceso automático cuando recibe consultas frecuentes, y devuelve HTTP 403 tanto en la API como en sus páginas web. El diseño debe asumir que la fuente no está siempre disponible, espaciar las extracciones y no reintentar un 403 de inmediato.

## Calidad del dato y casos de alerta

Los casos que siguen se midieron sobre la extracción del 21 de noviembre de 2026: 141 meses y tres bancos. Sirven de prueba de aceptación del detector, porque la respuesta correcta se conoce de antemano.

### Caso 1: valores negativos, con un límite temporal exacto

BCP e Interbank presentan **36 meses negativos cada uno, de enero de 2015 a diciembre de 2017**. Financiero no tiene ninguno. Que los negativos terminen justo en diciembre de 2017 es el dato revelador: no se extinguen gradualmente, se cortan.

### Caso 2: el quiebre de enero de 2018

En el paso de diciembre de 2017 a enero de 2018 las tres series saltan a la vez, y los dos bancos que venían en negativo son los que saltan más.

| Banco | Dic. 2017 | Ene. 2018 | Variación |
| --- | --- | --- | --- |
| Interbank | -0,98 | 2,90 | +3,88 puntos |
| BCP | -0,21 | 3,02 | +3,23 puntos |
| Financiero | 2,51 | 3,79 | +1,29 puntos |

Un deterioro simultáneo de esta magnitud en un solo mes no tiene lectura económica razonable. Lo coherente con el fin abrupto de los negativos es un cambio de definición del indicador por parte del publicador. Tratar ese salto como un empeoramiento del crédito sería el error de interpretación más grave que permite esta serie.

### Caso 3: la caída de Financiero en 2026

Financiero pasa de **6,58 en febrero de 2026 a 4,87 en marzo de 2026: una caída de 1,71 puntos en un mes**. Es la tercera variación mensual más grande de toda la muestra, después de los dos saltos de enero de 2018, y la mayor que no corresponde al quiebre de serie.

### Caso 4: los valores repetidos no son lo que parecen

Este caso corrige una sospecha inicial. Revisada la serie a precisión completa, **no hay tramos de valores repetidos en BCP en 2015 ni 2016**: el único caso de dos meses con el valor exactamente igual en toda la muestra es BCP en junio y julio de 2025, con 3,47.

La repetición aparece al redondear. La API declara que la serie se publica con un decimal, y a esa precisión BCP muestra 12 tramos de tres meses o más con el mismo valor, incluido uno de **ocho meses seguidos en -0,4, de abril a noviembre de 2016**. Interbank muestra 13 tramos equivalentes.

La conclusión operativa es concreta: la regla que detecta valores repetidos debe evaluarse sobre el valor a precisión completa. Si se aplicara sobre el valor redondeado, generaría decenas de falsas alarmas, muchas en años recientes donde no hay nada anormal.

### Caso 5: la precisión publicada cambia sin aviso

Hallazgo no previsto, visible en las tres series a la vez. El número de decimales que entrega la fuente cambia en bloque:

- De enero de 2015 a abril de 2024: entre 14 y 15 decimales.
- Mayo y junio de 2024: 2 decimales.
- De julio a octubre de 2024: 14 decimales.
- Desde noviembre de 2024: 2 decimales.

No altera los valores, pero delata que el proceso de publicación del BCRP cambió al menos dos veces, lo que refuerza la conveniencia de conservar cada extracción por separado.

### Reglas de validación

| Regla | Qué detecta | Destino |
| --- | --- | --- |
| El valor debe convertirse a número | Texto inesperado de la fuente | Cuarentena |
| El mes debe convertirse a fecha válida | Abreviatura desconocida o corrupta | Cuarentena |
| Cada banco y mes debe aparecer una sola vez por extracción | Duplicados | Cuarentena |
| Toda cifra debe tener entrada en el manifiesto | Extracción sin manifiesto | Carga detenida |
| El nombre de la serie debe coincidir con el del manifiesto | Posiciones desalineadas | Carga detenida |
| El valor no debe ser negativo | Tramo 2015-2017 | Alerta, no cuarentena |
| La variación mensual no debe superar el umbral | Enero de 2018 y Financiero en 2026 | Alerta |
| El valor exacto no debe repetirse por más de dos meses | Dato arrastrado | Alerta |
| La serie no debe tener meses ausentes | Huecos en el calendario | Alerta |

La distinción entre cuarentena y alerta es intencional. A cuarentena va lo que no se puede usar; a alerta, lo que se puede usar pero hay que advertir. Un valor negativo es un número perfectamente operable: el problema no es calcular con él, es presentarlo sin contexto.

## Avance

Dos de las seis fases están terminadas. El estado se comprobó de nuevo el 5 de diciembre de 2026: los archivos locales están intactos y las tablas siguen vivas en Databricks.

### Lo construido

| Componente | Función | Estado |
| --- | --- | --- |
| `extraer_bcrp.py` | Extrae las series del BCRP a la zona de aterrizaje y escribe el manifiesto | Ejecutado contra la API real |
| `subir_a_volume.py` | Sube una extracción al Volume con la API de archivos | Ejecutado contra el workspace real |
| `credenciales.py`, `consola.py` | Carga de credenciales y corrección de la consola de Windows | En uso |
| `probar_databricks.py` | Prueba de conexión, solo lectura | Ejecutado |
| `00_preparacion.py` | Crea el esquema y el Volume | SQL ejecutado; notebook no ejecutado |
| `01_bronce.py` | Construye las dos tablas de bronce y las valida | SQL ejecutado; notebook no ejecutado |

### Resultado medido

- Extracción: 3 series, 141 meses, de enero de 2015 a septiembre de 2026, sin ningún faltante.
- `bronce_valores`: 423 filas, que son exactamente 141 meses por 3 series.
- `bronce_series`: 3 filas con el mapeo de posición a código y banco.
- Controles de integridad: cero filas sin manifiesto y cero nombres desalineados.

### Qué está verificado y qué no

Todo el SQL de transformación se ejecutó contra los datos reales a través del SQL warehouse, y las tablas resultantes se comprobaron fila por fila contra el JSON crudo. El cruce por posición devuelve el banco correcto, confirmado con el caso de Financiero en febrero y marzo de 2026.

Lo que no se ha ejecutado son los notebooks como notebooks. Las funciones propias del entorno de notebook, los widgets de parámetros, el listado de archivos del Volume y la visualización de resultados solo corren dentro de Databricks. Es la primera comprobación pendiente, y es la condición para considerar cerrada la fase 2.

### Pendientes antes de continuar

1. **Ejecutar los dos notebooks** en la interfaz de Databricks, de principio a fin.
2. **Completar la lista de bancos.** Con tres bancos, el promedio del sistema no es representativo, y la capa de oro depende de ese promedio para dos de las cuatro preguntas de negocio.
3. **Decidir qué hacer con dos extracciones antiguas** que quedaron en la zona de aterrizaje antes de que existiera el manifiesto. No son utilizables por el proceso actual y no se han subido al Volume.

## Plan de trabajo

Cada fase se cierra con su resultado verificado antes de abrir la siguiente. El orden no es arbitrario: cada capa consume lo que produjo la anterior.

| Fase | Entrega | Estado |
| --- | --- | --- |
| 1 | Extractor local, zona de aterrizaje versionada y manifiesto | Terminada |
| 2 | Subida al Volume y notebooks de bronce con sus controles | Terminada, salvo la ejecución de los notebooks |
| 3 | Notebook de plata: tipificado, cruce y tabla de cuarentena | Siguiente |
| 4 | Notebooks de oro: indicadores de negocio y tabla de alertas | Pendiente |
| 5 | Diseño del Job que encadena los notebooks | Pendiente |
| 6 | Agente: Genie y, si la plataforma lo permite, agente con herramientas | Pendiente |

### Diseño del Job

El Job cubre solo la parte que corre en Databricks. La extracción y la subida ocurren en la PC, así que no pueden ser tareas del Job: se ejecutan a mano o con el programador de tareas del sistema operativo, y el Job se dispara después.

La cadena prevista es estrictamente secuencial, con tres tareas encadenadas por dependencia: bronce, luego plata, luego oro. La preparación del esquema y el Volume queda fuera, porque se ejecuta una sola vez.

Dos criterios de diseño:

- **Cada tarea depende del éxito de la anterior.** Si bronce detecta que una extracción no trae manifiesto, falla y plata no corre. Es preferible no tener tablas nuevas a tener tablas con el banco equivocado.
- **Las validaciones fallan la tarea, no solo registran un aviso.** Un proceso que termina en verde con datos incompletos es la peor salida posible, porque nadie vuelve a mirarlo.

La restricción de Free Edition de cinco tareas concurrentes por cuenta no afecta a este diseño, que nunca ejecuta más de una tarea a la vez. La cuota diaria sí aconseja no programar el Job con frecuencia alta: la fuente publica una vez al mes, de modo que una ejecución mensual basta.

## Limitaciones y trabajo futuro

### Limitaciones del alcance

- **Cobertura parcial.** Con tres bancos, lo que el sistema llama promedio del sistema es el promedio de los bancos cargados, no la morosidad de la banca peruana. Debe presentarse siempre con el número de bancos incluidos.
- **Un solo indicador.** El proyecto sigue la cartera atrasada neta. No cubre la cartera de alto riesgo ni la cartera pesada, que según la literatura dan una lectura más severa de la calidad de cartera.
- **La definición del indicador neto no está confirmada.** Mientras no se resuelva, la interpretación de los 36 meses negativos queda abierta, y con ella la decisión de tratarlos como alerta o como valor normal.
- **El sistema detecta, no explica.** Puede señalar un salto brusco, pero no distinguir una recuperación real de una venta de cartera o un castigo contable. Esa distinción exigiría datos de balance que la serie no contiene.

### Limitaciones técnicas

- **La plataforma no ofrece garantía de servicio** y tiene una cuota diaria sin cifra publicada, de modo que una corrida puede quedar interrumpida sin aviso previo.
- **La fuente bloquea el acceso automático** ante consultas frecuentes, lo que limita la verificación y obliga a espaciar las extracciones.
- **Los notebooks no se han ejecutado** en el entorno de notebook, solo su SQL en el warehouse.

### Trabajo futuro

En orden de valor:

1. **Completar los bancos** del grupo de indicadores de empresas bancarias, lo que vuelve significativa la comparación contra el sistema.
2. **Incorporar la serie agregada del sector** como contraste independiente: si el agregado publicado por el BCRP también quiebra en enero de 2018, queda confirmado que el quiebre es del publicador y no de los bancos.
3. **Resolver la definición del indicador neto**, consultando la metodología del BCRP por una vía que no dependa del acceso automatizado.
4. **Explotar la comparación entre extracciones** para detectar revisiones retroactivas, una capacidad que el diseño ya habilita y que ninguna consulta usa todavía.
5. **Contrastar contra la fuente primaria**, la información financiera mensual de la SBS, para validar algunos puntos de la serie del BCRP.
6. **Añadir los otros indicadores de calidad de cartera**, que permitirían ver si un banco mejora en mora mientras empeora en cartera refinanciada.

## Referencias

Datos extraídos el 21 de noviembre de 2026; páginas de documentación consultadas el 21 de noviembre y el 5 de diciembre de 2026.

### Fuente de datos

- API de series estadísticas del BCRP, `https://estadisticas.bcrp.gob.pe/estadisticas/series/api/`. Consultada directamente para las series PN07729EM, PN07730EM y PN07735EM. Es la fuente de todas las cifras de este documento.
- [Indicadores de las empresas bancarias, BCRP](https://estadisticas.bcrp.gob.pe/estadisticas/series/mensuales/indicadores-de-las-empresas-bancarias): página del grupo de series. No fue posible abrirla de forma automatizada, porque el sitio responde HTTP 403 a las consultas no interactivas.

### Literatura consultada

- Aguilar, G., Camargo, G. y Morales Saravia, R. (2004). [Análisis de la Morosidad en el Sistema Bancario Peruano. Informe final de investigación](https://cies.org.pe/wp-content/uploads/2016/07/analisis-de-la-morosidad-en-el-sistema-bancario-peruano.pdf). Instituto de Estudios Peruanos, octubre de 2004. Fuente de las definiciones de cartera atrasada, cartera de alto riesgo y cartera pesada, y de las advertencias sobre la confiabilidad de estos indicadores.

### Literatura localizada, no consultada en detalle

Se identifica para la revisión de literatura. Ninguna afirmación de este documento se apoya en ella.

- [Documento de Trabajo 11-1999](https://www.bcrp.gob.pe/docs/Publicaciones/Documentos-de-Trabajo/1999/Documento-Trabajo-11-1999.pdf), BCRP.
- [Documento de Trabajo 05-2001](https://www.bcrp.gob.pe/docs/Publicaciones/Documentos-de-Trabajo/2001/Documento-Trabajo-05-2001.pdf), BCRP.
- [Documento de Trabajo 015-2024](https://www.bcrp.gob.pe/docs/Publicaciones/Documentos-de-Trabajo/2024/documento-de-trabajo-015-2024.pdf), BCRP: predicción del riesgo de crédito en el sistema financiero peruano.
- [Determinantes de la morosidad crediticia del Sistema Bancario Peruano para el periodo 1998-2018](https://repositorio.pucp.edu.pe/index/handle/123456789/177190). Tesis, PUCP.

### Documentación técnica

Todas de `docs.databricks.com/aws/en/`:

- [Databricks Free Edition](https://docs.databricks.com/aws/en/getting-started/free-edition): alcance de la edición y mención de Genie.
- [Free Edition limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations): cómputo serverless, tamaño del SQL warehouse, cuota diaria, salida a internet restringida, límite de tareas de job.
- [CREATE VOLUME](https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-ddl-create-volume): sintaxis y permisos para crear un Volume gestionado.
- [read_files](https://docs.databricks.com/aws/en/sql/language-manual/functions/read_files): lectura de archivos del Volume y columna `_metadata`.
- [Opciones de lectura de datos](https://docs.databricks.com/aws/en/spark/api-options): opción de lectura multilínea para JSON.
- [Exportar e importar notebooks](https://docs.databricks.com/aws/en/notebooks/notebook-export-import): formato de un notebook guardado como archivo fuente.
