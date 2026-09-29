# Lista de revisión visual del ERP EFINTEL

Esta revisión se realiza manualmente. Las pruebas automáticas no abren un navegador.

## Preparación

- Usar datos de prueba y comprobar un usuario por cada rol autorizado.
- Revisar cada pantalla en 1440, 768 y 390 píxeles.
- Probar los estados con datos, sin datos, sin resultados, con errores y durante el procesamiento.
- Confirmar que la URL conserva filtros y página al volver desde un detalle.

## Estructura y navegación

- El menú lateral muestra solo los módulos permitidos y destaca la sección activa.
- El menú móvil abre, cierra con Escape y devuelve el foco al botón que lo abrió.
- Título, descripción, ruta y acción principal aparecen una sola vez.
- El contenido no provoca desplazamiento horizontal de toda la página.
- Las tablas anchas se desplazan dentro de su propio contenedor y mantienen encabezados legibles.

## Formularios y acciones

- Cada control tiene una etiqueta comprensible y los obligatorios muestran `*`.
- Tab y Mayús+Tab siguen un orden lógico; el foco siempre es visible.
- Los errores aparecen junto al campo y en el resumen inicial con enlaces al control.
- Los valores ingresados se conservan tras una validación fallida.
- Un envío POST muestra “Procesando…” y no acepta un segundo envío.
- Aplicar y limpiar filtros conserva una conducta consistente entre módulos.

## Estados, documentos y accesibilidad

- Carga, vacío, búsqueda sin resultados, éxito, advertencia y error se distinguen con texto e icono.
- Los estados siguen siendo comprensibles sin depender del color.
- Las imágenes tienen texto alternativo y los botones de icono tienen nombre accesible.
- El visor de documentos recibe el foco, cierra con teclado y devuelve el foco al elemento de origen.
- Con movimiento reducido activado no se ejecutan animaciones ni transiciones.
- El contraste de texto, controles, foco y estados cumple WCAG 2.2 AA.

## Pantallas mínimas por etapa

1. Fundamentos: inicio de sesión, layout, navegación, mensajes, paginación, formulario y diálogo.
2. Núcleo financiero: dashboard, gastos, importación, rendiciones, proyectos, cuentas por pagar y F29.
3. Operaciones: catálogo, requisiciones, órdenes, recepciones, conciliación y remuneraciones.
4. Talento y administración: especialistas, evaluaciones, diccionario y pantallas de gestión.

Registrar por pantalla el tamaño revisado, rol, resultado, incidencia y evidencia. La etapa se acepta cuando no quedan fallos de navegación por teclado, desbordamiento global, pérdida de filtros ni acciones duplicadas.
