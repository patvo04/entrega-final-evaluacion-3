# Seguimiento de la retroalimentación del backend

La evaluación anterior registró 84,25/100 y nota 6,1. La revisión corresponde a la versión evaluada «Entrega 3».

| Observación | Cambio en esta entrega | Evidencia |
|---|---|---|
| C2 · UML editable | Diagramas de componentes y de secuencia del reembolso en fuentes PlantUML. | `arquitectura/componentes.puml`, `arquitectura/reembolso.puml`. |
| C5 · Higiene y arranque | ZIP revisado sin archivos de ejecución, bases ni claves. Vault y los certificados se generan al iniciar. | Arranque con procesos reales desde copia descomprimida en RUN14 y RUN15. Procedimiento independiente de Compose en el README. |
| C7.1 · Caracterización cuantitativa | Tres ejecuciones de 120 lecturas TLS, con 1, 5 y 10 solicitudes concurrentes. Catálogo de 24 productos y agregación del panel. | `evidencias/carga-u33-final-c1.json`, `evidencias/carga-u33-final-c5.json`, `evidencias/carga-u33-final-c10.json`. |
| Acciones prioritarias · ADR | Se documentan el porqué de REST/GraphQL, la recuperación del reembolso y el arranque local. | `arquitectura/decisiones.md`. |
| C8 · Caso original y reembolso | Una persona compra una prenda de EME Studios y pide revertir el pago de prueba desde Mis pedidos. El monto viene del pago confirmado. Si vuelve a pedir el reembolso o se pierde la respuesta, se recupera la misma operación. | P14 en `MATRIZ.csv`. Capturas, correlaciones, pedido y reembolso persistidos en RUN14 y RUN15. |

Las ejecuciones automatizadas utilizaron el supervisor local con Vault, HTTPS y los servicios del proyecto. Una comprobación posterior en Windows mostró el arranque con Docker Compose y la respuesta de salud del Gateway.
