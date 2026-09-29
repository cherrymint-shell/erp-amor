# Sistema de interfaz y cortes de publicación

## Responsabilidades de estilos

- `static/css/style.css`: identidad EFINTEL, variables, tipografía, normalización y fundamentos.
- `static/css/workspace.css`: navegación lateral, cabecera, contenido, pie y adaptación del espacio de trabajo.
- `static/css/design-system.css`: componentes compartidos y clases de compatibilidad durante la migración.

No se admiten atributos `style=`, bloques `<style>` ni reglas visuales nuevas dentro de plantillas. La comprobación se ejecuta en `expenses.test_visual`.

## Contratos de componentes

- **Encabezado:** título único, descripción breve, ruta y una zona de acciones con la principal primero.
- **Filtros:** parámetros GET validados, acción aplicar, acción limpiar y paginación que conserva la consulta.
- **Métricas:** nombre, valor y contexto; los importes usan tipografía monoespaciada.
- **Tabla:** encabezados explícitos, importes alineados, contenedor con desplazamiento propio y estado vacío.
- **Formulario:** etiqueta, ayuda, indicador obligatorio, error junto al campo, resumen de errores y bloqueo de doble envío.
- **Estado:** carga, vacío inicial, sin resultados, éxito, advertencia, error y desconexión con texto e icono.
- **Diálogo:** título accesible, foco inicial, cierre por teclado y devolución del foco al elemento que lo abrió.
- **Línea temporal:** actor, fecha, transición, estado anterior/nuevo y motivo cuando corresponda.

## Arquetipos

1. Listado: encabezado, métricas opcionales, vistas guardadas, filtros, tabla/lista, paginación y acciones contextuales.
2. Detalle: identidad y estado, métricas, información agrupada, documentos, acciones válidas y línea temporal.
3. Formulario: contexto, resumen de errores, secciones temáticas y acciones al final.
4. Dashboard: inicio según rol, pendientes, métricas y visualizaciones con el mismo alcance de permisos.
5. Centro de revisión: resumen por resultado, errores accionables, confirmación y trazabilidad del proceso.

## Validación sin navegador automático

La suite renderiza plantillas por rol y revisa accesibilidad estática. La revisión visual manual usa `docs/VISUAL_QA_CHECKLIST.md` en 1440, 768 y 390 píxeles. Ningún comando de prueba inicia navegadores.

La línea base de rendimiento se obtiene con datos estables y el mismo usuario:

```bash
python manage.py measure_erp --username USUARIO --repeat 5
```

El resultado registra la mediana de duración y consultas para dashboard, gastos y proyectos. Debe conservarse junto con la evidencia de cada corte antes de publicar.

## Orden de retiro de compatibilidad

Las clases temporales se retiran solamente cuando el listado, formulario y detalle del módulo usan componentes compartidos y superan la suite completa. El orden es Finanzas y Proyectos, Compras, Remuneraciones, Talento y Administración.
