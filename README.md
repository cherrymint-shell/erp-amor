# EFINTEL ERP

ERP interno para gastos, proyectos, rendiciones, compras, remuneraciones, talento y administración. La aplicación usa Django, HTMX y Alpine.js, con PostgreSQL como base de datos operativa, Redis para Channels y Celery, y un servicio tributario interno para cálculos.

## Servicios

| Servicio | Responsabilidad |
|---|---|
| `web` | Django ASGI, HTML/HTMX, API y WebSockets |
| `celery` | exportaciones y trabajos en segundo plano |
| `redis` | broker de Celery, eventos de Channels y caché |
| `tax-api` | cálculos tributarios internos; no representa una consulta oficial al SII |
| PostgreSQL | datos transaccionales y auditoría |

En desarrollo puede usarse SQLite para comprobaciones rápidas aisladas. Las pruebas de integración y producción usan PostgreSQL.

## Inicio local con Docker

1. Copia `.env.example` a `.env` y completa los valores locales.
2. Inicia el entorno:

```bash
docker compose -f docker-compose.local.yml up --build
```

3. Aplica el esquema y crea los roles:

```bash
docker compose -f docker-compose.local.yml exec web python manage.py migrate
docker compose -f docker-compose.local.yml exec web python manage.py setup_roles
docker compose -f docker-compose.local.yml exec web python manage.py sync_work_notifications
```

La aplicación queda disponible en `http://localhost:8000` y el servicio tributario interno en `http://localhost:8001`.

También puede usarse `./start.sh`. El script detecta tanto `docker compose` como el comando clásico `docker-compose`, lo que evita el error de la opción `-f` en instalaciones antiguas de Docker Desktop para macOS. No abre el navegador salvo que se ejecute con `OPEN_BROWSER=1 ./start.sh`.

El entorno QA aislado se inicia con `docker compose -f docker-compose.qa.yml up --build`. Usa PostgreSQL y Redis efímeros, escucha solo en `127.0.0.1:8010` y tiene una comprobación de salud alineada con ese puerto.

## Configuración esencial

| Variable | Uso |
|---|---|
| `SECRET_KEY` | firma criptográfica de Django |
| `DEBUG` | solo debe estar activo en desarrollo |
| `DATABASE_URL` | conexión PostgreSQL de la aplicación |
| `DIRECT_URL` | conexión directa opcional para migraciones |
| `REDIS_URL` | Redis de Celery y Channels |
| `ALLOWED_HOSTS` | hosts aceptados |
| `CSRF_TRUSTED_ORIGINS` | orígenes HTTPS permitidos |
| `EMAIL_BACKEND` | backend de correo; las alertas iniciales son internas |
| `USE_S3` | activa almacenamiento compatible con S3 |

Redis se ejecuta con AOF, límite de memoria y política `noeviction`. Esta política evita eliminar silenciosamente mensajes de Celery o Channels cuando se alcanza el límite.

## Protección de la implementación

Las imágenes Docker de producción compilan los módulos propios a bytecode
durante la construcción. La imagen final no contiene las fuentes Python
legibles de `config`, `expenses`, `payroll`, `procurement`, `talent` ni del
servicio `tax-api`.

Esto eleva el costo de extraer o reutilizar la lógica desde una imagen
distribuida, pero el bytecode puede ser objeto de ingeniería inversa. No
reemplaza controles contractuales ni puede evitar por completo una réplica de
software entregado a un tercero. Mantén el repositorio y el registro de
imágenes privados, y no incluyas secretos en las imágenes: entrégalos solo
como variables de entorno en despliegue.

## Módulos y rutas principales

| Ruta | Función |
|---|---|
| `/` | dashboard financiero |
| `/gastos/` | gastos, filtros, importación y exportación |
| `/proyectos/` | presupuestos, fases, gastos y saldos |
| `/rendiciones/` | ciclo de rendiciones |
| `/compras/` | requisiciones, órdenes, recepciones y conciliación |
| `/remuneraciones/` | colaboradores, liquidaciones y centralización |
| `/talento/` | especialistas y evaluaciones |
| `/pendientes/` | bandeja personal de tareas y alertas |
| `/gestion/` | catálogos, usuarios y administración |

Los menús, vistas, API y WebSockets aplican reglas comunes de acceso. Los eventos WebSocket solo notifican que hubo un cambio; el navegador vuelve a consultar los datos mediante una vista autenticada.

## Importación de gastos

La importación valida el archivo completo antes de guardar. El usuario que carga el archivo queda como responsable. Los proveedores válidos que no existan y los tipos tributarios reconocibles se crean o normalizan como pendientes de revisión. Los errores indican la fila y no dejan registros parciales.

Cada gasto conserva la huella del archivo y la fila de origen. Esto permite distinguir duplicados reales de movimientos parecidos y evita volver a procesar accidentalmente el mismo archivo.

## Bandeja de pendientes

Las notificaciones se generan y resuelven en la misma transacción que el proceso relacionado. Incluyen módulo, prioridad, estado, vencimiento y enlace accionable. Para reconstruirlas de forma idempotente después de una migración:

```bash
python manage.py sync_work_notifications
```

## Pruebas y controles

La suite principal se ejecuta con:

```bash
python manage.py test expenses procurement payroll talent --settings=config.test_settings --noinput
python manage.py makemigrations --check --dry-run --settings=config.test_settings
python manage.py check --deploy
```

CI levanta PostgreSQL y Redis, comprueba migraciones, ejecuta las pruebas y construye la imagen Docker. Antes de publicar se debe respaldar PostgreSQL, restaurar ese respaldo en un entorno separado, aplicar migraciones y comprobar la salud de `web`, `celery`, `redis` y `tax-api`.

## Criterios de operación

- Los registros financieros se archivan; no se borran junto con su historial.
- Las transiciones de estado son transaccionales e idempotentes.
- Los filtros viven en la URL y se conservan al paginar o regresar desde un detalle.
- Las cifras de presupuesto y saldo provienen de un servicio compartido.
- Una respuesta tributaria identifica si proviene del servicio interno, de un cálculo local o si no hay información.
- Las reglas contables, tributarias y laborales no deben cambiar sin definición y pruebas específicas.

La arquitectura detallada está en [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), el despliegue en [`docs/DEPLOYMENT_GUIDE.md`](docs/DEPLOYMENT_GUIDE.md), la operación funcional en [`docs/MANUAL_USUARIO.md`](docs/MANUAL_USUARIO.md) y la revisión manual de interfaz en [`docs/VISUAL_QA_CHECKLIST.md`](docs/VISUAL_QA_CHECKLIST.md).
