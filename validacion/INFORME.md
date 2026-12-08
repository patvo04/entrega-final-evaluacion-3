# Integración y validación de Eme Studios

La sección final describe la versión entregada Entrega 3. Las secciones anteriores conservan los resultados históricos de eme-u3.1 y eme-u3.2.

## Alcance y línea base

La tienda vende prendas ficticias. La versión inicial ya contenía las pantallas, servicios, contratos y pruebas del caso. El catálogo inicial tenía cuatro productos. Existía manejo para una respuesta HTTP o GraphQL fallida en Mis pedidos, pero la consulta principal no capturaba una desconexión ni tenía un plazo de espera explícito. La versión candidata `eme-u3.1` incorpora una migración de catálogo que registra su revisión en SQLite, 16 imágenes WebP generadas, manejo de carga y reintento del panel y pruebas con captura y comprobación de persistencia. El código no cambia el contrato HTTP ni el esquema GraphQL.

### Arquitectura

```mermaid
flowchart TD
    UI["Tienda responsiva"] --> GW["API Gateway HTTPS"]
    GW --> AU["Auth Service"]
    AU --> V["Vault"]
    GW --> G["GraphQL Gateway"]
    GW --> I["Inventory"]
    GW --> O["Orders"]
    GW --> P["Payments"]
    GW --> C["Clients"]
    G --> I & O & C
    P --> O
    O --> I
    I & O & C & P --> DB["SQLite por servicio"]
```

Los servicios propios, SQLite y Vault son componentes reales de la demo local. Payments utiliza un doble local para aprobar pagos ficticios, sin comunicación con una pasarela externa. Las pruebas de recuperación sustituyen explícitamente algunas llamadas internas para simular pérdida de respuesta. Carrito y favoritos guardan su selección en el navegador, mientras precios, stock, pedidos y pagos se comprueban en el servidor. Analítica y gRPC no aparecen en la línea base entregada. Se propone mantener HTTP/GraphQL para las consultas y cambios transaccionales, sin un consumidor analítico ni un flujo de streaming identificado.

## Protocolo

La matriz de trazabilidad registra los procedimientos y sus criterios. Las ejecuciones se documentan con datos ficticios, versiones identificadas, capturas y correlaciones entre la interfaz, el Gateway, los servicios y SQLite.

### Bitácora e incidencias

| Incremento | Cambio | Comprobación |
|---|---|---|
| I01 | Migración de catálogo e imágenes, con aplicación única en bases nuevas y existentes. | Pruebas de migración, paginación y de carga de imágenes. |
| I02 | Estado de carga, error recuperable y reintento de Mis pedidos. Plazo de espera de 15 segundos en llamadas de la interfaz. | Prueba del panel con solicitud interrumpida y recuperación. |
| I03 | Captura de correlaciones, recarga del panel y verificación de pedido y pago en SQLite. | Suite de navegador en escritorio y móvil emulado. |

INC01. RUN00 detectó un fallo de regresión en la aserción que esperaba cuatro productos y un bloqueo de navegador. Se actualizó la aserción para comprobar los 20 productos, las 16 rutas nuevas y la ausencia de duplicados al reinicializar. Chromium del sistema solo tenía el lanzador y faltaba su ejecutable. Las pruebas admiten Chromium de Playwright o Edge.

## Criterio de consolidación

Los casos parametrizados de pytest cuentan como casos distintos. Las repeticiones se registran aparte. La aprobación consolidada exige que el caso pase en todas las repeticiones. Los indicadores se calculan sobre el plan de la matriz.

- Cobertura del diseño: requisitos con criterios y pruebas / requisitos en alcance.
- Ejecución del plan: casos planificados con resultado aprobado o fallido / casos planificados.
- Aprobación observada: casos aprobados / casos ejecutados.
- Logro demostrado: requisitos con evidencia suficiente para todos sus criterios / requisitos en alcance.

La suite verifica datos ficticios en un entorno local y simula el pago. La emulación verifica dimensiones y comportamiento de navegador. Los resultados no respaldan cobro externo, disponibilidad de producción ni carga masiva.

### Correcciones observadas durante las ejecuciones

- **INC02, confirmación de compra.** RUN01 mostró que la prueba de escritorio esperaba el texto «Confirmar y pagar (prueba)», pero la interfaz presentaba «Confirmar y pagar». Se añadió la indicación de prueba visible en el botón para que el usuario reconozca el carácter simulado antes de confirmar. RUN02 y RUN03 volvieron a comprobar compra y recarga en escritorio y móvil.
- **INC03, retiro de producto en pruebas.** RUN02 y RUN03 editaron el artículo, pero la automatización no alcanzó el botón de retiro cuando el nuevo catálogo hizo que quedara en la segunda página. Los registros mostraron que la edición HTTP sí terminó. Se cambió el protocolo para esperar que cargue el listado y navegar con «Siguiente» desde la interfaz. Se añadió una consulta de SQLite para verificar precio y disponibilidad después de la respuesta de retiro.

## Resultados de la versión candidata

El 8 de diciembre de 2026, RUN04 y RUN05 se ejecutaron con Python 3.12, Vault 1.20.4 y Chromium 158 sin interfaz gráfica, sobre Linux, con bases SQLite nuevas para cada invocación. La validación fue automatizada durante la revisión del proyecto. Cada ejecución obtuvo **57 aprobadas, 0 fallidas, 0 bloqueadas y 0 no ejecutadas** en pytest. Son 57 casos distintos y 114 resultados en dos repeticiones. No se observó intermitencia entre esas dos ejecuciones. Los resultados anteriores se conservan separados. El despliegue Compose queda pendiente de verificar en el equipo de entrega.

La matriz de aceptación incluye pasos manuales adicionales. Sus 13 protocolos registran 4 aprobados completos, 8 parciales con cobertura automatizada y 1 sin ejecución. Para los indicadores, un protocolo parcial cuenta como pendiente de completar. No se observó fallo de un protocolo completo en la versión candidata.

| Indicador del plan de aceptación | Cálculo | Resultado |
|---|---:|---:|
| Cobertura del diseño | 7 / 7 | 100 % |
| Ejecución del plan completo | 4 / 13 | 30,8 % |
| Aprobación observada sobre protocolos completos | 4 / 4 | 100 % |
| Logro demostrado | 2 / 7 | 28,6 % |

R02 queda demostrado para compra y pago ficticio, persistencia, stock insuficiente e idempotencia en el entorno evaluado. R05 queda demostrado para edición y retiro con comprobación de SQLite y denegación a cliente. R01, R03, R04, R06 y R07 conservan comprobaciones parciales y tareas registradas en la matriz. INC03 se volvió a validar en RUN04 y RUN05 y la regresión de la suite pasó en ambas.

## Actualización eme-u3.2

Se añadieron cuatro productos mediante una segunda revisión de catálogo. La migración desde una base con 20 productos dejó 24, conservó el stock previamente modificado y no duplicó productos al repetirse. Las evidencias RUN00–RUN05 corresponden a la versión anterior.

En RUN06 pasaron los 57 casos automatizados. Chromium mostró 12 productos en cada una de las dos páginas, sin repetidos entre páginas, con las cuatro imágenes nuevas cargadas en escritorio (1366 px) y móvil emulado (390 px). Véanse `evidencias/RUN06/resumen.txt` y las capturas `catalogo-pagina-2-*.png`.


## Entrega 3

Se conservan 24 prendas activas en una base inicial, con dos páginas de doce. Se añadió reembolso completo de prueba para el titular del pedido y se mantuvieron los servicios y contratos anteriores. La base de datos del servicio Payments conserva un único reembolso por pedido y por pago. Orders confirma el estado y GraphQL lo refleja en Mis pedidos incluso después de recargar.

### Registro de cambios y correcciones

| Incidencia | Observación | Cambio y verificación |
|---|---|---|
| INC04 · Evidencia del reembolso | RUN07 llegó al reembolso, pero la lectura del cuerpo desde el navegador perdió la respuesta al navegar. El control de otro usuario esperaba un estado distinto del contrato previo. | Se conservan estado HTTP y correlación y se obtienen importe e ID desde SQLite. Se verifica 403 para pedido ajeno. RUN08, RUN14 y RUN15. |
| INC05 · Selectores de navegación | RUN09 encontró dos enlaces que coincidían con el selector amplio de Mis pedidos. | El protocolo de navegador ahora usa el nombre exacto del enlace. Revisión en RUN14 y RUN15. |
| INC06 · GraphQL ante demora real | RUN12 alcanzó el plazo del Gateway antes de que GraphQL pudiera degradar el enriquecimiento del inventario. | El enriquecimiento utiliza un plazo interno de 3 s, por debajo del de 8 s del Gateway. RUN14 y RUN15 suspenden Inventory y verifican advertencia, pedido visible y recuperación. |

### Validación funcional y reproducibilidad

RUN14 y RUN15 ejecutaron el código desde un ZIP extraído en una carpeta limpia. Cada corrida arrancó Vault, Gateway, Auth, GraphQL y los cuatro servicios privados con TLS, certificados recién generados y bases independientes. Python 3.12 y Chromium 158, sin interfaz gráfica. Las comprobaciones de navegación crítica usan 1366 × 900 y 390 × 844. Las fichas JSON registran hora con zona, versión del navegador, dimensiones e identificadores de operación cuando corresponden. Ejecutor de estas corridas: agente de validación automatizada.

Se registraron **65 casos aprobados**, **0 fallidos**, **0 bloqueados** y **0 no ejecutados** por corrida, para **130 resultados** de 65 casos distintos. La matriz incluye 14 protocolos de aceptación y 8 requisitos. Cobertura del diseño: 8/8. Ejecución y aprobación en este plan automatizado: 14/14. Logro demostrado en el entorno evaluado: 8/8. Los controles de Compose y defensa son independientes de esos cocientes.

El ZIP se verificó estructuralmente y el arranque se ejecutó mediante el supervisor local. Compose se inspeccionó estáticamente. Una comprobación posterior en Windows mostró los servicios saludables y el Gateway operativo en Docker Compose. La pasarela es una simulación local. La emulación móvil cubre navegador y viewport. El informe de la Unidad 2 documenta la elección de REST con TLS y GraphQL para el alcance del proyecto.

### Caracterización cuantitativa

Protocolo: 120 solicitudes por muestra (60 catálogo y 60 panel GraphQL), TLS verificado, base ficticia de 24 productos, dos cuentas iniciales y un pedido, en niveles de concurrencia 1, 5 y 10. Antes de medir se fijaron p95 ≤ 2.000 ms, al menos 5 solicitudes/s y cero errores como umbrales de una demostración local. La mediana y el p95 describen la latencia de las solicitudes, mientras el rendimiento cuenta respuestas por segundo de la muestra.

| Concurrencia | Solicitudes | p50 (ms) | p95 (ms) | Solicitudes/s | Errores | RSS pico (MiB) |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 120 | 17.86 | 25.72 | 60.33 | 0 | 531.21 |
| 5 | 120 | 32.45 | 61.71 | 135.73 | 0 | 542.0 |
| 10 | 120 | 50.89 | 122.22 | 162.85 | 0 | 555.98 |

Los tres escenarios alcanzaron los umbrales. Las mediciones corresponden a lecturas con datos ficticios, una muestra por nivel y recursos compartidos. La tabla no mide los tiempos de compra ni de reembolso. Los JSON de carga incluyen tiempos y errores por ruta.
