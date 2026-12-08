# Decisiones de arquitectura

## ADR-01 · Gateway HTTP y consultas GraphQL

**Contexto.** El caso de la tienda combina catálogo público, perfil y compras privadas. El navegador necesita mostrar el historial junto al perfil y la categoría del producto.

**Decisión.** Se conservan las operaciones de escritura en REST y la agregación de lectura en GraphQL. Auth valida identidad y consulta Vault. Los servicios privados reciben identidad del Gateway y comprueban el alcance del secreto. GraphQL consulta el perfil y los pedidos del mismo usuario y completa categorías por lote. Ante un fallo de Inventory se presenta el historial guardado con una advertencia. Se limitan profundidad, alias y tokens.

**Alternativas evaluadas.** El frontend podía cargar cada campo desde varias rutas públicas, con más llamadas y mayor acoplamiento de la pantalla, o un único REST a medida para el panel, con contrato fijo. El Gateway GraphQL añade el costo de proteger y medir la agregación.

**Verificación.** Los controles de permisos y límites constan en test_security, y los de degradación en test_recovery. El informe de carga separa la latencia por ruta. La solución opera con un cliente web y sin consumo analítico ni streaming identificado. Para incorporar gRPC o analítica debe existir un requisito de Unidad 2 o una ampliación aprobada y un consumidor definido.

## ADR-02 · Reembolso completo simulado y persistente

**Contexto.** En el caso de EME Studios, una persona compra una prenda y solicita revertir el pago tras confirmarlo. Puede perder la respuesta y pulsar otra vez, mientras el servicio de pedidos queda temporalmente indisponible.

**Decisión.** Solo el titular de un pedido pagado con un pago confirmado puede pedir su reembolso completo. El importe se toma del servidor. Un registro único por pedido y pago representa el efecto monetario simulado. Tras guardarlo, Payments solicita a Orders marcar el pedido como reembolsado. La actualización de Orders tolera repetición y un proceso de recuperación confirma operaciones pendientes. El frontend refleja el estado que devuelve GraphQL. El flujo no altera stock porque el reembolso no acredita devolución física de mercancía.

**Alternativas evaluadas.** Un reembolso por cada solicitud permite duplicados. Una transacción compartida entre Orders y Payments acoplaría las bases de ambos dominios. Una cola externa añade infraestructura y no se necesita para este volumen de demostración.

**Consecuencias.** Existe una ventana de consistencia eventual entre el registro monetario y el estado de Orders. Está limitada al entorno de prueba. Una integración bancaria real requeriría confirmar la idempotencia con el proveedor y reconciliar sus operaciones. Las pruebas cubren rechazo, concurrencia, fallo de confirmación, persistencia y actualización visible.

## ADR-03 · Arranque y artefactos locales

El ZIP contiene fuentes, contratos, y evidencias depuradas. Los certificados, la configuración de Vault y las bases SQLite se generan durante el arranque. El supervisor permite comprobar el backend con procesos reales en Linux o Windows y Compose replica los límites de servicio por contenedor. Las pruebas de supervisor comprueban TLS con el certificado recién generado. La reproducción de Compose requiere Docker Desktop o Docker Engine con Compose y acceso a las imágenes del Dockerfile.
