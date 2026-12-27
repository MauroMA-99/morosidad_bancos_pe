# Seguimiento y detección de deterioro financiero en las cajas municipales del Perú

8 de diciembre de 2026 · Mauro

Proyecto de investigación aplicada en ingeniería de datos

## Resumen

![Flujo del proyecto: de la estadística mensual de la SBS a la respuesta del agente](imagenes/flujo.svg)

El proyecto construye un proceso reproducible que sigue, mes a mes, los indicadores de calidad de cartera y de solvencia de las cajas municipales del Perú con datos públicos de la SBS, marca explícitamente los datos dudosos, y expone el resultado a un agente que responde preguntas en español.

El objeto de estudio es el sector completo: once cajas municipales de ahorro y crédito, más la Caja Municipal de Crédito Popular de Lima, con los totales que publica el regulador como referencia oficial. El período previsto es de enero de 2015 a octubre de 2026, unos 142 meses.

La fuente es la estadística financiera mensual de la SBS, que publica cuatro cuadros relevantes: los indicadores financieros por entidad, los créditos directos según su situación, el balance con el estado de resultados, y el flujo de créditos castigados. Se descargan con un script en Python que corre en una PC, se depositan versionados en una zona de aterrizaje y se suben a un Volume de Unity Catalog. Allí se procesan en Databricks Free Edition con notebooks en arquitectura medallion.

La detección no es un añadido, es parte del objetivo. Los archivos de la fuente cambian de formato sin aviso, las entidades cambian de nombre entre años, hay valores arrastrados de un mes al siguiente y tramos distorsionados por medidas regulatorias. Más de fondo, los indicadores publicados pueden mejorar sin que la cartera mejore, mediante castigos contables, venta de cartera o refinanciamientos sucesivos. El sistema debe señalar esos casos en lugar de presentarlos como recuperaciones.

La Caja Municipal de Sullana, intervenida y liquidada en julio de 2024, cumple una función metodológica: es la única entidad del período con un desenlace documentado, de modo que permite comprobar si las reglas de detección se disparan sobre una entidad que efectivamente se deterioró y guardan silencio sobre las once que siguen operando.

## Índice

1. [Resumen](#resumen)
2. [Planteamiento del problema](#planteamiento-del-problema)
   - [Por qué importa seguir estas entidades](#por-qué-importa-seguir-estas-entidades)
   - [El dato público no viene listo para analizar](#el-dato-público-no-viene-listo-para-analizar)
   - [Los indicadores publicados no reflejan necesariamente el deterioro](#los-indicadores-publicados-no-reflejan-necesariamente-el-deterioro)
   - [El problema a resolver](#el-problema-a-resolver)
3. [Marco conceptual](#marco-conceptual)
   - [Definición de términos básicos](#definición-de-términos-básicos)
   - [Los indicadores que sigue el proyecto](#los-indicadores-que-sigue-el-proyecto)
   - [Ejemplo de cálculo, mes a mes](#ejemplo-de-cálculo-mes-a-mes)
   - [Arquitectura medallion](#arquitectura-medallion)
   - [Zona de aterrizaje y cuarentena](#zona-de-aterrizaje-y-cuarentena)
   - [Unity Catalog, esquemas y Volumes](#unity-catalog-esquemas-y-volumes)
   - [Agente de datos](#agente-de-datos)
4. [Antecedentes](#antecedentes)
   - [Quién publica los datos](#quién-publica-los-datos)
   - [No hay un solo indicador de morosidad](#no-hay-un-solo-indicador-de-morosidad)
   - [La definición de crédito vencido, según la fuente](#la-definición-de-crédito-vencido-según-la-fuente)
   - [La literatura ya advierte que estas cifras son frágiles](#la-literatura-ya-advierte-que-estas-cifras-son-frágiles)
   - [Por qué la SBS y no el BCRP](#por-qué-la-sbs-y-no-el-bcrp)
   - [El caso de la Caja Municipal de Sullana](#el-caso-de-la-caja-municipal-de-sullana)
   - [Antecedente técnico](#antecedente-técnico)
   - [Literatura localizada para la revisión](#literatura-localizada-para-la-revisión)
5. [Justificación](#justificación)
   - [Qué aporta este proyecto](#qué-aporta-este-proyecto)
   - [Por qué la parte de calidad es el centro y no un adorno](#por-qué-la-parte-de-calidad-es-el-centro-y-no-un-adorno)
   - [Valor como proyecto de ingeniería de datos](#valor-como-proyecto-de-ingeniería-de-datos)
6. [Objetivos](#objetivos)
   - [Objetivo general](#objetivo-general)
   - [Objetivos específicos](#objetivos-específicos)
   - [Criterio de éxito](#criterio-de-éxito)
7. [Preguntas de investigación](#preguntas-de-investigación)
   - [Preguntas de negocio](#preguntas-de-negocio)
   - [Preguntas sobre la calidad del dato](#preguntas-sobre-la-calidad-del-dato)
   - [Preguntas abiertas](#preguntas-abiertas)
8. [Fuente de datos](#fuente-de-datos)
   - [Cuadros utilizados](#cuadros-utilizados)
   - [Entidades cubiertas](#entidades-cubiertas)
   - [Período](#período)
   - [Hallazgos sobre el formato](#hallazgos-sobre-el-formato)
9. [Metodología y arquitectura](#metodología-y-arquitectura)
   - [Por qué la extracción no corre en Databricks](#por-qué-la-extracción-no-corre-en-databricks)
   - [El problema del formato, y su solución](#el-problema-del-formato-y-su-solución)
   - [Decisiones de diseño y su motivo](#decisiones-de-diseño-y-su-motivo)
   - [Cómo se verifica](#cómo-se-verifica)
10. [Diseño de las capas](#diseño-de-las-capas)
   - [Referencia: lo que la fuente no dice](#referencia-lo-que-la-fuente-no-dice)
   - [Bronze: celdas, sin interpretar](#bronze-celdas-sin-interpretar)
   - [El problema de la geometría, y su solución](#el-problema-de-la-geometría-y-su-solución)
   - [Silver: tipificar, identificar y apartar](#silver-tipificar-identificar-y-apartar)
   - [Gold: responder preguntas](#gold-responder-preguntas)
11. [Diseño del agente](#diseño-del-agente)
   - [Etapa 1: Genie sobre las tablas gold](#etapa-1-genie-sobre-las-tablas-gold)
   - [Etapa 2: agente propio con funciones de Unity Catalog como herramientas](#etapa-2-agente-propio-con-funciones-de-unity-catalog-como-herramientas)
   - [La advertencia no es opcional](#la-advertencia-no-es-opcional)
   - [Cómo se evaluará](#cómo-se-evaluará)
12. [Restricciones de la plataforma](#restricciones-de-la-plataforma)
   - [Documentado](#documentado)
   - [Comprobado, no documentado](#comprobado-no-documentado)
   - [Sin verificar](#sin-verificar)
   - [Restricciones del lado de la fuente](#restricciones-del-lado-de-la-fuente)
13. [Calidad del dato y casos de alerta](#calidad-del-dato-y-casos-de-alerta)
   - [Caso 1: un dato arrastrado, declarado solo en una nota al pie](#caso-1-un-dato-arrastrado-declarado-solo-en-una-nota-al-pie)
   - [Caso 2: una entidad que desaparece de la serie](#caso-2-una-entidad-que-desaparece-de-la-serie)
   - [Caso 3: discrepancia entre la resolución y el archivo reexpresado](#caso-3-discrepancia-entre-la-resolución-y-el-archivo-reexpresado)
   - [Caso 4: un tramo distorsionado por una medida regulatoria](#caso-4-un-tramo-distorsionado-por-una-medida-regulatoria)
   - [Caso 5: el deterioro sostenido de una entidad](#caso-5-el-deterioro-sostenido-de-una-entidad)
   - [Reglas de validación](#reglas-de-validación)
14. [Avance](#avance)
   - [Infraestructura verificada](#infraestructura-verificada)
   - [La extracción, completa](#la-extracción-completa)
   - [Pendientes antes de continuar](#pendientes-antes-de-continuar)
15. [Plan de trabajo](#plan-de-trabajo)
   - [Diseño del Job](#diseño-del-job)
16. [Limitaciones y trabajo futuro](#limitaciones-y-trabajo-futuro)
   - [Limitaciones del alcance](#limitaciones-del-alcance)
   - [Limitaciones técnicas](#limitaciones-técnicas)
   - [Trabajo futuro](#trabajo-futuro)
17. [Referencias](#referencias)
   - [Fuente de datos](#fuente-de-datos-1)
   - [Resoluciones y hechos regulatorios](#resoluciones-y-hechos-regulatorios)
   - [Literatura consultada](#literatura-consultada)
   - [Literatura localizada, no consultada en detalle](#literatura-localizada-no-consultada-en-detalle)
   - [Documentación técnica](#documentación-técnica)

## Planteamiento del problema

![Logotipos de cajas municipales de ahorro y crédito del Perú](imagenes/cajas_municipales.jpg)

Las cajas municipales financian a la micro y pequeña empresa peruana en regiones donde la banca comercial tiene poca presencia, y su deterioro afecta tanto a sus deudores como a los ahorristas que les confían depósitos. La información para seguirlas existe y es pública, pero no se puede usar tal como llega.

### Por qué importa seguir estas entidades

Una caja municipal capta depósitos del público y presta a segmentos de riesgo alto. Cuando su cartera se deteriora, el efecto no se queda en su balance: debe constituir más provisiones, lo que reduce su utilidad; si las pérdidas persisten, consumen su patrimonio; y si el patrimonio cae por debajo de los límites regulatorios, el regulador interviene. En julio de 2024 ese recorrido se completó en una de ellas, con 909 602 clientes personas naturales afectados.

El seguimiento mensual por entidad es lo que permite distinguir un deterioro puntual de uno sostenido, y una entidad en problemas de un sector en problemas.

[↑ Volver al índice](#índice)

### El dato público no viene listo para analizar

La SBS publica su estadística financiera como un archivo de Excel por mes y por cuadro, con un diseño pensado para imprimirse y no para consultarse. La hoja viene transpuesta y partida en dos bloques para que quepa en una página; las etiquetas de los indicadores y los nombres de las entidades se reescriben entre años, de modo que no se puede emparejar por texto; hay archivos cuya extensión no corresponde a su formato real; un cuadro cambia de frecuencia a mitad de la serie; y las notas al pie guardan información sin la cual las cifras se leen mal, incluida la advertencia de que un dato corresponde a un mes anterior. Todo ello está comprobado contra los archivos reales y detallado en [Hallazgos sobre el formato](#hallazgos-sobre-el-formato).

Reunir 142 meses en una tabla consultable no es una descarga: es un proceso de ingeniería con decisiones que hay que justificar.

[↑ Volver al índice](#índice)

### Los indicadores publicados no reflejan necesariamente el deterioro

Más grave que el formato es la interpretación. La literatura sobre el tema advierte que estos indicadores se construyen con criterios contables y regulatorios, y que existen prácticas que los mejoran sin que ningún deudor haya pagado: el castigo contable de las colocaciones deterioradas, su venta a precios simbólicos, y el refinanciamiento sucesivo de un crédito que no se está pagando.

Esto cambia la lectura de una mejora. Una caída de la morosidad puede ser una recuperación de los deudores, o puede ser una limpieza del balance. Con el ratio de morosidad por sí solo no se distingue un caso del otro.

[↑ Volver al índice](#índice)

### El problema a resolver

Cualquier análisis que trate esta serie como un dato limpio hereda esos errores en silencio: una caja que «mejoró» y en realidad castigó cartera, un promedio del sistema contaminado por un valor arrastrado, o una serie partida porque la entidad cambió de nombre.

El problema tiene entonces dos mitades inseparables. Primero, construir un proceso reproducible que lleve el dato crudo desde la fuente pública hasta tablas consultables, sin perder la trazabilidad de lo que vino del origen. Segundo, no confiar en él: marcar explícitamente los valores dudosos, contrastar la morosidad declarada contra los castigos y la venta de cartera, y hacer que quien pregunte reciba la advertencia junto con la cifra.

[↑ Volver al índice](#índice)

## Marco conceptual

### Definición de términos básicos

Este documento emplea el vocabulario de la supervisión bancaria peruana, que es el de la fuente. Los términos se definen aquí una sola vez, con un ejemplo cada uno; sobre ellos se construyen los indicadores de la sección siguiente.

Conviene seguir un mismo caso a lo largo de las definiciones. Supongamos una caja municipal que le ha prestado **S/ 20 000** a una bodega, a pagar en treinta y seis cuotas mensuales. Salvo que se diga otra cosa, los ejemplos y los cálculos que siguen se refieren a esa caja y a ese crédito. Las cifras de su balance van apareciendo a medida que cada término queda definido, nunca antes.

Las cifras son **inventadas y redondeadas** para que las operaciones se puedan seguir a mano. No proceden de la SBS; las cifras reales del proyecto aparecen en la sección de casos de alerta.

#### El crédito y su estado

**Colocaciones.** El dinero que la entidad ha prestado y todavía no le han devuelto. Es lo contrario de las captaciones, que son los depósitos que recibe del público. Desde el día del desembolso, la caja tiene S/ 20 000 colocados en esa bodega.

**Cartera.** El conjunto de los créditos de la entidad, visto como un todo. Los adjetivos que vienen después —atrasada, de alto riesgo, pesada— designan porciones de ese conjunto, no cosas distintas de él.

**Crédito vigente.** El que se está pagando conforme a lo pactado. Mientras la bodega abone sus cuotas a tiempo, su crédito es vigente.

**Crédito vencido.** El que lleva impago más días de los que la norma tolera, y ese umbral depende del tipo de crédito: más de 15 días en los corporativos y las medianas empresas, más de 30 en la pequeña y la microempresa, con una regla propia para hipotecarios y de consumo. El detalle está en la tabla de [La definición de crédito vencido, según la fuente](#la-definición-de-crédito-vencido-según-la-fuente). La bodega es microempresa: si deja de pagar y transcurren 31 días, se considera vencido el saldo completo de los S/ 20 000 y no solo la cuota impaga, que es justamente lo que distingue esa fila de la de hipotecarios y consumo.

**Cobranza judicial.** El crédito vencido cuyo cobro ya se reclama ante un juez. No es una categoría más grave que la de vencido, es una etapa posterior del mismo cobro, y por eso los indicadores de morosidad suman ambas.

**Crédito refinanciado.** Aquel cuyas condiciones —plazo, cuota o tasa— se modificaron porque el deudor no podía cumplir las originales. Si la caja le alarga a la bodega el plazo de 36 a 60 meses, la cuota baja, el crédito deja de figurar como vencido y vuelve a contarse como al día, aunque el deudor sea el mismo y la dificultad siga ahí. Es el mecanismo que esta investigación vigila de cerca.

**Crédito reestructurado.** Aquel cuyo pago se reprograma dentro de un procedimiento concursal, es decir, cuando la empresa deudora entra en un proceso formal de reordenamiento de sus deudas. Es mucho menos frecuente que el refinanciado, y para efectos del indicador la fuente los agrupa.

**Créditos directos.** El total de las colocaciones de una entidad, en cualquiera de los estados anteriores. Es el denominador de casi todos los indicadores de este proyecto: cuando se dice que la morosidad de una caja es del 5 %, ese 5 % se calcula sobre sus créditos directos.

$$
\text{Créditos directos} = \text{Vigentes} + \text{Refinanciados} + \text{Reestructurados} + \text{Vencidos} + \text{Cobranza judicial}
$$

Con los cinco estados ya definidos, la cartera de la caja del ejemplo al 31 de mayo se puede desglosar:

| Situación | Saldo |
| --- | --- |
| Vigentes | S/ 8 800 000 |
| Refinanciados | S/ 500 000 |
| Reestructurados | S/ 0 |
| Vencidos | S/ 500 000 |
| En cobranza judicial | S/ 200 000 |
| **Créditos directos** | **S/ 10 000 000** |

Es decir, 8 800 000 + 500 000 + 0 + 500 000 + 200 000 = **S/ 10 000 000**. Los S/ 20 000 de la bodega están entre los vigentes, porque hasta ahora ha pagado.

**Créditos contingentes.** Compromisos ya asumidos por la entidad que todavía no son un desembolso, como una carta fianza o una línea aprobada y no utilizada. No son colocaciones, pero sí riesgo asumido. Aparecen en este documento únicamente porque la definición de cartera pesada los incluye en su denominador.

[↑ Volver al índice](#índice)

#### Cuando el crédito ya no se va a cobrar

**Venta de cartera.** La entidad vende un bloque de créditos malos a un tercero, normalmente por una fracción de su valor, y deja de tenerlos en el balance. El efecto sobre los indicadores es inmediato: si la caja vende el crédito de la bodega junto con los de otros mil deudores atrasados, su morosidad cae ese mes sin que ninguno de ellos haya pagado un sol. El estado de resultados lo registra en una línea de utilidad o pérdida por venta de cartera crediticia, y de ahí la toma este proyecto.

$$
\text{Impagos tras la venta} = \frac{(\text{Vencidos} + \text{Cobranza judicial}) - \text{Vendidos}}{\text{Créditos directos} - \text{Vendidos}}
$$

Si la caja vendiera hoy sus S/ 200 000 en cobranza judicial, la proporción de créditos impagos sobre el total prestado pasaría de 700 000 ÷ 10 000 000 = **7,00 %** a 500 000 ÷ 9 800 000 = **5,10 %**. Casi dos puntos menos sin que nadie pagara un sol. Ese cociente es la **cartera atrasada**, el indicador que define la sección siguiente.

El **castigo** y las **provisiones** completan esta familia. Como el proyecto los sigue además como indicadores, se definen en la sección siguiente.

[↑ Volver al índice](#índice)

#### La solvencia de la entidad

**Patrimonio efectivo.** El capital que la ley le reconoce a la entidad para absorber pérdidas: el capital pagado, las reservas, las utilidades retenidas y ciertos instrumentos de deuda subordinada. No coincide con el patrimonio contable. Cada castigo y cada provisión que la caja reconoce es un gasto que consume utilidad, y la utilidad consumida deja de engrosar este patrimonio.

$$
\text{Patrimonio efectivo} \approx \text{Capital pagado} + \text{Reservas} + \text{Utilidades retenidas} + \text{Deuda subordinada computable}
$$

La composición exacta y sus límites los fija la ley; la fórmula anterior da el orden de magnitud. En la caja del ejemplo son S/ 1 500 000.

**Activos ponderados por riesgo.** La suma de los activos de la entidad, pesado cada uno según el riesgo que la norma le atribuye: un préstamo a una microempresa pesa mucho más que un depósito en el Banco Central. Sirve para que dos entidades del mismo tamaño, pero con riesgo distinto, no parezcan igual de sólidas.

$$
\text{Activos ponderados por riesgo} = \sum_i \text{Activo}_i \times \text{Ponderador}_i
$$

En la caja del ejemplo son S/ 12 000 000: más que sus créditos directos, porque la suma abarca todos sus activos y no solo la cartera.

El **ratio de capital global**, que relaciona ambos, se define en la sección siguiente.

[↑ Volver al índice](#índice)

#### Las entidades y la supervisión

**CMAC y CMCP.** Caja municipal de ahorro y crédito, y caja municipal de crédito popular. Son dos regímenes distintos: las once CMAC del período son entidades equivalentes entre sí, mientras que la CMCP Lima es la única de su clase. Por eso el proyecto la carga marcada aparte, y por eso promediarla con las demás sin advertirlo sería un error de lectura.

**Intervención, disolución y liquidación.** Tres actos sucesivos del regulador sobre una entidad inviable. En la intervención la SBS toma el control y suspende las operaciones; en la disolución se resuelve que la entidad deje de existir como empresa en marcha; en la liquidación se realizan sus activos para pagar a sus acreedores. La CMAC Sullana, que este proyecto usa como caso de referencia, fue intervenida en julio de 2024 y disuelta al día siguiente.

**Bloque patrimonial.** Un conjunto de activos y pasivos que se transfiere en bloque de una empresa a otra, con una resolución que lo autoriza. En el período ocurre tres veces: la CMAC Arequipa absorbe el bloque de la CRAC Señor de Luren en junio de 2015 y el de Financiera Credinka en setiembre de 2024, y la CMAC Piura el de la CMAC Sullana en julio de 2024. Importa porque el balance de la entidad adquirente salta de un mes al siguiente sin que su propia cartera haya cambiado, y un detector que lo ignore leerá ese salto como un cambio de comportamiento.

[↑ Volver al índice](#índice)

#### Términos del dato, no del negocio

**Cuadro.** El nombre que la SBS da a cada tabla estadística que publica, identificada con un código como `C-1301`. Cada cuadro se publica como un archivo de Excel por mes.

**Saldo y flujo.** Un saldo es una fotografía a una fecha: los créditos vencidos al 31 de mayo. Un flujo es un movimiento ocurrido durante un período: los créditos castigados durante mayo. No se comparan ni se suman de la misma manera. De los cuatro cuadros del proyecto, solo el de castigos es un flujo, y durante 2015 es además trimestral: cada una de esas cuatro cifras cubre tres meses y no uno.

**MN y ME.** Moneda nacional y moneda extranjera. Varios indicadores se publican desagregados así, de modo que un mismo concepto puede aparecer tres veces en el mismo cuadro: en soles, en dólares y en total.

**Reexpresión.** La publicación corregida de una cifra que la fuente ya había difundido antes. El cuadro de mayo de 2024 lleva «Actualizado al 24/07/2024», dos meses después de su mes de referencia. El proyecto conserva cada extracción por separado precisamente para poder detectarlas; si cada carga sobrescribiera a la anterior, serían invisibles.

**Denominación.** Término propio de este proyecto: el texto exacto con que un archivo nombra a una entidad, por ejemplo `CMAC Piura 1/` o `Caja Municipal de Crédito Popular Lima`. Catorce entidades aparecen bajo treinta y una denominaciones distintas, y `ref_entities` es la tabla que reduce cada una a la entidad que designa.

[↑ Volver al índice](#índice)

### Los indicadores que sigue el proyecto

La **cartera atrasada**, o morosidad, es la proporción de los créditos que no se está pagando: los vencidos y los que están en cobranza judicial, sobre los créditos directos. La diferencia entre ambos estados es la etapa de cobro; un crédito vencido se reclama por la vía ordinaria, y uno en cobranza judicial ya está demandado. Para el indicador se suman.

$$
\text{Cartera atrasada} = \frac{\text{Vencidos} + \text{Cobranza judicial}}{\text{Créditos directos}}
$$

En la caja del ejemplo: (500 000 + 200 000) ÷ 10 000 000 = **7,00 %**.

La **cartera de alto riesgo** añade al numerador los créditos refinanciados y reestructurados. Un crédito refinanciado es uno al que se le cambiaron las condiciones porque el deudor no podía cumplir las originales; deja de contar como atrasado, aunque el riesgo siga ahí. La distancia entre la cartera de alto riesgo y la cartera atrasada mide, por tanto, cuánto del alivio aparente proviene de refinanciar.

$$
\text{Cartera de alto riesgo} = \frac{\text{Vencidos} + \text{Cobranza judicial} + \text{Refinanciados} + \text{Reestructurados}}{\text{Créditos directos}}
$$

En la caja del ejemplo: (500 000 + 200 000 + 500 000) ÷ 10 000 000 = **12,00 %**. La distancia contra la cartera atrasada es de 5,00 puntos, y es esa distancia la que el proyecto vigila.

Las **provisiones** son el gasto que la entidad reconoce por anticipado para cubrir los créditos que estima no cobrará. El ratio de provisiones sobre créditos atrasados indica si ese colchón alcanza: por debajo de cien por ciento, la entidad tiene más cartera atrasada que cobertura constituida.

$$
\text{Cobertura de provisiones} = \frac{\text{Provisiones}}{\text{Vencidos} + \text{Cobranza judicial}}
$$

La caja del ejemplo tiene S/ 630 000 constituidas: 630 000 ÷ 700 000 = **90,00 %**, ya por debajo del umbral.

Los **castigos** son el retiro contable de un crédito del balance, una vez agotada la expectativa de cobro. Bajan la morosidad sin que nadie haya pagado, porque reducen a la vez el numerador y el denominador del ratio. El proyecto los sigue como flujo mensual.

$$
\text{Cartera atrasada tras el castigo} = \frac{\text{Atrasados} - \text{Castigados}}{\text{Créditos directos} - \text{Castigados}}
$$

Si la caja castigara hoy S/ 300 000 de créditos vencidos: (700 000 − 300 000) ÷ (10 000 000 − 300 000) = 400 000 ÷ 9 700 000 = **4,12 %**, frente al 7,00 % de partida.

El **ratio de capital global** relaciona el patrimonio efectivo con los activos ponderados por riesgo. Es el indicador de solvencia cuyo deterioro puede desencadenar la intervención del regulador, de modo que cierra la cadena: cartera que no se paga, provisiones que crecen, utilidad que se consume, patrimonio que cae.

$$
\text{Ratio de capital global} = \frac{\text{Patrimonio efectivo}}{\text{Activos ponderados por riesgo}}
$$

En la caja del ejemplo: 1 500 000 ÷ 12 000 000 = **12,50 %**.

[↑ Volver al índice](#índice)

### Ejemplo de cálculo, mes a mes

Cada fórmula por separado describe una fotografía. Aplicadas una tras otra sobre los mismos datos, muestran algo que ninguna revela por sí sola. Lo que sigue retoma la caja y el crédito de la bodega de la sección de términos, y los sigue durante cuatro meses.

#### Cuatro meses del crédito de la bodega

**Junio: la bodega deja de pagar.** Transcurren 31 días sin abono. Por tratarse de microempresa, se considera vencido el saldo completo, de modo que los S/ 20 000 salen de vigentes y entran en vencidos. Los créditos directos no varían, porque el dinero sigue prestado.

Cartera atrasada = (520 000 + 200 000) ÷ 10 000 000 = **7,20 %**

Un solo crédito de S/ 20 000 sobre una cartera de diez millones mueve el indicador 0,20 puntos porcentuales.

**Julio: la caja refinancia.** Le alarga el plazo de 36 a 60 meses. Los S/ 20 000 salen de vencidos y entran en refinanciados.

- Cartera atrasada = (500 000 + 200 000) ÷ 10 000 000 = **7,00 %**, el mismo nivel que en mayo
- Cartera de alto riesgo = (700 000 + 520 000) ÷ 10 000 000 = **12,20 %**, que no vuelve

La morosidad «mejoró» sin que se cobrara un sol. La única huella del refinanciamiento es la distancia entre los dos indicadores, que pasó de 5,00 a 5,20 puntos.

**Agosto: castigo.** La bodega vuelve a dejar de pagar y sus S/ 20 000 regresan a vencidos. La caja castiga S/ 300 000 de créditos vencidos, esos incluidos: salen del balance y el gasto se carga contra las provisiones ya constituidas, que bajan a S/ 330 000.

- Créditos directos = 10 000 000 − 300 000 = S/ 9 700 000
- Cartera atrasada = (220 000 + 200 000) ÷ 9 700 000 = **4,33 %**
- Cobertura de provisiones = 330 000 ÷ 420 000 = **78,57 %**

El castigo baja a la vez el numerador y el denominador, y la morosidad cae casi tres puntos en un mes. Nadie pagó nada.

**Setiembre: venta de cartera.** La caja vende los S/ 200 000 en cobranza judicial, que estaban provisionados al cien por ciento.

- Créditos directos = 9 700 000 − 200 000 = S/ 9 500 000
- Cartera atrasada = 220 000 ÷ 9 500 000 = **2,32 %**
- Cobertura de provisiones = 130 000 ÷ 220 000 = **59,09 %**

[↑ Volver al índice](#índice)

#### Lo que muestra la serie completa

| Momento | Créditos directos | Cartera atrasada | Alto riesgo | Cobertura |
| --- | --- | --- | --- | --- |
| 31 de mayo | S/ 10 000 000 | 7,00 % | 12,00 % | 90,00 % |
| 30 de junio, se atrasa | S/ 10 000 000 | 7,20 % | 12,20 % | 87,50 % |
| 31 de julio, se refinancia | S/ 10 000 000 | 7,00 % | 12,20 % | 90,00 % |
| 31 de agosto, castigo | S/ 9 700 000 | 4,33 % | 9,48 % | 78,57 % |
| 30 de setiembre, venta | S/ 9 500 000 | 2,32 % | 7,58 % | 59,09 % |

En cuatro meses la morosidad pasó de 7,20 % a 2,32 % sin que ningún deudor pagara. Un tablero que mostrara solo la primera columna diría que la caja se recuperó.

Lo decisivo es que **ni la cartera atrasada ni la de alto riesgo delatan el mecanismo**, porque el castigo y la venta retiran los créditos malos de ambos indicadores a la vez. Lo que sí lo delata es poner al lado tres cosas: el flujo de castigos del mes, S/ 300 000; la línea de venta de cartera, S/ 200 000; y la cobertura de provisiones, que se desploma de 90 % a 59 % mientras la morosidad «mejora».

De ahí la forma de `gold_indicators`, que lleva el castigo y la venta de cartera como columnas junto al indicador, y de ahí que el proyecto necesite los cuadros `C-1253` y `C-1101` además del de indicadores: con un solo cuadro, este ejemplo sería indetectable.

[↑ Volver al índice](#índice)

#### La cadena hasta la solvencia

El ratio de capital global de la caja es del **12,50 %**, calculado más arriba. Supongamos ahora que, en lugar de castigar, la caja hubiera tenido que constituir S/ 200 000 de provisiones adicionales. Ese gasto consume utilidad, la utilidad consumida deja de engrosar el patrimonio, y el ratio baja a 1 300 000 ÷ 12 000 000 = **10,83 %**.

Es la cadena completa que el proyecto sigue: cartera que no se paga, provisiones que crecen, utilidad que se consume, patrimonio que cae y un ratio de solvencia que se acerca al terreno donde interviene el regulador.

[↑ Volver al índice](#índice)

### Arquitectura medallion

Es la convención de organizar el procesamiento en tres capas sucesivas, cada una con una responsabilidad única. Su utilidad está en que el dato original nunca se pierde: cada capa deja un rastro al que se puede volver.

- **Bronze**: el dato tal como llegó, sin convertir ni corregir nada, más columnas que registran de dónde salió.
- **Silver**: el dato con tipos correctos, con las entidades identificadas de forma estable, validado, y con lo que no cumple las reglas apartado en cuarentena.
- **Gold**: tablas construidas para responder preguntas de negocio, ya agregadas y calculadas.

La separación importa cuando el dato de origen es dudoso. Si la limpieza ocurriera en la extracción, no habría forma de demostrar qué entregó realmente la fuente.

[↑ Volver al índice](#índice)

### Zona de aterrizaje y cuarentena

La **zona de aterrizaje** es la carpeta donde el extractor deposita los archivos crudos antes de que nada los toque. Cada corrida escribe en su propia subcarpeta con fecha y hora, de modo que ninguna extracción sobrescribe otra y se puede comparar lo que la fuente dijo en dos momentos distintos.

La **cuarentena** es una tabla aparte donde van las filas que no pasan las reglas de validación, junto con el motivo del rechazo. Es lo contrario de filtrar: la fila no desaparece, cambia de sitio y queda contabilizada.

[↑ Volver al índice](#índice)

### Unity Catalog, esquemas y Volumes

Unity Catalog es la capa de gobierno de datos de Databricks. Organiza los objetos en tres niveles, catálogo, esquema y tabla, y añade los **Volumes**, que son ubicaciones gobernadas para archivos que no son tablas, como los Excel crudos de este proyecto. Un Volume gestionado se crea con `CREATE VOLUME` sin la cláusula `EXTERNAL`, y sus archivos se leen bajo la ruta `/Volumes/catalogo/esquema/volume/`, según la [documentación de CREATE VOLUME](https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-ddl-create-volume).

[↑ Volver al índice](#índice)

### Agente de datos

Un agente de datos traduce una pregunta en lenguaje natural a consultas sobre tablas y devuelve una respuesta redactada. Este proyecto contempla dos formas, en este orden:

- **Genie**, la consulta en lenguaje natural que Databricks ofrece sobre tablas existentes. La página de Free Edition menciona la capacidad de «usar Genie para interactuar y visualizar datos mediante indicaciones en lenguaje natural» ([Free Edition](https://docs.databricks.com/aws/en/getting-started/free-edition)).
- **Agente propio con herramientas**, donde las reglas de negocio se escriben como funciones de Unity Catalog y el agente las invoca en lugar de redactar SQL libre. Es la opción más controlable, porque la definición de «empeoró» o «dato dudoso» queda fijada en una función y no en la interpretación del modelo.

[↑ Volver al índice](#índice)

## Antecedentes

La morosidad de las microfinanzas peruanas está bien estudiada y bien publicada, pero no existe un indicador único ni una definición única, y esa es la primera dificultad que hereda este proyecto.

### Quién publica los datos

La Superintendencia de Banca, Seguros y AFP (SBS) es la fuente primaria y el regulador del sistema: publica mensualmente la información financiera de cada entidad supervisada, a partir de la cual se calculan los indicadores de calidad de cartera. El Banco Central de Reserva (BCRP) recoge parte de esa información y la reexpone como series en su portal de estadísticas, con una API pública.

Este proyecto usa la vía de la SBS. La sección siguiente explica por qué, porque la decisión no fue inmediata.

[↑ Volver al índice](#índice)

### No hay un solo indicador de morosidad

El estudio de referencia sobre el tema en el Perú es el informe de [Análisis de la Morosidad en el Sistema Bancario Peruano](https://cies.org.pe/wp-content/uploads/2016/07/analisis-de-la-morosidad-en-el-sistema-bancario-peruano.pdf), de Giovanna Aguilar, Gonzalo Camargo y Rosa Morales Saravia, publicado por el Instituto de Estudios Peruanos en octubre de 2004. Ese trabajo advierte que «no existe unanimidad en la discusión sobre cuál es el indicador más adecuado para evaluar los niveles de morosidad que exhibe la cartera de una entidad crediticia», y trabaja con tres medidas distintas.

| Indicador | Numerador | Denominador |
| --- | --- | --- |
| Cartera atrasada o morosa | Colocaciones vencidas y en cobranza judicial | Colocaciones totales |
| Cartera de alto riesgo | Lo anterior más refinanciadas y reestructuradas | Colocaciones totales |
| Cartera pesada | Colocaciones y créditos contingentes clasificados como deficientes, dudosos y pérdidas | Total de créditos directos y contingentes |

Los dos primeros se publican por entidad en el cuadro de indicadores financieros de la SBS, de modo que el proyecto los puede seguir ambos. Que la cartera de alto riesgo incluya los refinanciados es decisivo para este trabajo: es la diferencia entre las dos medidas la que revela cuánto del alivio aparente de la morosidad viene de refinanciar.

[↑ Volver al índice](#índice)

### La definición de crédito vencido, según la fuente

El informe del IEP precisa que «los créditos vencidos comprenden las colocaciones que no han sido canceladas dentro de los quince días adicionales a la fecha pactada». Esa definición, de 2004, es hoy incompleta. Las notas al pie del propio cuadro de la SBS establecen un umbral distinto según el tipo de crédito:

| Tipo de crédito | Se considera vencido |
| --- | --- |
| Corporativos, grandes y medianas empresas | Más de 15 días de atraso |
| Pequeñas y microempresas | Más de 30 días de atraso |
| Hipotecarios y de consumo | La cuota a los 30 días; el saldo si se superan los 90 |

La distinción importa en este proyecto más que en uno sobre banca comercial, porque la cartera de las cajas municipales se concentra en pequeña y microempresa, justamente el tramo con umbral de 30 días.

La misma nota advierte que «a partir de enero de 2013, los saldos de créditos vigentes, reestructurados, refinanciados, vencidos y en cobranza judicial se encuentran neteados de los ingresos no devengados por arrendamiento financiero y lease-back». Como el período de estudio empieza en 2015, ese cambio queda fuera de la serie y no la parte.

[↑ Volver al índice](#índice)

### La literatura ya advierte que estas cifras son frágiles

El informe del IEP dedica un apartado a las limitaciones de estos indicadores, y lo que dice sostiene directamente el objetivo de detección de este proyecto. Sobre su confiabilidad, citando a Aguilar y Camargo (2004): «Dado que el registro de las colocaciones vencidas, refinanciadas, reestructuradas, así como las clasificaciones de créditos de las entidades financieras, se basan en criterios netamente contables y regulatorios (debido a que no existen mecanismos de registro a valores de mercado), la confiabilidad y exactitud de estas cifras estará en función del grado de cumplimiento de la normatividad vigente por cada entidad financiera».

Señala además dos prácticas que reducen el indicador sin que la cartera mejore. La primera es sacar del balance las colocaciones más deterioradas vendiéndolas a precios simbólicos, normalmente a una entidad vinculada. La segunda son los castigos contables.

En la mayoría de los trabajos esas dos advertencias se declaran como limitación y ahí terminan, porque la fuente consultada no permite medirlas. La elección de fuente de este proyecto las convierte en magnitudes observables: la SBS publica el flujo mensual de créditos castigados por entidad, y su estado de resultados incluye una línea explícita de utilidad o pérdida por venta de cartera crediticia. El proyecto puede, por tanto, contrastar cada mejora de la morosidad contra esos dos mecanismos.

[↑ Volver al índice](#índice)

### Por qué la SBS y no el BCRP

El Banco Central publica una serie de morosidad por entidad, «Cartera atrasada neta / Colocaciones netas (%)», con API pública, formato JSON y una comodidad de acceso muy superior a la de la SBS. Se evaluó como fuente y se descartó por tres razones.

La primera es de alcance: el BCRP no publica morosidad por caja municipal. Sus series de ese grupo de entidades que fue posible localizar corresponden a tasas de interés, no a calidad de cartera. El objeto de estudio de este proyecto no está en esa fuente.

La segunda es de completitud. El BCRP entrega un ratio por entidad y por mes. La SBS entrega veintidós indicadores, los componentes del crédito, el balance, el estado de resultados y el flujo de castigos. Las preguntas que este proyecto se plantea no se pueden responder con un solo ratio.

La tercera surgió al comparar ambas fuentes, y conviene enunciarla con precisión. En los meses comprobados, desde enero de 2018 los valores de la serie del BCRP coinciden con el ratio **bruto** que publica la SBS, es decir con los créditos atrasados sobre los créditos directos, pese a que el nombre de la serie anuncia cifras netas. Antes de enero de 2018 las dos fuentes no se parecen en nada:

| Mes | Entidad | BCRP, serie «neta» | SBS, ratio bruto |
| --- | --- | --- | --- |
| Enero 2016 | BCP | −0,45 | 2,53 |
| Enero 2016 | Interbank | −1,24 | 2,36 |
| Diciembre 2017 | BCP | −0,21 | 2,97 |
| Diciembre 2017 | Interbank | −0,98 | 2,85 |
| Enero 2018 | Interbank | 2,90 | 2,90 |
| Enero 2018 | Financiero | 3,79 | 3,79 |
| Mayo 2024 | Interbank | 3,54 | 3,54 |
| Mayo 2024 | Financiero | 7,17 | 7,17 |

La lectura coherente con estos datos es que el BCRP cambió su cálculo en enero de 2018 y pasó a reexponer el indicador bruto de la SBS conservando el nombre anterior. Eso explicaría a la vez el quiebre de la serie en ese mes y los valores negativos previos, que corresponderían a otro indicador y no a un error.

La afirmación tiene un alcance limitado y así queda declarada: se comprobaron cuatro meses y tres entidades, no la serie completa; el BCP no calza de forma exacta, con diferencias de centésimas que podrían deberse a una consolidación distinta, lo cual no se verificó; y no fue posible confirmar la metodología en el portal del BCRP, que responde HTTP 403 a las consultas no interactivas. Lo defendible es la observación, no la conclusión sobre las intenciones del publicador.

Para los fines del proyecto la consecuencia es la misma en cualquiera de las lecturas: la fuente intermediaria arrastra un quiebre de metodología y un nombre que no corresponde a lo que publica, mientras la fuente primaria entrega el indicador con su definición escrita en el propio archivo y con el detalle por componentes. Como la SBS publica también los cuadros equivalentes de banca múltiple, ni un eventual contraste contra bancos exigiría volver al BCRP.

[↑ Volver al índice](#índice)

### El caso de la Caja Municipal de Sullana

El 11 de julio de 2024, mediante la Resolución SBS N° 02477-2024, la SBS sometió a régimen de intervención a la Caja Municipal de Ahorro y Crédito de Sullana, por la causal del numeral 4 del artículo 104 de la Ley General del Sistema Financiero: la pérdida o reducción de más del cincuenta por ciento del patrimonio efectivo en los últimos doce meses. Al día siguiente, la Resolución SBS N° 02497-2024 declaró su disolución e inicio de liquidación, y la Caja Municipal de Piura se adjudicó el bloque patrimonial de activos y pasivos.

Las cifras que sustentan la resolución, al 31 de mayo de 2024, son:

| Concepto | Valor |
| --- | --- |
| Patrimonio efectivo | S/ 229 700,8 miles, reducido a S/ 173 615,0 miles tras los ajustes |
| Variación del patrimonio efectivo en doce meses | −54,55 % |
| Ratio de capital global | 10,74 % |
| Cartera de alto riesgo | 27,13 %, frente a 9,35 % del sistema de cajas municipales |
| Pérdidas acumuladas | S/ 138 414,7 miles |
| Pérdida del ejercicio 2023 | S/ 110 039,7 miles |
| Afectación patrimonial determinada por la supervisión | S/ 56 085,7 miles |

De esa afectación, la partida mayor, S/ 26 033,1 miles, corresponde a «discrepancias en la clasificación de deudores minoristas refinanciados con sucesivas refinanciaciones y atrasos en sus pagos». El resto se reparte entre déficits de provisiones de distinto origen. La SBS atribuye el deterioro a deficiencias en la gestión del riesgo de crédito, en la política de otorgamiento y en el control interno, agravadas por la pandemia, la incertidumbre política y los fenómenos climatológicos de la primera mitad de 2023. La entidad se había acogido en 2022 al Programa de Fortalecimiento Patrimonial de las Instituciones Especializadas en Microfinanzas, por el que accedió a S/ 202,4 millones.

El motivo por el que este caso figura en los antecedentes y no como tema del proyecto es que el refinanciamiento sucesivo, señalado por el regulador como la mayor partida de ajuste, es exactamente uno de los mecanismos que la literatura advierte y que el proyecto se propone medir en todas las entidades. El caso aporta además algo que ninguna otra entidad del período aporta: un desenlace con fecha, contra el cual se puede evaluar si un detector acierta.

[↑ Volver al índice](#índice)

### Antecedente técnico

En el plano de la ingeniería, el proyecto no parte de cero. Reutiliza el patrón ya probado en un proyecto previo del mismo autor sobre el gasto del MEF en emergencias y desastres: extracción en una PC, zona de aterrizaje versionada por fecha y hora, subida a un Volume de Unity Catalog y procesamiento en notebooks por capas. De ese proyecto se reutilizan también el módulo de subida por API de archivos y el criterio de un solo esquema por proyecto, con la capa como prefijo de tabla.

[↑ Volver al índice](#índice)

### Literatura localizada para la revisión

De las fuentes siguientes solo se consultó en detalle el informe del IEP citado arriba. Las demás quedan identificadas para la revisión de literatura, y ninguna conclusión de este documento se apoya en ellas.

- [Documento de Trabajo 11-1999, BCRP](https://www.bcrp.gob.pe/docs/Publicaciones/Documentos-de-Trabajo/1999/Documento-Trabajo-11-1999.pdf): factores macroeconómicos asociados a la calidad de la cartera bancaria.
- [Documento de Trabajo 05-2001, BCRP](https://www.bcrp.gob.pe/docs/Publicaciones/Documentos-de-Trabajo/2001/Documento-Trabajo-05-2001.pdf): morosidad crediticia con un modelo de datos de panel.
- [Documento de Trabajo 2024-015, BCRP](https://www.bcrp.gob.pe/docs/Publicaciones/Documentos-de-Trabajo/2024/documento-de-trabajo-015-2024.pdf): predicción del riesgo de crédito en el sistema financiero peruano.
- [Determinantes de la morosidad en las cajas municipales de ahorro y crédito](https://repositorio.up.edu.pe/backend/api/core/bitstreams/c205d9a9-e0d4-4e84-a5d4-ce40e475a5bf/content), Universidad del Pacífico: trabajo específico sobre el objeto de estudio de este proyecto.
- [La morosidad de las Cajas Municipales del Perú en la era pre y post covid](https://dialnet.unirioja.es/descarga/articulo/8617575.pdf): análisis del sector microempresarial.
- [Informe de Estabilidad del Sistema Financiero, SBS](https://www.sbs.gob.pe/Portals/0/IESF-2023-II.pdf), noviembre de 2023: lectura del regulador sobre el deterioro del crédito a la micro y pequeña empresa.

[↑ Volver al índice](#índice)

## Justificación

Las cifras ya se publican, pero se publican sueltas, en archivos mensuales, y sin advertencias. Lo que falta no es el dato, es el aparato que lo vuelve comparable, trazable y cuestionable.

Una nota de prensa dice que la morosidad de las cajas municipales está en siete por ciento. Con eso no se puede responder qué caja se deterioró más en los últimos doce meses, qué cajas están sobre el promedio del sistema, en qué meses la serie hace algo raro, ni cuánto de la mejora de una entidad viene de castigar cartera. Para eso hace falta la serie completa, por entidad, con el mismo criterio en todos los meses.

### Qué aporta este proyecto

- **Comparabilidad.** Una tabla única, entidad por mes e indicador, con el mismo tratamiento de faltantes y los nombres de entidad normalizados a lo largo de doce años.
- **Trazabilidad.** Cada cifra conserva de qué archivo, de qué celda y de qué extracción salió, así que siempre se puede volver al Excel que entregó la SBS.
- **Contraste entre el indicador y su mecánica.** Al cruzar la morosidad con los castigos y con la venta de cartera, una mejora deja de ser un dato y pasa a ser una afirmación verificable.
- **Advertencia explícita.** Ningún publicador marca sus propios datos como dudosos. Aquí, los valores que no superan las reglas quedan apartados en cuarentena y el agente lo dice al responder.
- **Reproducibilidad.** El proceso completo se puede volver a correr desde cero, y una extracción nueva no sobrescribe las anteriores.

[↑ Volver al índice](#índice)

### Por qué la parte de calidad es el centro y no un adorno

Un sistema que presente estas series como un hecho limpio induce a error, y la propia fuente da el ejemplo: en el archivo de junio de 2024 los indicadores de una entidad corresponden en realidad a mayo, y eso consta únicamente en una nota al pie que ninguna extracción automática leería. Un proceso que no la lea publicará un dato de mayo como si fuera de junio, sin que nada falle de manera visible.

[↑ Volver al índice](#índice)

### Valor como proyecto de ingeniería de datos

El caso reúne, sobre datos reales y públicos, los problemas que normalmente se estudian por separado: una fuente que publica en un formato de impresión, archivos cuya extensión no corresponde a su formato real, identificadores de entidad que cambian con el tiempo, etiquetas que se reescriben entre años, un cuadro que cambia de frecuencia a mitad de la serie, un portal que rechaza el acceso automatizado, información esencial relegada a notas al pie, y una plataforma de destino con cuota diaria, sin salida a internet y sin lectura nativa del formato de origen.

Ninguna de esas dificultades es artificial, y resolverlas obliga a decisiones de diseño defendibles en lugar de a un guion de ejemplo.

[↑ Volver al índice](#índice)

## Objetivos

### Objetivo general

Construir un proceso reproducible que mida la calidad de cartera y la solvencia de las cajas municipales del Perú por entidad y mes a partir de los datos públicos de la SBS, marque explícitamente los datos dudosos y los deterioros atípicos, y permita consultar el resultado en lenguaje natural.

[↑ Volver al índice](#índice)

### Objetivos específicos

1. **Extraer** los cuadros mensuales de la SBS de forma automatizada y versionada, de modo que agregar un cuadro o ampliar el período solo requiera cambiar la configuración y ninguna modificación de código.
2. **Conservar el dato crudo** en Databricks sin interpretarlo, con el archivo y la celda de origen registrados en cada fila, de forma que toda cifra se pueda rastrear hasta el Excel que entregó la fuente.
3. **Normalizar la identidad de las entidades** a lo largo de la serie, resolviendo los cambios de denominación mediante una tabla de equivalencias explícita y auditable, en lugar de emparejar por texto.
4. **Tipificar y validar** la serie: convertir las celdas a número y fecha, apartando en una tabla de cuarentena toda fila que no cumpla las reglas, en lugar de descartarla en silencio.
5. **Calcular los indicadores de negocio**: calidad de cartera y solvencia por entidad y mes, posición de cada entidad frente al total del sistema, variación en los últimos doce meses, y relación entre la mejora de la morosidad y los castigos y ventas de cartera del período.
6. **Detectar y marcar anomalías y deterioros**, distinguiendo los problemas del dato de los problemas de la entidad.
7. **Evaluar el detector** contra un desenlace conocido, midiendo con cuánta antelación señala a la entidad que fue intervenida y cuántas alarmas levanta sobre las que siguen operando.
8. **Encadenar el proceso** en un Job que ejecute los notebooks en orden y falle de forma visible cuando una validación no pase.
9. **Exponer las tablas a un agente** que responda preguntas en español y advierta cuándo la cifra que entrega se apoya en un dato marcado como dudoso.

[↑ Volver al índice](#índice)

### Criterio de éxito

El proyecto se considera logrado si un tercero puede clonar el repositorio, ejecutar la extracción y los notebooks sobre una cuenta propia de Databricks Free Edition, obtener las mismas tablas, y preguntarle al agente qué cajas están más deterioradas recibiendo una respuesta correcta y con sus advertencias. La evaluación del objetivo 7 debe arrojar un resultado declarado, favorable o no.

[↑ Volver al índice](#índice)

## Preguntas de investigación

Las preguntas se agrupan en tres niveles: las que el agente debe responder, las que el sistema debe hacerse sobre su propio dato, y las que aún no tienen respuesta.

### Preguntas de negocio

Son el criterio de aceptación del agente. Si no las responde bien, el proyecto no cumplió su objetivo.

1. ¿Cómo evolucionó la calidad de cartera de cada caja y del conjunto del sistema entre 2015 y 2026?
2. ¿Qué cajas empeoraron más en los últimos doce meses, y en qué indicadores?
3. ¿Qué cajas están por encima del total del sistema, y por cuánto?
4. ¿Cuánto de la variación de la morosidad de una entidad se explica por los castigos y la venta de cartera del período?
5. ¿En qué meses hay saltos atípicos o datos sospechosos?

La cuarta es la que distingue a este proyecto de un tablero de indicadores. Responde a la advertencia de la literatura con una cifra, en lugar de repetirla como salvedad.

[↑ Volver al índice](#índice)

### Preguntas sobre la calidad del dato

Estas las responde la capa de validación, y su respuesta queda escrita en las tablas, no solo en un informe.

1. ¿Qué celdas no son convertibles a número, y cuántos faltantes trae cada cuadro?
2. ¿Hay meses duplicados o ausentes en la serie de una entidad?
3. ¿Qué entidad aparece bajo más de una denominación, y en qué meses cambia?
4. ¿Qué valores se repiten de un mes al siguiente, y cuáles de esas repeticiones están declaradas por la fuente en una nota al pie?
5. ¿Qué variaciones mensuales son demasiado grandes para ser creíbles en estos indicadores?
6. ¿Coincide el valor de un mes entre dos extracciones distintas, o la fuente reexpresó el pasado?

La última merece énfasis. Como cada extracción se guarda por separado, el sistema puede detectar que la SBS cambió retroactivamente un dato ya publicado, algo que se perdería si cada carga sobrescribiera la anterior. Hay además un indicio concreto de que ocurre, documentado más abajo.

[↑ Volver al índice](#índice)

### Preguntas abiertas

No tienen respuesta al cierre de este documento y condicionan la interpretación de los resultados.

1. ¿Con cuánta antelación se vuelve detectable un deterioro grave usando solo los indicadores públicos, con reglas que no generen falsas alarmas sobre las entidades que siguen operando?
2. ¿Hasta qué punto los castigos y la venta de cartera explican las mejoras de morosidad observadas en el sector?
3. ¿Por qué el cuadro de mayo de 2024, actualizado el 24 de julio de 2024, difiere de las cifras que la resolución de intervención atribuye a esa misma fecha? La hipótesis es una reexpresión posterior que incorporó los ajustes de la supervisión, pero no está confirmada.
4. ¿Permite Databricks Free Edition leer archivos de Excel desde un notebook, o la transcripción en la PC es obligatoria?
5. ¿Permite Databricks Free Edition montar un agente propio con funciones de Unity Catalog como herramientas, o solo la consulta en lenguaje natural sobre tablas?

[↑ Volver al índice](#índice)

## Fuente de datos

La fuente es la estadística financiera mensual de la SBS, publicada como archivos descargables sin clave de acceso. El patrón de la ruta, comprobado contra el servidor, es:

```
https://intranet2.sbs.gob.pe/estadistica/financiera/[año]/[Mes]/[cuadro]-[abrev][año].XLS
```

donde `[Mes]` es el nombre completo del mes y `[abrev]` su abreviatura de dos letras. Las doce combinaciones se verificaron una por una: `Enero/en`, `Febrero/fe`, `Marzo/ma`, `Abril/ab`, `Mayo/my`, `Junio/jn`, `Julio/jl`, `Agosto/ag`, `Setiembre/se`, `Octubre/oc`, `Noviembre/no` y `Diciembre/di`. La carpeta del noveno mes se escribe `Setiembre`; la variante `Septiembre` devuelve HTTP 404.

### Cuadros utilizados

| Código | Contenido | Observaciones |
| --- | --- | --- |
| `C-1301` | Indicadores financieros por caja municipal: 22 indicadores en seis grupos | Comprobado de enero de 2009 a octubre de 2026 |
| `C-1207` | Créditos directos según situación: vigentes, reestructurados y refinanciados, vencidos, en cobranza judicial, y total | Comprobado de enero de 2015 a octubre de 2026; su mes más antiguo no se ha verificado |
| `C-1101` | Balance general y estado de ganancias y pérdidas por caja municipal | Dos hojas, `bg_cm` y `gyp_cm`. Comprobado de enero de 2015 a octubre de 2026 |
| `C-1253` | Flujo de créditos castigados por tipo de crédito y caja municipal | Trimestral en 2015, con cuatro archivos; mensual desde enero de 2016 |

Los dos primeros sostienen los indicadores de calidad de cartera. `C-1101` aporta el patrimonio, el resultado del ejercicio, el gasto en provisiones y la línea de utilidad o pérdida por venta de cartera crediticia. `C-1253` aporta los castigos, que no figuran en ninguno de los otros tres.

Los indicadores que entrega `C-1301` se agrupan en solvencia, calidad de activos, eficiencia y gestión, rentabilidad, liquidez y posición en moneda extranjera. Los directamente relevantes para este proyecto son el ratio de capital global, los créditos atrasados sobre créditos directos en sus variantes por criterio y por moneda, los créditos con más de noventa días de atraso, las provisiones sobre créditos atrasados, la cartera de alto riesgo sobre créditos directos, y la utilidad neta anualizada sobre patrimonio y sobre activo.

[↑ Volver al índice](#índice)

### Entidades cubiertas

El cuadro de indicadores incluye once cajas municipales de ahorro y crédito, la Caja Municipal de Crédito Popular de Lima, y dos totales:

| Columna | Naturaleza |
| --- | --- |
| CMAC Arequipa, Cusco, Del Santa, Huancayo, Ica, Maynas, Paita, Piura, Sullana, Tacna y Trujillo | Cajas municipales de ahorro y crédito |
| CMCP Lima | Caja municipal de crédito popular, de régimen distinto |
| TOTAL CMAC | Agregado oficial de las once anteriores |
| TOTAL CM | Agregado oficial incluyendo CMCP Lima |

Que la fuente publique los totales resuelve un problema que un cálculo propio no resolvería: el promedio del sistema no es una estimación del proyecto, es la cifra del regulador. Las dos columnas de total se cargan marcadas como agregados, para que ningún cálculo las confunda con una entidad.

CMCP Lima se carga marcada como tipo distinto, porque su régimen no es el de una CMAC y promediarla con ellas sin advertirlo sería un error de lectura.

[↑ Volver al índice](#índice)

### Período

De enero de 2015 a octubre de 2026, unos 142 meses. El límite inferior deja dos años de comportamiento normal por delante del tramo en que empieza el deterioro que el proyecto estudia, de modo que hay una línea de base contra la cual medirlo, y mantiene el volumen de descarga en un tamaño que una corrida puede completar de una vez. Hay archivos disponibles desde 2009, así que ampliar el período hacia atrás es una decisión de alcance y no una limitación de la fuente.

[↑ Volver al índice](#índice)

### Hallazgos sobre el formato

Ninguno de estos puntos está documentado por la fuente. Todos se establecieron descargando y abriendo los archivos reales —los quince, sobre la extracción completa de 560 archivos— y cada uno obliga a una decisión de diseño.

1. **Cada cuadro tiene su propia geometría, y dos de ellas están transpuestas.** En `C-1301` las entidades ocupan las columnas y los indicadores las filas, y la hoja se parte en dos bloques colocados uno al lado del otro con la columna de etiquetas repetida en medio: en el cuadro de mayo de 2024, las siete primeras entidades ocupan las columnas 1 a 7 y las siete restantes las columnas 10 a 16. La posición de ese corte no se puede suponer constante. `C-1101` está transpuesto también, y además es el más complejo de los cuatro: **cinco** bloques de doce columnas, y dentro de cada bloque tres entidades que ocupan **tres columnas cada una**, porque el balance separa moneda nacional, moneda extranjera y total (`MN`, `ME`, `TOTAL`, en la fila siguiente a los nombres). Es el único cuadro con ese nivel de moneda, y el único cuyas dos hojas no comparten la columna de etiquetas: en `bg_cm` esa columna lleva encima `Activo` o `Pasivo`, según la sección del balance, y en `gyp_cm` va vacía. `C-1207` y `C-1253`, en cambio, llevan las entidades en filas y los conceptos en columnas, con encabezado de dos niveles y celdas combinadas en el nivel superior, de modo que la etiqueta de grupo solo aparece en la primera columna del grupo. Un único lector de geometría no sirve para los cuatro cuadros, y por eso la capa silver necesita una regla por cuadro.
2. **La extensión no indica el formato.** Archivos con extensión `.XLS` son en realidad del formato XLSX. Sobre la extracción completa son dos de 560: el cuadro de indicadores de enero de 2019 y el de setiembre de 2022. Son pocos, y por eso mismo peligrosos: un extractor que decida por la extensión funciona 558 veces y falla dos, en archivos que nadie sospecharía. El formato real se reconoce por los primeros bytes del archivo. La librería `openpyxl` además rechaza el archivo por su extensión, de modo que hay que entregarle el contenido y no la ruta.
3. **Las etiquetas de los indicadores cambian entre años.** La fila de créditos atrasados del cuadro de enero de 2014 no coincide en redacción con la de enero de 2016. El emparejamiento por texto exacto no es viable en una serie de doce años.
4. **Las entidades no se renombran, pero su etiqueta no es estable.** Comprobado sobre los 142 archivos del cuadro de indicadores: ninguna caja municipal cambió de denominación en doce años, a diferencia de lo que ocurre en banca múltiple, donde el Banco Financiero pasa a ser Banco Pichincha. Aun así, sobre los cuatro cuadros aparecen **treinta y una etiquetas distintas para catorce entidades**, por tres motivos mecánicos. El primero es la marca de nota al pie, que la fuente pega al nombre de forma inconsistente: `CMAC Piura 1/`, `CMAC Piura1/`, `CMAC Piura 2/`, `CMAC Piura /2`, `CMAC Piura**` y `CMAC Piura***` son la misma entidad. El segundo es el espaciado interno, con nombres como `CMAC⟨22 espacios⟩Arequipa` o `TOTAL
CMAC`. El tercero es que cada cuadro escribe distinto: `C-1301` dice `CMCP Lima` y `C-1101` escribe `Caja Municipal de Crédito Popular Lima`, y donde `C-1101` pone `CREDITO` sin tilde, `C-1207` y `C-1253` ponen `CRÉDITO`. Emparejar por texto exacto perdería datos en silencio.
5. **El nombre corto del total designa al agregado grande.** `C-1207` y `C-1253` publican dos totales: `TOTAL CAJAS MUNICIPALES DE AHORRO Y CRÉDITO`, que son las once CMAC, y `TOTAL CAJAS MUNICIPALES`, que las incluye además a la CMCP Lima. El nombre más largo designa al conjunto más pequeño, al revés de lo que sugiere la intuición, y solo la posición en la hoja lo revela: el largo aparece antes de la fila de CMCP Lima y el corto después. En `C-1301` los mismos dos agregados se llaman `TOTAL CMAC` y `TOTAL CM`. Confundirlos metería a una entidad de régimen distinto dentro del promedio contra el que se compara todo.
6. **La fila del encabezado se mueve, y no en todos los cuadros igual.** Comprobado sobre los 142 meses de los cuatro cuadros, con las seis hojas que publican:

| cuadro · hoja | fila | en cuántos archivos |
| --- | --- | --- |
| `C-1301` · Indic-CM | 4 | 124 |
| `C-1301` · Indic-CM | 3 | 18 |
| `C-1101` · bg_cm y gyp_cm | 5 | 142, siempre |
| `C-1207` · CM (primera fila de datos) | 6 | 140 |
| `C-1207` · CM | 7 | 2 |
| `C-1253` · CM (primera fila de datos) | 7 | 130 |
| `C-1253` · CM | 8 | 4 |

   La lección no es la tabla, que podría cambiar con el próximo mes publicado, sino que **la fila no se puede fijar como constante en ningún cuadro**, ni tampoco la posición del corte entre bloques. La regla que sí aguanta los 142 meses es buscarla: la fila del encabezado es aquella donde más celdas coinciden con una denominación de `ref_entities`. Aplicada a los cuatro cuadros no falla en ninguna de las 568 hojas, y de paso distingue sola las dos geometrías: donde aparecen tres o más denominaciones **en la misma fila**, el cuadro está transpuesto; donde aparece una sola, las entidades van en filas. Ese mismo recuento revela además que el número de entidades por archivo no es constante —trece en 28 archivos de `C-1101` y catorce en los otros 114—, de modo que tampoco se puede contar con un número fijo de columnas.
7. **Cada archivo declara su propio período, y eso permite validarlo.** Los cuatro cuadros traen, en las primeras filas de la primera columna, la fecha de cierre a la que corresponden, casi siempre como número de serie de Excel en una celda que ni siquiera está marcada como fecha. La fila exacta varía entre cuadros y entre años, de modo que hay que buscarla en las primeras filas y no leerla de una posición fija. Comprobada contra el mes pedido en la URL, esa fecha demuestra que el servidor devolvió el archivo correcto, y es la validación más barata y más útil del extractor. El cuadro de indicadores añade en su fila superior una fecha de actualización en texto, que es la que permite detectar reexpresiones.
8. **Las notas al pie contienen información imprescindible, y son la única fuente de varios hechos.** El cuadro de junio de 2024 advierte que «la información de CMAC Sullana corresponde al 31/05/2024»: sin leer esa nota, un dato de mayo se publicaría como de junio. Pero el alcance es mayor. Las notas de `C-1101` documentan, con número de resolución y fecha, que CMAC Arequipa absorbió el bloque patrimonial de CRAC Señor de Luren en junio de 2015 y el de Financiera Credinka en setiembre de 2024, y que CMAC Piura absorbió el de CMAC Sullana en julio de 2024. Son tres adquisiciones que alteran el balance de la entidad adquirente sin que su cartera propia haya cambiado, y ninguna aparece en los datos numéricos: solo en la prosa de la nota. Un detector que las ignore leerá un salto contable como un cambio de comportamiento.
9. **Un cuadro cambia de frecuencia, y lo declara de otra manera.** El flujo de castigos es trimestral en 2015, con archivos solo en marzo, junio, setiembre y diciembre, y mensual desde enero de 2016. Los ocho meses intermedios de 2015 devuelven HTTP 404, que en ese tramo no indica un error sino la ausencia prevista del archivo. Los cuatro archivos trimestrales no traen fecha de cierre: declaran su período en prosa, «En el primer trimestre de 2015», y su encabezado dice «FLUJO TRIMESTRAL DE CASTIGOS» donde los mensuales dicen «FLUJO MENSUAL». La consecuencia es de fondo y no de formato: esas cuatro cifras cubren tres meses cada una, y sumarlas como si fueran mensuales subestimaría los castigos de 2015 en dos tercios. El extractor registra la frecuencia de cada archivo para que la capa silver no pueda cometer ese error por omisión.
10. **El portal web rechaza el acceso automatizado, los archivos no.** Las páginas de `www.sbs.gob.pe` devuelven HTTP 403 o un cuerpo vacío a un cliente no interactivo, mientras las descargas de `intranet2.sbs.gob.pe` responden con normalidad. En consecuencia, los códigos de cuadro no se pueden descubrir navegando el portal y deben fijarse en la configuración.
11. **El resultado de la verificación TLS depende del cliente.** El servidor presenta un certificado autofirmado en su cadena. `curl` rechaza la conexión con el error 60, mientras `requests` de Python la completa con la verificación activada y devuelve HTTP 200. La diferencia está en el almacén de certificados que usa cada uno, no en el servidor. El extractor se escribió en Python por otras razones, pero esta es una de ellas: no hace falta desactivar la verificación en ningún punto, y el proyecto no incorpora esa mala práctica.

12. **El valor de una celda puede contener un salto de línea, y eso rompe la carga en silencio.** Sobre la extracción completa hay **830 celdas cuyo texto lleva un salto de línea dentro**, repartidas en 196 de los 560 archivos: 722 en `C-1301` y 108 en `C-1207`. No son casos raros ni dañados, son dos cosas corrientes. Una es el encabezado de dos renglones, que el Excel guarda como un único valor con el salto incluido: `En Cobranza⏎Judicial`, `Total Créditos⏎Directos`. La otra son las notas al pie, que además contienen comillas dobles en veinticuatro casos, y entre ellos los de las adquisiciones de CRAC Luren y de Credinka. La transcripción a CSV los conserva correctamente, entrecomillando el campo y doblando la comilla interna según RFC 4180, pero el lector de CSV de Spark no lee eso por omisión: no deja que un campo entrecomillado cruce el fin de línea y espera la barra invertida como carácter de escape. Con los valores por omisión, cada salto de línea parte un registro en dos y la carga **termina sin error** con filas inventadas y valores truncados. Hace falta `multiLine => true` y `escape => '"'`. Lo importante del hallazgo es el modo de fallo, no la opción: una carga que se corrompe sin avisar solo se detecta si algo la contrasta, y aquí la detectó el control que compara, archivo por archivo, las filas cargadas contra las celdas que anotó el extractor. Ese control es lo que convierte un error silencioso en un error ruidoso.

13. **El total publicado no siempre es la suma de sus partes, y el error se propaga a los agregados.** En `C-1207` las cinco columnas de situación —vigentes a corto y a largo plazo, reestructurados y refinanciados, vencidos, y en cobranza judicial— deberían sumar la columna de total. Comprobado sobre las 1 960 filas de entidad de los 142 meses, **cuadran 1 954 y fallan 6**, que son dos incidentes y no seis: CMAC Sullana en octubre de 2018, cuyo total excede la suma en 3 794,358 miles de soles, y CMAC Maynas en marzo de 2020, cuyo total queda 71,119 por debajo. Lo revelador no es la discrepancia sino su propagación: en los dos casos **la misma diferencia, al céntimo, reaparece en las dos filas de agregado** del mismo archivo. Eso demuestra que la fuente construye los totales del sistema sumando los totales publicados por cada entidad, no volviendo a sumar los componentes, de modo que una inconsistencia en una sola entidad contamina la cifra contra la que se compara a todas las demás. Tiene además una coincidencia que conviene no sobreinterpretar y tampoco ignorar: la mayor de las dos afecta a CMAC Sullana, la entidad cuyo desenlace es el caso de prueba del proyecto, seis años antes de su liquidación. El valor metodológico del hallazgo es que la comprobación es barata —una suma— y que sin ella la inconsistencia es invisible: ambos archivos se descargan, se abren y se transcriben sin el menor síntoma. Es la clase de control que la capa silver debe aplicar y registrar, no corregir por su cuenta.

14. **Junio de 2024 trae filas sin etiqueta, el mes antes de la fusión.** En `C-1101` cada bloque repite su columna de etiqueta, y el concepto de un número es el texto de la columna de etiqueta más cercana a su izquierda. En 142 meses eso resuelve 914 418 valores. Las excepciones son **90 celdas, todas del mismo mes**: en junio de 2024, nueve filas del balance y otras tantas del estado de resultados llevan números en las columnas de los agregados y **no llevan etiqueta en ninguna de las cinco columnas de etiqueta de su fila**, de modo que no hay manera de saber qué concepto son. Mayo tiene cero casos y julio tiene cero. Dos cosas lo vuelven interpretable y no alarmante: todos los valores huérfanos son `0.0`, así que no se pierde ninguna cifra, y julio de 2024 es el mes en que la hoja se estrecha —de 56 a 52 columnas— porque CMAC Sullana deja de existir al absorberla CMAC Piura. Junio es, por tanto, el último archivo preparado con la plantilla vieja, y esas filas en blanco parecen el rastro de una transición hecha a mano sobre la hoja. El valor metodológico es el de la decisión, no el del dato: esas 90 celdas **no se descartan**, van a `silver_quarantine` con su motivo y su celda de origen, de manera que la cuenta cierra —914 522 celdas numéricas en la zona de datos son 914 418 en la serie más 104 en cuarentena— y la anomalía queda disponible para mirarla en vez de desaparecer.
15. **El subnivel del encabezado de `C-1207` no describe su columna, y la propia fuente lo desmiente.** El cuadro trae encabezado de dos niveles, y en dos de sus seis columnas el nivel inferior dice algo que el dato contradice: bajo `Vencidos` pone `Hasta 4 meses`, y bajo `En Cobranza Judicial` pone `Reestruct. y Refinanciados`, concepto que ya ocupa la columna anterior con otro valor. Cruzadas contra el balance de `C-1101` por entidad y mes, esas dos columnas resultan ser **todos** los vencidos y la cobranza judicial entera: cuadran en **1533 de 1533** pares entidad·mes, mientras que la lectura literal del subnivel acierta **cero** veces. El árbitro está en un tercer cuadro: cuando la SBS publica en `C-1301` el ratio `Créditos Atrasados (criterio SBS) / Créditos Directos`, se reconstruye exactamente sumando esas dos columnas —1641 de 1641 coincidencias, y ninguna con la lectura literal—, de modo que la fuente usa las columnas de una manera y las rotula de otra. El texto del encabezado es idéntico en los 142 meses, de 2015-01 a 2026-10, así que no es un mes suelto ni una errata reciente; la hipótesis de que sean restos de un encabezado antiguo con más subdivisiones no se puede comprobar, porque la serie no empieza antes de 2015. Un detector textual tampoco sirve: `Reestructurados y Refinanciados` y `Reestruct. y Refinanciados` no son la misma cadena, y solo la aritmética contra otro cuadro lo delata. La decisión de diseño que impone es que silver **no propague el subnivel cuando su etiqueta superior ocupa una sola columna** —regla estructural, no una lista de excepciones: descarta esos dos sin nombrarlos, deja intactos los siete de `C-1253`, donde `FLUJO MENSUAL DE CASTIGOS` sí cubre siete columnas, y afecta a 3 920 de las 11 760 filas de `C-1207`—, y que dos controles cruzados, contra `C-1101` y contra `C-1301`, vigilen que la lectura siga siendo válida.

El décimo punto tiene consecuencias de método, no solo técnicas: la lista de cuadros es una decisión documentada del proyecto, no un descubrimiento automático, y conviene registrarla con su fecha de comprobación.

[↑ Volver al índice](#índice)

## Metodología y arquitectura

El proyecto se construye por fases, y cada fase se valida contra los datos reales antes de pasar a la siguiente. No se avanza sobre una capa cuyo resultado no se haya comprobado.

```text
ZONA 1 — PC (on-premise): depende de la fuente pública

┌────────────────────────────────────────────────────────────────────┐
│ SBS · estadística financiera mensual                               │
│ un archivo de Excel por mes y por cuadro, sin clave de acceso      │
└────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────┐
│ extraer_sbs.py                                                     │
│ recorre meses y cuadros; reconoce el formato real por sus bytes;   │
│ valida cada archivo contra el período que él mismo declara;        │
│ escribe en una carpeta provisional y solo la nombra al terminar    │
└────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────┐
│ landing/AAAA-MM-DD_HHMMSS/                                         │
│ manifiesto.json                 qué se pidió, qué llegó, qué faltó │
│ celdas/<cuadro>-<AAAA-MM>.csv   una fila por celda, como texto     │
│ crudo/<cuadro>-<AAAA-MM>.XLS    el original; se queda en la PC     │
└────────────────────────────────────────────────────────────────────┘

══════════════════════════════════════════════════════════════════════
  FRONTERA · ÚNICO CRUCE: subir_a_volume.py → PUT /api/2.0/fs/files
══════════════════════════════════════════════════════════════════════

ZONA 2 — Databricks Free Edition: depende solo de archivos ya bajados

┌────────────────────────────────────────────────────────────────────┐
│ Volume gestionado de Unity Catalog · SOLO TRÁNSITO                 │
│ /Volumes/workspace/morosidad/landing/<AAAA-MM-DD_HHMMSS>/          │
│ se vacía en cuanto bronze ha leído: en la nube quedan las tablas   │
└────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────┐
│ BRONZE · bronze_cells + bronze_files                           │
│ una fila por celda, como texto, con su hoja, fila y columna        │
└────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────┐
│ SILVER · silver_series + silver_quarantine                            │
│ entidad × mes × concepto, tipificado y validado,                   │
│ con ref_entities resolviendo los cambios de nombre                │
└────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────┐
│ GOLD · gold_indicators + gold_alerts + gold_evaluation               │
│ indicadores, comparación contra el total, alertas y su evaluación  │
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

Databricks Free Edition restringe la salida a internet: el acceso «está restringido a un conjunto limitado de dominios de confianza», según sus [limitaciones publicadas](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations), y la SBS no está entre ellos.

En consecuencia, la extracción corre en una PC y Databricks recibe archivos, no llamadas a la fuente. El efecto secundario es favorable: la plataforma nunca depende de la disponibilidad de la SBS.

[↑ Volver al índice](#índice)

### El problema del formato, y su solución

Esta es la decisión de arquitectura central del proyecto. Databricks lee de forma nativa JSON, CSV y Parquet mediante `read_files`, pero no lee Excel. No existe en la plataforma un equivalente directo para abrir un `.XLS`, y en Free Edition no está verificado que se pueda instalar la librería que haría falta.

La solución adoptada es transcribir cada descarga en la PC a un CSV con una fila por celda, con siete columnas: cuadro, período, hoja, fila, columna, valor y tipo. Bronze lee esa transcripción. El Excel original se conserva byte por byte en la zona de aterrizaje, como evidencia de lo que entregó la fuente.

El valor va siempre como texto, sin convertir ni redondear, y el tipo registra cómo guardaba la celda su contenido en el archivo de origen: texto, número, fecha, booleano o error. Esa distinción no es decorativa. Un número guardado como texto y un número guardado como número se ven igual al leerlos y significan cosas distintas, y es precisamente el tipo de diferencia que la capa silver necesita poder detectar.

Las celdas vacías no se escriben, y el manifiesto guarda a cambio las dimensiones de cada hoja. Así la ausencia de una celda dentro de esas dimensiones significa «vacía», que es un dato, y queda distinguida de «fuera del cuadro», que no lo es.

El punto que sostiene la decisión es que transcribir no es limpiar. La transcripción no decide qué columna es una entidad ni qué fila es un indicador; solo traslada el contenido de las celdas a un formato que la plataforma sabe abrir. Toda la interpretación sigue ocurriendo en silver.

#### El Volume es tránsito, no almacén

Los archivos viven en la PC. En la plataforma viven las tablas.

Free Edition no admite ubicaciones de almacenamiento propias y la plataforma no puede leer el disco de una PC, de modo que el Volume es la única vía de entrada posible. Pero ser la única vía de entrada no lo convierte en el sitio donde el dato debe quedarse. El ciclo de carga tiene tres pasos y termina dejándolo vacío: suben los CSV y el manifiesto, bronze los lee y construye sus tablas, y un script los borra. Lo que persiste en la nube son las tablas; lo que persiste como archivo está en la zona de aterrizaje de la PC.

El período completo ocupa 118 MB en la PC, de los que 66 MB son los Excel originales y 52 MB las transcripciones, repartidas de forma muy desigual: el cuadro de balance es por sí solo 47 de esos 52 MB, porque sus dos hojas tienen 164 filas por 56 columnas cada mes. Los originales no suben nunca, porque ningún notebook los abre. De las transcripciones sube una copia temporal que se borra al terminar la carga.

La evidencia no depende de que el archivo esté en la nube. El manifiesto guarda la huella SHA-256 de cada archivo original, y esa huella entra en `bronze_files`: la tabla conserva la prueba de qué bytes entregó la fuente sin conservar los bytes, y cualquier discusión sobre una cifra se resuelve presentando el archivo de la PC y comprobando que su huella coincide. Esa distinción importa precisamente porque la fuente reexpresa el pasado, según documenta el caso 3: volver a descargar un mes no garantiza recuperar lo que se descargó entonces, y por eso la huella se registra en el momento de la descarga y no después.

La contrapartida se asume de forma explícita: reconstruir bronze desde cero exige volver a subir desde la PC, porque en el Volume no habrá nada que releer. A cambio, el proyecto no gasta en almacenamiento permanente de una cuenta gratuita por archivos que ya hizo su trabajo, y la pregunta de dónde está el original tiene una sola respuesta en vez de dos.

[↑ Volver al índice](#índice)

#### Por qué no se insertan las filas directamente

Cabe prescindir del Volume por completo: el conector SQL permite insertar filas desde la PC con `INSERT ... VALUES`, y el proyecto lo hace para las dos tablas de referencia, cuarenta filas en cinco sentencias. La pregunta legítima es por qué no hacer lo mismo con bronze.

Por la escala, y por cuál es el recurso realmente escaso. Bronze son 1 067 336 filas: en lotes de veinte, el tamaño que usa el proyecto hermano para sus registros de ejecución, serían más de cincuenta mil sentencias; aun en lotes de quinientas pasarían de dos mil, cada una con su ida y vuelta contra un warehouse 2X-Small. Leer un CSV del Volume con `read_files` es una sola sentencia.

La documentación de Free Edition declara una cuota diaria de **cómputo**, cuyo exceso apaga el entorno por el resto del día, y no publica ninguna cifra de almacenamiento. Insertar fila a fila cambiaría 52 MB de archivos temporales, que se borran, por horas de warehouse, que es justamente lo que está racionado. La vía del Volume es la que menos consume del recurso limitado.

El criterio que queda, y que el proyecto aplica: **lo pequeño y curado a mano se inserta; lo masivo pasa por el Volume y el Volume se vacía.**

[↑ Volver al índice](#índice)

#### La equivalencia de entidades no depende del cuadro ni del mes

La tabla de equivalencias tiene cuatro columnas —denominación, código, nombre y tipo— y ninguna registra dónde se encontró la etiqueta. La razón es que confundir una observación con una condición rompería la serie de la forma más difícil de detectar.

La denominación `CMAC Piura /2` se observó una sola vez, en el cuadro de balance de julio de 2024. Si la tabla guardara ese dato como parte de la clave y la capa silver cruzara por denominación y cuadro, el día en que la fuente escriba esa misma etiqueta en el cuadro de indicadores la fila no casaría, y el valor se perdería sin que nada avisara. La etiqueta identifica a la entidad por sí sola; el cuadro donde apareció es historia de una extracción concreta, no una propiedad de la entidad.

Lo observado se conserva en un archivo aparte, con una columna que indica de qué extracción proviene. Sirve para revisar la curaduría y para documentar cuándo apareció cada forma, y puede quedar desactualizado sin consecuencias, porque ninguna capa lo consume.

[↑ Volver al índice](#índice)

#### Resumen: dónde vive cada cosa

| Qué | Dónde vive | Cuánto |
| --- | --- | --- |
| Excel originales de la SBS | La PC, zona de aterrizaje, permanente | 66 MB |
| Transcripciones en CSV | La PC, zona de aterrizaje, permanente | 52 MB |
| Copia temporal de las transcripciones | El Volume, se borra tras cargar bronze | 52 MB, después 0 |
| Tablas bronze, silver y gold | Databricks, permanente | Lo que pesen las tablas |
| `ref_entities` y `ref_events` | Databricks, sin pasar por el Volume | 40 filas |

La alternativa, leer el Excel dentro del notebook, se mantiene como pregunta abierta. Si resultara viable, eliminaría la transcripción; el diseño está hecho para que ese cambio afecte solo a bronze.

[↑ Volver al índice](#índice)

### Decisiones de diseño y su motivo

| Decisión | Motivo |
| --- | --- |
| Una subcarpeta por extracción, con fecha y hora | Ninguna corrida sobrescribe otra; permite detectar que la fuente reexpresó el pasado |
| Guardar el Excel byte por byte, sin reformatear | El crudo es la evidencia de lo que entregó la fuente |
| Transcribir las celdas a CSV en la PC | La plataforma no lee Excel; la transcripción no interpreta |
| Subir al Volume solo la transcripción y el manifiesto | Los originales son dos tercios del peso y ningún notebook los abre; su huella SHA-256 viaja en el manifiesto |
| Vaciar el Volume una vez cargado bronze | Es la vía de entrada, no el almacén; el sistema de registro es la zona de aterrizaje de la PC |
| Insertar las tablas de referencia por el conector SQL, sin Volume | Cuarenta filas no justifican un archivo; lo masivo sí |
| Escribir en una carpeta provisional y renombrarla al terminar | Una corrida interrumpida deja una carpeta marcada como parcial, nunca una que aparente estar completa |
| Contrastar el período que declara el archivo contra el que se pidió | Es la prueba de que el servidor devolvió el mes correcto, y cuesta una comparación |
| Un manifiesto por extracción | Registra de cada archivo su cuadro, su mes, su formato real, su frecuencia, su huella SHA-256 y las dimensiones de sus hojas |
| Registrar un 404 como ausencia y no como fallo | En 2015 el cuadro de castigos no existe ocho meses de doce; tratarlo como error detendría la corrida sin motivo |
| Tabla de equivalencias de entidad, explícita y versionada | Los nombres cambian; emparejar por texto rompería la serie en silencio |
| Reconocer el formato por los primeros bytes | La extensión del archivo no es confiable |
| Reconstruir las tablas completas en cada corrida | A este volumen es más simple y más auditable que una carga incremental |
| Fallar de forma visible si una validación no cuadra | Una tabla incompleta que no avisa es peor que un proceso detenido |
| Espaciar las descargas con una pausa | La cortesía con una fuente pública es parte del método |
| No comprimir las transcripciones | Mediría 8 MB en vez de 52, pero el Volume se vacía igual y nadie ha medido que la subida estorbe; añadir una incógnita sin verificar al paso que menos se conoce es peor negocio que ahorrar 44 MB transitorios |

[↑ Volver al índice](#índice)

### Cómo se verifica

La verificación distingue tres grados, y el documento es explícito sobre cuál aplica a cada afirmación:

1. **Documentado**: respaldado por una página de la documentación oficial, citada.
2. **Comprobado**: ejecutado contra los datos o la plataforma reales, aunque la documentación no lo cubra.
3. **Sin verificar**: supuesto razonable todavía no contrastado, marcado como tal.

Los controles de integridad acompañan a cada carga: el número de celdas transcritas debe coincidir con el que registró el manifiesto, todo archivo debe tener su entrada en él, toda entidad leída debe resolverse contra la tabla de equivalencias, el período que declara el archivo debe coincidir con el mes que se le pidió, y ningún valor de frecuencia trimestral puede entrar en un cálculo mensual sin convertirse antes.

[↑ Volver al índice](#índice)

## Diseño de las capas

Todas las tablas viven en un solo esquema, `workspace.morosidad`, con la capa como prefijo del nombre. Un esquema por proyecto mantiene junto lo que se consulta junto y evita multiplicar permisos. Las tablas de referencia, que no provienen de la fuente sino de una curaduría manual, llevan el prefijo `ref_`.

| Capa | Tabla | Una fila por | Estado |
| --- | --- | --- | --- |
| Referencia | `ref_entities` | denominación encontrada, con su entidad canónica | Construida: 31 filas |
| Referencia | `ref_events` | hecho regulatorio conocido, con su fecha | Construida: 9 filas |
| Bronze | `bronze_cells` | archivo, hoja, fila y columna | Escrita, sin ejecutar |
| Bronze | `bronze_files` | archivo pedido, incluidos los ausentes | Escrita, sin ejecutar |
| Silver | `silver_series` | entidad, mes y concepto | Diseñada |
| Silver | `silver_quarantine` | fila rechazada y motivo | Diseñada |
| Gold | `gold_indicators` | entidad y mes, con el total del sistema y la variación | Diseñada |
| Gold | `gold_alerts` | anomalía detectada | Diseñada |
| Gold | `gold_evaluation` | alerta contrastada contra un hecho conocido | Diseñada |

### Referencia: lo que la fuente no dice

Dos tablas no provienen de los archivos y se cargan a mano, con su origen citado.

`ref_entities` resuelve la identidad a lo largo del tiempo: para cada denominación encontrada en los archivos, registra la entidad canónica a la que corresponde, su tipo, y el rango de meses en que esa denominación aparece. Es lo que evita que un cambio de nombre parta una serie en dos entidades distintas. Se construye a partir de las denominaciones que la extracción encuentre, no al revés, y una denominación sin entrada detiene la carga.

`ref_events` registra los hechos regulatorios con fecha: la intervención de julio de 2024, la disolución del día siguiente, la adjudicación a la Caja Municipal de Piura, el período de las medidas de alivio por la pandemia. Es la referencia contra la cual se evalúa el detector, y su fuente son las resoluciones publicadas, citadas una por una.

[↑ Volver al índice](#índice)

### Bronze: celdas, sin interpretar

Bronze carga las transcripciones tal cual, sin convertir nada: todos los valores siguen siendo texto. Hay dos tablas porque hay dos niveles de grano.

`bronze_cells` tiene una fila por celda, con la hoja, el número de fila, el número de columna y el valor como texto. Es deliberadamente tonta: no sabe qué es una entidad ni qué es un indicador. Esa ignorancia es la que permite demostrar, más adelante, qué decía exactamente el archivo.

`bronze_files` tiene una fila por archivo **pedido**, no por archivo recibido: incluye los ausentes y los fallidos con su motivo. Un mes que la fuente no publicó es información, y sin esa fila no habría forma de distinguir «la SBS no lo publicó» de «se nos olvidó pedirlo». De cada archivo trae su cuadro, su mes, el formato real detectado, la frecuencia, el período que el archivo declara, su huella SHA-256 y las dimensiones de sus hojas.

Lo que no trae son las notas al pie ni la fecha de actualización, y conviene decir por qué, porque el diseño inicial las preveía aquí. Ambas son celdas, y extraerlas exige saber en qué fila están: la fecha de actualización aparece en la fila 0 de un cuadro y en la 2 de otro, y la posición de las notas cambia entre años. Eso es interpretar una posición, que es precisamente lo que bronze no hace. Las dos viajan en `bronze_cells` como cualquier otra celda, y es la capa silver la que las localiza y las eleva a columna.

Cada fila de ambas tablas lleva columnas de trazabilidad: la carpeta de extracción, el archivo, la fecha de extracción y el momento en que el notebook cargó la fila.

[↑ Volver al índice](#índice)

### El problema de la geometría, y su solución

Como la tabla de origen está transpuesta y partida en bloques, lo único que une un valor con su entidad y su indicador es su posición en la hoja. Y esa posición cambia entre años: cambian las etiquetas, cambia el número de entidades y puede cambiar el punto donde la hoja se parte en dos.

La solución es que la interpretación de la geometría ocurra en silver y quede escrita como dato, no como supuesto del código. Silver localiza la fila de cabecera buscando una denominación conocida de `ref_entities`, deduce de ella el mapa de columnas a entidades, y localiza las filas de indicadores por coincidencia aproximada contra un catálogo de conceptos. El mapa resultante se registra, de modo que para cada archivo queda constancia de cómo se interpretó.

El control que cierra el riesgo es doble: toda columna con contenido numérico debe resolverse a una entidad, y la fecha de referencia que declara el archivo debe coincidir con el mes de su nombre. Si una columna queda sin entidad, o si las fechas no coinciden, la carga se detiene en lugar de atribuir cifras a la entidad equivocada.

[↑ Volver al índice](#índice)

### Silver: tipificar, identificar y apartar

Silver convierte y valida, y es donde el dato se vuelve utilizable:

- Las celdas numéricas pasan a número decimal; las que no se puedan convertir van a cuarentena con su motivo.
- La fecha de referencia del archivo pasa a fecha y se convierte en el mes de la serie.
- Cada denominación de entidad se resuelve a su entidad canónica mediante `ref_entities`, y se conserva la denominación original junto a la canónica.
- Cada fila de indicador se resuelve a un concepto del catálogo, con su unidad y su naturaleza: ratio, saldo o flujo.
- Los agregados oficiales y CMCP Lima quedan marcados, para que ningún cálculo los confunda con una CMAC.
- Si un mes aparece en varias extracciones, se conserva el de la extracción más reciente y se registra la discrepancia.
- Los valores que una nota al pie declara correspondientes a otro mes se marcan como arrastrados, con el mes real al que pertenecen.

Lo que no cumple una regla no se descarta: va a la tabla de cuarentena con el motivo, y el recuento de cuarentena forma parte del resultado de la corrida.

[↑ Volver al índice](#índice)

### Gold: responder preguntas

Gold existe para las preguntas de negocio, y su forma se deriva de ellas.

`gold_indicators` entrega, por entidad y mes, los indicadores de calidad de cartera y solvencia, el valor del total del sistema en ese mes, la diferencia contra ese total, la variación respecto a doce meses antes, y el castigo y la venta de cartera del período. Esa última pareja de columnas es la que permite responder si una mejora de la morosidad vino de cobrar o de limpiar.

`gold_alerts` entrega una fila por anomalía detectada, con la entidad, el mes, el tipo de anomalía, su magnitud y si se refiere a un problema del dato o a un deterioro de la entidad. La distinción es necesaria: un valor arrastrado y una caída del ratio de capital no son el mismo tipo de hallazgo.

`gold_evaluation` cruza las alertas contra `ref_events` y responde la pregunta del objetivo 7: cuántos meses antes de un desenlace conocido se levantó la primera alerta sobre la entidad involucrada, y cuántas alertas se levantaron sobre entidades que no tuvieron desenlace. Es la tabla que convierte el detector en algo evaluable en lugar de opinable.

[↑ Volver al índice](#índice)

## Diseño del agente

El agente es la capa que convierte las tablas en respuestas, y se construye en dos etapas deliberadamente desiguales: primero la que no requiere código, después la que da control.

### Etapa 1: Genie sobre las tablas gold

Genie responde en lenguaje natural sobre tablas existentes, sin que haya que programar nada. Se usa primero por una razón de método: si Genie no logra responder las preguntas de negocio, el problema está en la forma de las tablas gold, no en el agente. Es, en ese sentido, una prueba de diseño de la capa gold.

Lo que Genie necesita no es código sino contexto, y eso se prepara desde la capa gold:

- Comentarios en cada tabla y cada columna, en español, que digan qué mide y en qué unidad.
- Nombres de columna sin ambigüedad, que distingan el indicador de la entidad del total del sistema.
- Las definiciones de negocio resueltas en la tabla, no dejadas al modelo: la variación a doce meses ya calculada, la diferencia contra el total ya calculada.
- Preguntas de ejemplo registradas en el espacio de Genie, tomadas de las preguntas de investigación.

La limitación esperada es que Genie redacta SQL libre, de modo que la definición de «empeoró» o de «dato sospechoso» queda a su criterio en cada consulta.

[↑ Volver al índice](#índice)

### Etapa 2: agente propio con funciones de Unity Catalog como herramientas

La segunda etapa fija esas definiciones. Cada regla de negocio se escribe como una función de Unity Catalog, y el agente invoca funciones en lugar de redactar consultas.

| Función | Devuelve | Pregunta que atiende |
| --- | --- | --- |
| `indicadores_entidad(entidad, desde, hasta)` | La serie mensual de la entidad con su marca de calidad | Evolución de una caja |
| `empeoraron_ultimos_12m(indicador, n)` | Las n entidades con mayor deterioro, en puntos porcentuales | Qué cajas empeoraron más |
| `sobre_total_sistema(indicador, mes)` | Entidades por encima del total y su diferencia | Qué cajas están sobre el sistema |
| `mejora_explicada(entidad, desde, hasta)` | La variación de la morosidad junto a los castigos y la venta de cartera del período | Si una mejora vino de cobrar o de limpiar |
| `alertas(entidad, desde, hasta)` | Las anomalías detectadas, con tipo y magnitud | En qué meses hay datos sospechosos o deterioro |

La ventaja práctica es la reproducibilidad de la respuesta: dos preguntas equivalentes devuelven la misma cifra, porque ejecutan la misma función.

[↑ Volver al índice](#índice)

### La advertencia no es opcional

El requisito de avisar cuando un dato es dudoso no se resuelve con una instrucción al modelo, que puede omitirla. Se resuelve en la estructura de los datos: cada función devuelve, junto a la cifra, la marca de calidad y su motivo, y las filas en cuarentena nunca entran en los cálculos sin quedar contabilizadas.

Así, el agente no puede entregar una cifra marcada sin tener la marca delante. Un ejemplo del comportamiento esperado: preguntado por los indicadores de junio de 2024 de la entidad cuyo dato está arrastrado, debe entregar la cifra y señalar que corresponde a mayo según la nota de la fuente, en lugar de presentarla como el dato del mes.

[↑ Volver al índice](#índice)

### Cómo se evaluará

La evaluación usa casos con respuesta conocida, no una impresión de calidad:

1. Las cinco preguntas de negocio, contrastadas contra el resultado de la consulta SQL equivalente.
2. Los casos de alerta documentados en este documento, que el agente debe señalar sin que se le pregunte por ellos explícitamente.
3. Una pregunta sobre una entidad que no está cargada, ante la cual debe decir que no tiene el dato en lugar de estimarlo.
4. Una pregunta que invite a comparar un período distorsionado con uno normal, ante la cual debe advertir la distorsión.

[↑ Volver al índice](#índice)

## Restricciones de la plataforma

El proyecto corre sobre Databricks Free Edition, cuyas limitaciones no son un detalle de implementación: condicionan la arquitectura.

### Documentado

Todas estas afirmaciones provienen de las [limitaciones de Free Edition](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations), salvo donde se indica otra fuente.

| Restricción | Efecto en el proyecto |
| --- | --- |
| Solo cómputo serverless; «las configuraciones de cómputo personalizadas no son compatibles» | No hay clústeres a medida; los notebooks corren sobre el cómputo que la plataforma asigna |
| «Un SQL warehouse, limitado a un tamaño de clúster `2X-Small`» | Suficiente para este volumen; obliga a no abusar de reconstrucciones |
| Salida a internet restringida a un conjunto limitado de dominios de confianza | **Determinante**: la extracción debe correr fuera de la plataforma |
| Cuota diaria sin cifra publicada; al excederla, el cómputo «se apagará y quedará no disponible por el resto del día» | No se puede dimensionar por adelantado; conviene no repetir cargas sin motivo |
| Máximo de 5 tareas de job concurrentes por cuenta | Suficiente para una cadena secuencial de notebooks |
| R y Scala no soportados | Sin efecto: el proyecto usa Python y SQL |
| Sin acuerdo de nivel de servicio y sin uso comercial permitido | El proyecto es de portafolio, no operativo |

Además, la sintaxis y los permisos para crear un Volume gestionado están documentados: hacen falta `USE CATALOG`, `USE SCHEMA` y `CREATE VOLUME` sobre el esquema ([CREATE VOLUME](https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-ddl-create-volume)). La lectura de archivos desde el Volume usa `read_files`, que expone el origen de cada fila en una columna `_metadata` con `file_path`, `file_name` y `file_modification_time`, y que no aparece en un `SELECT *` sino que debe pedirse explícitamente ([read_files](https://docs.databricks.com/aws/en/sql/language-manual/functions/read_files)).

[↑ Volver al índice](#índice)

### Comprobado, no documentado

Las páginas de Free Edition no mencionan estos puntos. Se establecieron ejecutándolos sobre el entorno real el 21 de noviembre de 2026.

- **La API de archivos funciona** con un token personal de acceso: las operaciones de creación de carpeta y subida de archivo al Volume se completaron correctamente.
- **Se pueden crear esquemas y Volumes gestionados** desde el SQL warehouse, de forma idempotente.
- **`read_files` lee sin problema** los archivos del Volume en el warehouse `2X-Small`, exponiendo la columna de metadatos.
- **Las celdas de texto de un notebook guardado como archivo `.py`** se marcan con un comentario de notebook; la página de importación y exportación de notebooks documenta el separador de celdas y la primera línea, pero no cómo marcar una celda de texto ([notebooks](https://docs.databricks.com/aws/en/notebooks/notebook-export-import)).

[↑ Volver al índice](#índice)

### Sin verificar

- **Si un notebook de Free Edition puede leer Excel**, instalando una librería de Python en el entorno serverless. De ahí la transcripción a CSV en la PC, que es la vía segura.
- **Si Free Edition permite registrar funciones de Unity Catalog como herramientas de un agente**, y la disponibilidad del marco de agentes de Mosaic AI. Ninguna de las dos páginas de Free Edition consultadas lo menciona. El diseño prevé que la etapa 1 del agente sea útil por sí sola si la etapa 2 no fuera posible.

[↑ Volver al índice](#índice)

### Restricciones del lado de la fuente

- El portal web de la SBS responde HTTP 403 o un cuerpo vacío a los clientes no interactivos, de modo que la lista de cuadros no se puede descubrir navegando y se fija en la configuración.
- El servidor de archivos presenta un certificado autofirmado en su cadena, que el extractor debe resolver usando el almacén de certificados del sistema, sin desactivar la verificación.
- El volumen de descarga es considerable, alrededor de 560 archivos para el período y los cuadros previstos, de los cuales el balance es el más pesado. Con una pausa de cortesía entre peticiones, una extracción completa toma del orden de un cuarto de hora.

[↑ Volver al índice](#índice)

## Calidad del dato y casos de alerta

Los casos que siguen se midieron sobre descargas reales de los días 7 y 8 de diciembre de 2026. Sirven de prueba de aceptación del detector, porque la respuesta correcta se conoce de antemano.

### Caso 1: un dato arrastrado, declarado solo en una nota al pie

El cuadro de indicadores de junio de 2024 presenta para CMAC Sullana exactamente los mismos valores que el de mayo: 20,71 % de créditos atrasados, 29,05 % de cartera de alto riesgo, 94,32 % de cobertura de provisiones y 10,54 % de ratio de capital global. La nota al pie del archivo lo explica: «La información de CMAC Sullana corresponde al 31/05/2024».

Es el caso más instructivo del conjunto, porque la fuente es transparente y el error sería del consumidor. Un proceso que no lea las notas publicaría un dato de mayo como si fuera de junio. De ahí que `bronze_files` cargue las notas como dato.

[↑ Volver al índice](#índice)

### Caso 2: una entidad que desaparece de la serie

Desde el cuadro de julio de 2024, la columna de CMAC Sullana ya no existe en el archivo. No es un faltante ni un cero: la entidad dejó de ser reportada porque entró en liquidación. El detector debe distinguir el fin de una serie de un hueco en los datos, y para eso existe `ref_events`.

[↑ Volver al índice](#índice)

### Caso 3: discrepancia entre la resolución y el archivo reexpresado

Las cifras que la Resolución SBS N° 02477-2024 atribuye al 31 de mayo de 2024 no coinciden con las del archivo de ese mes, descargado hoy y actualizado el 24 de julio de 2024:

| Indicador | Resolución, 11/07/2024 | Archivo, actualizado 24/07/2024 |
| --- | --- | --- |
| Cartera de alto riesgo, CMAC Sullana | 27,13 % | 29,05 % |
| Cartera de alto riesgo, total CMAC | 9,35 % | 9,63 % |
| Ratio de capital global, CMAC Sullana | 10,74 % | 10,54 % |

Que la discrepancia alcance también al total del sistema es coherente con una reexpresión posterior que incorporó los ajustes determinados por la supervisión, y que al modificar a una entidad modificó el agregado. Es una hipótesis, no un hecho verificado, y figura entre las preguntas abiertas. Lo que el caso demuestra sin ambigüedad es la utilidad de conservar cada extracción por separado: sin ese diseño, la reexpresión sería invisible.

[↑ Volver al índice](#índice)

### Caso 4: un tramo distorsionado por una medida regulatoria

Las notas de los cuadros de 2020 advierten que, en el marco de la emergencia nacional por el covid-19, se permitió a las entidades modificar las condiciones contractuales de su cartera. La consecuencia para este proyecto es que la morosidad de 2020 y 2021 está medida con un criterio más laxo que la del resto de la serie, y resulta artificialmente baja.

No es un error del dato ni del publicador: es un tramo que no se puede comparar con los demás sin advertirlo. El sistema debe marcarlo por período, no por valor.

[↑ Volver al índice](#índice)

### Caso 5: el deterioro sostenido de una entidad

Los indicadores de CMAC Sullana, leídos de los cuadros de los meses indicados, muestran un deterioro que precede en años a la intervención:

| Mes | Créditos atrasados | Cartera de alto riesgo | Provisiones / atrasados | Ratio de capital global |
| --- | --- | --- | --- | --- |
| Enero 2016 | 4,87 % | 6,95 % | 141,98 % | 12,74 % |
| Enero 2017 | 4,73 % | 6,93 % | 131,98 % | 13,59 % |
| Febrero 2019 | 18,21 % | 23,79 % | 91,15 % | 13,78 % |
| Junio 2020 | 17,91 % | 22,64 % | 99,80 % | 13,93 % |
| Junio 2022 | 13,21 % | 19,72 % | 111,05 % | 16,24 % |
| Junio 2024 | 20,71 % | 29,05 % | 94,32 % | 10,54 % |

Dos lecturas interesan. La primera es que el salto ocurre entre enero de 2017 y febrero de 2019, cinco años antes del desenlace, lo que delimita el tramo donde el detector debería encontrar la señal. La segunda es que la cobertura de provisiones cae por debajo de cien por ciento en ese mismo tramo y permanece en el entorno de ese umbral, mientras el ratio de capital global sigue dentro de lo normal hasta mucho después. Un detector que mirara solo la solvencia habría llegado tarde.

Estos seis meses son una muestra, no la serie. Su función es delimitar lo que la extracción completa debe confirmar, no sustituirla.

[↑ Volver al índice](#índice)

### Reglas de validación

| Regla | Qué detecta | Destino |
| --- | --- | --- |
| La celda numérica debe convertirse a número | Texto inesperado de la fuente | Cuarentena |
| La fecha de referencia del archivo debe ser válida y coincidir con el mes de su nombre | Archivo mal publicado o mal descargado | Carga detenida |
| Toda columna con contenido numérico debe resolverse a una entidad | Geometría mal interpretada, denominación nueva | Carga detenida |
| Todo archivo debe tener entrada en el manifiesto | Extracción incompleta | Carga detenida |
| El número de celdas transcritas debe coincidir con el del original | Transcripción incompleta | Carga detenida |
| Cada entidad y mes debe aparecer una sola vez por extracción | Duplicados | Cuarentena |
| El valor no debe repetir el del mes anterior en todos los indicadores de una entidad | Dato arrastrado | Alerta, cruzada con las notas al pie |
| La serie de una entidad no debe terminar sin un hecho que lo explique | Entidad que desaparece sin motivo registrado | Alerta |
| La variación mensual no debe superar el umbral del indicador | Saltos atípicos | Alerta |
| La serie no debe tener meses ausentes dentro de su vigencia | Huecos en el calendario | Alerta |
| La cobertura de provisiones no debe caer bajo cien por ciento | Cartera atrasada sin cubrir | Alerta de deterioro |
| Una mejora de la morosidad acompañada de castigos o venta de cartera elevados | Mejora contable, no recuperación | Alerta de deterioro |

La distinción entre cuarentena y alerta es intencional. A cuarentena va lo que no se puede usar; a alerta, lo que se puede usar pero hay que advertir. Y entre las alertas se distingue a su vez un problema del dato de un problema de la entidad, porque son hallazgos de naturaleza distinta y los consume gente distinta.

[↑ Volver al índice](#índice)

## Avance

### Infraestructura verificada

| Componente | Función | Estado |
| --- | --- | --- |
| `extraer_sbs.py` | Descarga los cuatro cuadros, valida, transcribe y escribe la zona de aterrizaje | Ejecutado sobre el período completo: 568 pedidos, 560 descargados, 8 ausencias previstas, 0 fallos |
| `subir_a_volume.py` | Sube la transcripción al Volume con la API de archivos | Ejecutado contra el workspace real; adaptado para recorrer subcarpetas y para omitir los originales |
| `limpiar_volume.py` | Vacía el Volume una vez cargado bronze | Escrito; probado en seco, no ejecutado contra el workspace |
| `construir_ref_entities.py` | Genera la tabla de equivalencias desde la extracción | Ejecutado: 31 denominaciones, 14 entidades, 0 sin emparejar |
| `cargar_referencia.py` | Carga las dos tablas de referencia por el conector SQL, sin Volume | Escrito; probado en seco |
| `01_bronze.py` | Construye `bronze_cells` y `bronze_files` desde el Volume | Escrito; su lógica y sus cinco controles simulados en local contra los 560 archivos, sin ejecutar en la plataforma |
| `credenciales.py`, `consola.py` | Carga de credenciales y corrección de la consola de Windows | En uso |
| `probar_databricks.py` | Prueba de conexión, solo lectura | Ejecutado |
| `00_preparacion.py` | Crea el esquema y el Volume | SQL ejecutado; notebook no ejecutado |

[↑ Volver al índice](#índice)

### La extracción, completa

El 8 de diciembre de 2026 se ejecutó el extractor sobre el período completo. El resultado, tomado del manifiesto:

| | |
| --- | --- |
| Archivos pedidos | 568 |
| Descargados y validados | 560 |
| Ausentes, todos previstos | 8, los meses sin cuadro de castigos de 2015 |
| Fallidos | 0 |
| Cobertura | enero de 2015 a octubre de 2026, sin un solo hueco en los tres cuadros mensuales |
| Celdas transcritas | 1 067 336 |
| Huellas SHA-256 distintas | 560 de 560, ningún archivo repetido |
| Duración | 25 minutos |
| Peso en la PC | 118 MB, de los que 66 MB son los Excel originales |

Dos resultados confirman decisiones de diseño que, sin la corrida completa, habrían quedado como conjetura. El reconocimiento del formato por los primeros bytes encontró **dos archivos XLSX con extensión `.XLS`**, en enero de 2019 y setiembre de 2022; leerlos por la extensión habría fallado en ambos. Y la validación del período identificó correctamente **los cuatro archivos trimestrales de 2015**, que declaran su período en prosa, de modo que ninguno entrará en un cálculo mensual sin convertirse antes.

La corrida comprobó además dos de los casos de alerta documentados: la columna de CMAC Sullana existe hasta junio de 2024 con su nota al pie de dato arrastrado, y desaparece desde julio.

Esa caracterización es el insumo de la fase siguiente y no hay que repetirla.

[↑ Volver al índice](#índice)

### Pendientes antes de continuar

1. **Ejecutar los notebooks** en la interfaz de Databricks, de principio a fin.

[↑ Volver al índice](#índice)

## Plan de trabajo

Cada fase se cierra con su resultado verificado antes de abrir la siguiente. El orden no es arbitrario: cada capa consume lo que produjo la anterior.

| Fase | Entrega | Estado |
| --- | --- | --- |
| 0 | Caracterización de la fuente y decisión de arquitectura | Terminada |
| 1 | Extractor de la SBS, zona de aterrizaje versionada, transcripción y manifiesto | Terminada, con el período completo extraído y validado |
| 2 | Tablas de referencia: equivalencias de entidad y hechos conocidos | Terminada: 31 denominaciones y 9 hechos |
| 3 | Bronze: celdas y archivos, con sus controles de integridad | Notebook escrito y simulado en local; pendiente de ejecutar |
| 4 | Silver: geometría resuelta, tipificado, identidad normalizada y cuarentena | Pendiente |
| 5 | Gold: indicadores, comparación contra el total y tabla de alertas | Pendiente |
| 6 | Evaluación del detector contra los hechos conocidos | Pendiente |
| 7 | Job que encadena los notebooks | Pendiente |
| 8 | Agente: Genie y, si la plataforma lo permite, agente con herramientas | Pendiente |

La fase 6 es la que convierte el trabajo en investigación y no solo en una canalización de datos: es donde el proyecto declara, con una cifra, si su detector sirve.

### Diseño del Job

El Job cubre solo la parte que corre en Databricks. La extracción y la subida ocurren en la PC, así que no pueden ser tareas del Job: se ejecutan a mano o con el programador de tareas del sistema operativo, y el Job se dispara después.

La cadena prevista es estrictamente secuencial, con tres tareas encadenadas por dependencia: bronze, luego silver, luego gold. La preparación del esquema y el Volume queda fuera, porque se ejecuta una sola vez, y la carga de las tablas de referencia también, porque es manual y poco frecuente.

Dos criterios de diseño:

- **Cada tarea depende del éxito de la anterior.** Si bronze detecta que un archivo no trae manifiesto, falla y silver no corre. Es preferible no tener tablas nuevas a tener tablas con la entidad equivocada.
- **Las validaciones fallan la tarea, no solo registran un aviso.** Un proceso que termina en verde con datos incompletos es la peor salida posible, porque nadie vuelve a mirarlo.

La restricción de Free Edition de cinco tareas concurrentes no afecta a este diseño, que nunca ejecuta más de una tarea a la vez. La cuota diaria sí aconseja no programar el Job con frecuencia alta: la fuente publica una vez al mes, de modo que una ejecución mensual basta.

[↑ Volver al índice](#índice)

## Limitaciones y trabajo futuro

### Limitaciones del alcance

- **Un solo desenlace conocido.** Hay una entidad intervenida en el período, de modo que el proyecto valida reglas contra un caso, no entrena ni evalúa un modelo predictivo. Cualquier conclusión sobre la antelación con que el deterioro es detectable se apoya en una sola observación y debe presentarse como tal.
- **El sistema detecta, no explica.** Puede señalar que una mejora de la morosidad coincide con castigos elevados, pero no acceder a las decisiones de crédito que produjeron el deterioro. Eso exigiría información que ninguna estadística agregada contiene.
- **Dos tramos no comparables.** La serie incluye el período de alivio por la pandemia, medido con criterio más laxo. El proyecto lo marca, no lo corrige.
- **Las tablas de referencia son una curaduría.** La equivalencia de entidades y la lista de hechos las construye una persona a partir de fuentes citadas. Es una dependencia manual declarada, y un error en ellas se propaga a todo lo demás.
- **Sin contraste contra la fuente de origen.** El proyecto consume la estadística agregada que publica la SBS, no los estados financieros individuales de cada entidad.

[↑ Volver al índice](#índice)

### Limitaciones técnicas

- **La plataforma no ofrece garantía de servicio** y tiene una cuota diaria sin cifra publicada, de modo que una corrida puede quedar interrumpida sin aviso previo.
- **La plataforma no lee el formato de origen**, lo que obliga a transcribir en la PC y añade un paso cuya fidelidad hay que controlar.
- **El portal de la fuente rechaza el acceso automatizado**, de modo que la lista de cuadros es una decisión documentada y no un descubrimiento verificable por el propio proceso.
- **Los notebooks no se han ejecutado** en el entorno de notebook, solo su SQL en el warehouse.

[↑ Volver al índice](#índice)

### Trabajo futuro

En orden de valor:

1. **Ampliar el período hacia atrás**, hasta 2009, lo que daría seis años más de comportamiento previo y, con ellos, un contexto más sólido para distinguir un deterioro de una oscilación.
2. **Incorporar los cuadros equivalentes de banca múltiple**, disponibles en la misma fuente y con la misma definición, para contrastar el comportamiento de las cajas municipales contra el de la banca comercial.
3. **Explotar la comparación entre extracciones** para detectar reexpresiones retroactivas, una capacidad que el diseño ya habilita y que la discrepancia del caso 3 justifica investigar.
4. **Añadir la cartera pesada y la clasificación del deudor**, que según la literatura dan una lectura más severa de la calidad de cartera que las dos medidas que el proyecto sigue.
5. **Incorporar contexto macroeconómico regional**, para contrastar si el deterioro de una caja acompaña al de su región o la excede. Exigiría una segunda fuente y cambiaría la naturaleza del proyecto, de modo que queda explícitamente fuera del alcance actual.
6. **Contrastar contra los estados financieros individuales** de las entidades, para validar algunos puntos de la serie agregada.

[↑ Volver al índice](#índice)

## Referencias

Archivos de datos descargados los días 7 y 8 de diciembre de 2026; páginas de documentación consultadas el 21 de noviembre, el 5 y el 8 de diciembre de 2026.

### Fuente de datos

- Estadística financiera de la SBS, `https://intranet2.sbs.gob.pe/estadistica/financiera/`. Consultada directamente para los cuadros `C-1301`, `C-1207`, `C-1101` y `C-1253`, y para los cuadros de banca múltiple `B-2401` y `B-2315` empleados en la comparación entre fuentes. Es la fuente de todas las cifras de este documento salvo las de las resoluciones.
- [Boletines estadísticos de la SBS](https://www.sbs.gob.pe/publicaciones/boletines-estadisticos): página de acceso a los cuadros. No fue posible abrirla de forma automatizada; el sitio responde HTTP 403 o un cuerpo vacío a las consultas no interactivas.

[↑ Volver al índice](#índice)

### Resoluciones y hechos regulatorios

- Resolución SBS N° 02477-2024, del 11 de julio de 2024: [intervención de la Caja Municipal de Ahorro y Crédito de Sullana](https://busquedas.elperuano.pe/dispositivo/NL/2305941-1). Fuente de las cifras de patrimonio efectivo, ratio de capital global, cartera de alto riesgo, pérdidas y ajustes de supervisión citadas en los antecedentes.
- Resolución SBS N° 02497-2024, del 12 de julio de 2024: declaración de disolución e inicio del proceso de liquidación.
- [Adjudicación del bloque patrimonial a la Caja Municipal de Piura](https://elperuano.pe/noticia/247689-sbs-caja-piura-asumira-la-cartera-de-creditos-y-depositos-de-caja-sullana), 12 de julio de 2024.
- [Nota de la agencia Andina sobre los motivos de la intervención](https://andina.pe/agencia/noticia-por-fue-intervenida-caja-municipal-sullana-por-sbs-992804.aspx), 11 de julio de 2024: atribución a deficiencias de gestión de riesgos, política de créditos y control interno, y mención del programa de fortalecimiento patrimonial.

[↑ Volver al índice](#índice)

### Literatura consultada

- Aguilar, G., Camargo, G. y Morales Saravia, R. (2004). [Análisis de la Morosidad en el Sistema Bancario Peruano. Informe final de investigación](https://cies.org.pe/wp-content/uploads/2016/07/analisis-de-la-morosidad-en-el-sistema-bancario-peruano.pdf). Instituto de Estudios Peruanos, octubre de 2004. Fuente de las definiciones de cartera atrasada, cartera de alto riesgo y cartera pesada, y de las advertencias sobre la confiabilidad de estos indicadores.

[↑ Volver al índice](#índice)

### Literatura localizada, no consultada en detalle

Se identifica para la revisión de literatura. Ninguna afirmación de este documento se apoya en ella.

- [Determinantes de la morosidad en las cajas municipales de ahorro y crédito](https://repositorio.up.edu.pe/backend/api/core/bitstreams/c205d9a9-e0d4-4e84-a5d4-ce40e475a5bf/content), Universidad del Pacífico.
- [La morosidad de las Cajas Municipales del Perú en la era pre y post covid](https://dialnet.unirioja.es/descarga/articulo/8617575.pdf).
- [Informe de Estabilidad del Sistema Financiero](https://www.sbs.gob.pe/Portals/0/IESF-2023-II.pdf), SBS, noviembre de 2023.
- [Documento de Trabajo 11-1999](https://www.bcrp.gob.pe/docs/Publicaciones/Documentos-de-Trabajo/1999/Documento-Trabajo-11-1999.pdf), BCRP.
- [Documento de Trabajo 05-2001](https://www.bcrp.gob.pe/docs/Publicaciones/Documentos-de-Trabajo/2001/Documento-Trabajo-05-2001.pdf), BCRP.
- [Documento de Trabajo 015-2024](https://www.bcrp.gob.pe/docs/Publicaciones/Documentos-de-Trabajo/2024/documento-de-trabajo-015-2024.pdf), BCRP.
- [Determinantes de la morosidad crediticia del Sistema Bancario Peruano para el periodo 1998-2018](https://repositorio.pucp.edu.pe/index/handle/123456789/177190). Tesis, PUCP.

[↑ Volver al índice](#índice)

### Documentación técnica

Todas de `docs.databricks.com/aws/en/`:

- [Databricks Free Edition](https://docs.databricks.com/aws/en/getting-started/free-edition): alcance de la edición y mención de Genie.
- [Free Edition limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations): cómputo serverless, tamaño del SQL warehouse, cuota diaria, salida a internet restringida, límite de tareas de job.
- [CREATE VOLUME](https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-ddl-create-volume): sintaxis y permisos para crear un Volume gestionado.
- [read_files](https://docs.databricks.com/aws/en/sql/language-manual/functions/read_files): lectura de archivos del Volume y columna `_metadata`.
- [Exportar e importar notebooks](https://docs.databricks.com/aws/en/notebooks/notebook-export-import): formato de un notebook guardado como archivo fuente.

[↑ Volver al índice](#índice)
