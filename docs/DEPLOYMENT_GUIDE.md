# Guía Operativa y Manual de Despliegue en Portainer / Docker Compose - EFINTEL ERP

Esta guía describe el procedimiento oficial para el despliegue, configuración de red, gestión de secretos, monitoreo y mantenimiento del ERP EFINTEL en entornos de producción utilizando **Portainer** y **Docker Compose**.

---

## 1. Arquitectura de Despliegue en Producción

El ERP EFINTEL está diseñado siguiendo una arquitectura de microservicios contenerizados y servicios en la nube administrados:

```
[ Internet / Clientes ]
           |
     (HTTPS / WSS)
           v
+-------------------------------------------------------------------------+
| HOST DOCKER (Red Externa: controlmc_proxy)                             |
|                                                                         |
|  +-------------------------------------------------------------------+  |
|  |                     Traefik Edge Reverse Proxy                    |  |
|  |             (Terminación TLS 1.3 Let's Encrypt / ACME)            |  |
|  +-------------------------------------------------------------------+  |
|                                  |                                      |
|                                  v                                      |
|  +-------------------------------------------------------------------+  |
|  | Red Interna Aislada (internal)                                    |  |
|  |                                                                   |  |
|  |   +---------------------+   +---------------------+               |  |
|  |   |     erp-web         |   |     erp-celery      |               |  |
|  |   | Gunicorn + Uvicorn  |<->| Worker Asíncrono    |               |  |
|  |   | (Django 6.1 Core)   |   | (2 Concurrency)     |               |  |
|  |   +---------------------+   +---------------------+               |  |
|  |              |                         |                          |  |
|  |              +------------+------------+                          |  |
|  |                           |                                       |  |
|  |                           v                                       |  |
|  |   +-----------------------------------------------+               |  |
|  |   |                   erp-redis                   |               |  |
|  |   |      (Redis 7 Alpine: Broker, WS & Cache)     |               |  |
|  |   +-----------------------------------------------+               |  |
|  |                           ^                                       |  |
|  |                           |                                       |  |
|  |   +-----------------------------------------------+               |  |
|  |   |                    tax-api                    |               |  |
|  |   |   (FastAPI Servicio Tributario Interno :8000) |               |  |
|  |   +-----------------------------------------------+               |  |
|  +-------------------------------------------------------------------+  |
+-------------------------------------------------------------------------+
           |                                       |
           v                                       v
+------------------------------------+              +-----------------------+
| Supabase PostgreSQL                |              | Supabase S3 Storage   |
| - Transaction Pooler (:6543)       |              | (Evidencias Digitales)|
| - Direct DDL/Migrate (:5432)       |              |                       |
+------------------------------------+              +-----------------------+
```

---

## 2. Requisitos Previos del Servidor Host

Antes de desplegar el stack, asegúrese de que el servidor cumpla con los siguientes requisitos:

- **Sistema Operativo**: Ubuntu Server 22.04 LTS o Debian 12 (x86_64).
- **Docker Engine**: Versión 24.0.0 o superior.
- **Portainer**: Portainer CE o Business Edition v2.19+.
- **Red Externa**: Red Docker puente `controlmc_proxy` preexistente:
  ```bash
  docker network create controlmc_proxy
  ```
- **Nombre de Dominio (FQDN)**: Registro DNS tipo `A` que apunte la IP pública del servidor al subdominio del ERP (ej. `erp.efintel.cl`).
- **Recursos Mínimos Recomendados**:
  - CPU: 2 vCPU o superior.
  - Memoria RAM: 4 GB o superior.
  - Almacenamiento: 40 GB SSD con soporte para volúmenes Docker.

Redis requiere `vm.overcommit_memory=1` en el host para que la persistencia AOF y las operaciones internas sigan funcionando bajo presión de memoria. Configure este valor en `/etc/sysctl.conf`, aplíquelo durante la preparación del servidor y verifíquelo antes de publicar. El contenedor usa `noeviction` porque eliminar claves de forma automática puede descartar mensajes de Celery o eventos de Channels.

---

## 3. Especificación del Stack (`docker-compose.yml`)

El archivo oficial `docker-compose.yml` para producción define 4 servicios contenerizados con aislamiento de red y límites de memoria estrictos:

```yaml
version: '3.8'

services:
  web:
    build:
      context: .
      dockerfile: Dockerfile
    image: efintel/erp-web:latest
    restart: unless-stopped
    env_file: .env
    environment:
      REDIS_URL: redis://redis:6379/0
      CSRF_TRUSTED_ORIGINS: https://${APP_DOMAIN}
    volumes:
      - erp_media:/app/media
      - erp_static:/app/staticfiles
    networks:
      - controlmc_proxy
      - internal
    labels:
      - "controlmc.public=true"
      - "traefik.enable=true"
      - "traefik.docker.network=controlmc_proxy"
      - "traefik.http.routers.${ROUTER_NAME}.rule=Host(`${APP_DOMAIN}`)"
      - "traefik.http.routers.${ROUTER_NAME}.entrypoints=websecure"
      - "traefik.http.routers.${ROUTER_NAME}.tls=true"
      - "traefik.http.routers.${ROUTER_NAME}.tls.certresolver=le"
      - "traefik.http.services.${ROUTER_NAME}.loadbalancer.server.port=8000"
    depends_on:
      redis:
        condition: service_healthy
    mem_limit: 1g

  redis:
    image: redis:7-alpine
    restart: unless-stopped
    command: ["redis-server", "--appendonly", "yes", "--appendfsync", "everysec", "--maxmemory", "384mb", "--maxmemory-policy", "noeviction"]
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 10s
      timeout: 5s
      retries: 5
    volumes:
      - erp_redis_data:/data
    networks:
      - internal
    mem_limit: 512m

  celery:
    build:
      context: .
      dockerfile: Dockerfile
    image: efintel/erp-celery:latest
    command: celery -A config worker -l info --concurrency=2
    restart: unless-stopped
    env_file: .env
    environment:
      REDIS_URL: redis://redis:6379/0
    volumes:
      - erp_media:/app/media
    networks:
      - internal
    depends_on:
      redis:
        condition: service_healthy
    mem_limit: 512m

  tax-api:
    build:
      context: ./tax_api
      dockerfile: Dockerfile
    image: efintel/erp-tax-api:latest
    restart: unless-stopped
    networks:
      - internal
    mem_limit: 256m

networks:
  controlmc_proxy:
    external: true
  internal:
    driver: bridge

volumes:
  erp_media:
    driver: local
  erp_static:
    driver: local
  erp_redis_data:
    driver: local
```

---

## 4. Referencia de Variables de Entorno (`.env.production`)

El archivo `.env` controla el comportamiento de seguridad, conexión a bases de datos y almacenamiento cloud.

| Variable | Tipo | Obligatorio | Descripción y Ejemplo |
|---|---|---|---|---|
| `DEBUG` | Booleano | Sí | **Debe ser `False` en producción** para activar las protecciones de seguridad. |
| `SECRET_KEY` | String | Sí | Llave criptográfica para firmas de sesión y CSRF (mínimo 50 caracteres aleatorios). |
| `APP_DOMAIN` | String | Sí | Dominio público FQDN (ej. `erp.efintel.cl`). |
| `ROUTER_NAME` | String | Sí | Identificador único del router en Traefik (ej. `erp-efintel`). |
| `ALLOWED_HOSTS` | Lista | Sí | Dominios permitidos separados por coma (ej. `erp.efintel.cl,localhost`). |
| `CSRF_TRUSTED_ORIGINS`| Lista | Sí | Orígenes confiables para validación CSRF (ej. `https://erp.efintel.cl`). |
| `DATABASE_URL` | String | Sí | URI del Transaction Mode Pooler de Supabase PostgreSQL (puerto 6543): `postgresql://postgres.<project_ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres?pgbouncer=true`. Diseñado para alta concurrencia multiplexando sobre el pool. |
| `DIRECT_URL` | String | Sí | URI de Conexión Directa en Session Mode a Supabase PostgreSQL (puerto 5432): `postgresql://postgres.<project_ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`. Usada exclusivamente para migraciones (`migrate`) y operaciones DDL de esquema. |
| `CONN_MAX_AGE` | Entero | No | Duración de conexiones persistentes en Django. **Debe ser `0`** al conectar a PgBouncer en Transaction Mode (puerto 6543) para liberar sockets al pool inmediatamente tras cada solicitud HTTP. |
| `DB_CONNECT_TIMEOUT` | Entero | No | Segundos máximos para establecer conexión con PostgreSQL. El valor predeterminado es `5`, evitando que migraciones y comprobaciones de salud queden bloqueadas indefinidamente. |
| `REDIS_URL` | String | Sí | URI interna del contenedor Redis: `redis://redis:6379/0`. |
| `USE_S3` | Booleano | Sí | `True` para delegar archivos a Supabase S3 / AWS S3 (`False` para almacenamiento local). |
| `AWS_ACCESS_KEY_ID` | String | Si `USE_S3=True`| ID de clave de acceso a Supabase Storage / S3. |
| `AWS_SECRET_ACCESS_KEY`| String | Si `USE_S3=True`| Clave secreta de acceso a Supabase Storage / S3. |
| `AWS_STORAGE_BUCKET_NAME`| String | Si `USE_S3=True`| Nombre del bucket (ej. `efintel-erp-evidences`). |
| `AWS_S3_ENDPOINT_URL` | String | Si `USE_S3=True`| Endpoint S3 de Supabase: `https://<ref>.supabase.co/storage/v1/s3`. |
| `AWS_S3_REGION_NAME` | String | No | Región del bucket (ej. `sa-east-1` o `us-east-1`). |
| `SECURE_SSL_REDIRECT` | Booleano | No | Redirección HTTPS automática forzada en Django (default: `True`). |
| `SESSION_COOKIE_SECURE`| Booleano| No | Transmisión de cookies de sesión únicamente vía HTTPS (default: `True`). |
| `CSRF_COOKIE_SECURE` | Booleano | No | Transmisión de cookies CSRF únicamente vía HTTPS (default: `True`). |
| `SECURE_HSTS_SECONDS` | Entero | No | Duración de cabecera HSTS en segundos (default: `31536000` = 1 año). |
| `AXES_ENABLED` | Booleano | No | Habilitación de protección anti-fuerza bruta (default: `True`). |

### Ejemplo de Archivo `.env.production`
```ini
# Core Django
DEBUG=False
SECRET_KEY=c3VwZXItc2VjcmV0LWtleS1lZmludGVsLTIwMjYtcHJvZHVjdGlvbi1lcnA=
APP_DOMAIN=erp.efintel.cl
ROUTER_NAME=erp-efintel
ALLOWED_HOSTS=erp.efintel.cl
CSRF_TRUSTED_ORIGINS=https://erp.efintel.cl

# Base de Datos Relacional: Transaction Pooler (puerto 6543) para Runtime Web y Celery
DATABASE_URL=postgresql://postgres.yourproject:YourStrongPassword123@aws-0-sa-east-1.pooler.supabase.com:6543/postgres?pgbouncer=true

# Conexión Directa en Session Mode (puerto 5432) para Migraciones y Operaciones DDL
DIRECT_URL=postgresql://postgres.yourproject:YourStrongPassword123@aws-0-sa-east-1.pooler.supabase.com:5432/postgres

# Persistencia de Conexiones (0 obligatorio para PgBouncer Transaction Mode)
CONN_MAX_AGE=0

# Broker y Caché Redis
REDIS_URL=redis://redis:6379/0

# Supabase S3 Object Storage
USE_S3=True
AWS_ACCESS_KEY_ID=supabase_access_key_placeholder
AWS_SECRET_ACCESS_KEY=supabase_secret_key_placeholder
AWS_STORAGE_BUCKET_NAME=efintel-erp-evidences
AWS_S3_ENDPOINT_URL=https://yourproject.supabase.co/storage/v1/s3
AWS_S3_REGION_NAME=sa-east-1

# Seguridad y Cabeceras HTTP
SECURE_SSL_REDIRECT=True
SESSION_COOKIE_SECURE=True
CSRF_COOKIE_SECURE=True
SECURE_HSTS_SECONDS=31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS=True
SECURE_HSTS_PRELOAD=True

# Anti Fuerza Bruta (django-axes)
AXES_ENABLED=True
AXES_FAILURE_LIMIT=5
AXES_COOLOFF_TIME=1
```

---

## 5. Procedimiento de Despliegue en Portainer (Paso a Paso)

### Paso 1: Ingreso a Portainer
1. Acceda a la consola web de Portainer (generalmente en `https://portainer.efintel.cl` o `https://<IP>:9443`).
2. Seleccione el entorno local o el nodo correspondiente (ej. `primary` o `local`).

### Paso 2: Creación del Stack
1. En el menú lateral izquierdo, diríjase a **Stacks** y haga clic en **Add stack**.
2. Nombre del Stack: `efintel-erp`.
3. Método de Construcción: **Web editor** (o **Repository** si utiliza Git integrado).
4. En el editor de texto, copie y pegue el contenido íntegro de la especificación `docker-compose.yml`.

### Paso 3: Carga de Variables de Entorno en Portainer
1. Desplácese a la sección **Environment variables** en la parte inferior de la pantalla.
2. Haga clic en **Advanced mode**.
3. Pegue el contenido completo del archivo `.env.production` configurado con las credenciales reales.

### Paso 4: Despliegue del Stack
1. Haga clic en el botón azul **Deploy the stack**.
2. Portainer clonará/construirá las imágenes, creará los volúmenes, conectará las redes e iniciará los contenedores en orden de dependencia.

---

## 6. Ciclo de Vida del Contenedor (`entrypoint.sh`)

Al iniciar el contenedor `web`, el script `entrypoint.sh` ejecuta automáticamente las siguientes operaciones críticas:

1. **Migraciones de Base de Datos**:
   ```bash
   DATABASE_URL="${DIRECT_URL:-$DATABASE_URL}" python manage.py migrate --noinput
   ```
   Aplica las últimas migraciones pendientes en el esquema de PostgreSQL utilizando `DIRECT_URL` (puerto 5432 en Session Mode), evitando bloqueos o limitaciones de PgBouncer en Transaction Mode.
2. **Recolección de Archivos Estáticos**:
   ```bash
   python manage.py collectstatic --noinput
   ```
   Consolida CSS, JavaScript, fuentes e íconos en `/app/staticfiles` para ser servidos por WhiteNoise con compresión gzip/brotli y hashes de versión.
3. **Inicio del Servidor ASGI**:
   ```bash
   exec gunicorn config.asgi:application \
       -k uvicorn.workers.UvicornWorker \
       --bind 0.0.0.0:8000 \
       --workers 3 \
       --access-logfile - \
       --error-logfile -
   ```
   Arranca el servidor maestro Gunicorn con 3 procesos worker asíncronos Uvicorn para alta concurrencia HTTP y WebSockets.

---

## 7. Monitoreo, Logs y Salud de los Servicios

### Comprobación de Salud (Health Checks)
- **Contenedor Web**:
  ```dockerfile
  HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8000/health/ready/ || exit 1
  ```
  El endpoint valida conectividad a la base de datos externa y Redis; responde solo el estado y los indicadores de cada servicio. Si alguno no está disponible, devuelve HTTP 503.

- **Contenedor Redis**:
  Verifica cada 10 segundos la respuesta `PONG` mediante `redis-cli ping`.
- **Worker Celery**: su healthcheck consulta al worker con `celery inspect ping`. Web y worker comparten `erp_media` para que las tareas lean archivos de entrada y publiquen resultados descargables.
- **Base de datos**: es externa a Compose; readiness valida conectividad desde Django. No se crea un servicio PostgreSQL local.

### Consulta de Logs en Vivo
Para inspeccionar la salida en tiempo real desde la terminal del host:
```bash
# Ver logs del servidor web Django
docker compose logs -f web

# Ver logs de tareas en segundo plano Celery
docker compose logs -f celery

# Ver logs de solicitudes tributarias tax-api
docker compose logs -f tax-api
```

### Inspección de Archivos de Log Persistentes
Dentro del contenedor `web`, los logs se almacenan en el directorio `/app/logs/`:
- `logs/erp.log`: Registro de eventos generales y operaciones CRUD.
- `logs/errors.log`: Excepciones no controladas y errores de servidor (HTTP 500).
- `logs/security.log`: Eventos de autenticación, bloqueos de `django-axes` y advertencias de seguridad.

Rotación configurada: Archivos de máximo 10 MB con respaldo histórico de 5 generaciones.

---

## 8. Procedimientos de Respaldo y Recuperación (Disaster Recovery)

### 8.1 Respaldo de Base de Datos PostgreSQL
Dado que la base de datos reside en Supabase, los respaldos automáticos diarios están activos en la nube. No obstante, para realizar un respaldo físico inmediato antes de una actualización mayor:

```bash
# Exportar dump comprimido de la base de datos
pg_dump "postgresql://user:pass@pooler.supabase.com:6543/postgres" \
  --format=custom \
  --no-owner \
  --no-privileges \
  --file="backup_efintel_$(date +%Y%m%d_%H%M%S).dump"
```

### 8.2 Restauración de Base de Datos PostgreSQL
Para restaurar un respaldo previo en un entorno nuevo o tras un incidente:
```bash
pg_restore --clean --if-exists --no-owner --no-privileges \
  -d "postgresql://user:pass@pooler.supabase.com:6543/postgres" \
  backup_efintel_20260923_180000.dump
```

### 8.3 Respaldo de Volúmenes Locales
Para respaldar los volúmenes de medios o estáticos locales:
```bash
docker run --rm \
  -v erp_media:/volume_data \
  -v $(pwd):/backup \
  alpine tar -czvf /backup/erp_media_backup_$(date +%Y%m%d).tar.gz -C /volume_data .
```

---

## 9. Comandos Operativos y Runbook de Mantenimiento

### Crear Usuario Administrador Inicial (Superuser)
Para generar el primer usuario con acceso al panel Django Admin (`/admin/`):
```bash
docker compose exec web python manage.py createsuperuser
```

### Aplicar Migraciones Manuales
Si se incorporan nuevos modelos o campos:
```bash
docker compose exec web python manage.py migrate
```

### Abrir Shell Interactivo de Django
Para depurar consultas en el ORM o verificar configuraciones:
```bash
docker compose exec web python manage.py shell
```

### Reiniciar el Servicio Celery
Tras actualizar la lógica de tareas asíncronas en segundo plano:
```bash
docker compose restart celery
```

---

## 10. Guía de Solución de Problemas Frecuentes (Troubleshooting)

### Error: `502 Bad Gateway` en Traefik
- **Causa**: El contenedor `web` aún no ha terminado de ejecutar `migrate` o `collectstatic` en el entrypoint, o el proceso Gunicorn falló al arrancar.
- **Diagnóstico**:
  ```bash
  docker compose logs --tail=100 web
  ```
- **Solución**: Compruebe la conectividad a la base de datos en `DATABASE_URL` y asegúrese de que el puerto `8000` esté expuesto en la red `controlmc_proxy`.

### Error: `CSRF verification failed. Request aborted.`
- **Causa**: `CSRF_TRUSTED_ORIGINS` no incluye el protocolo o dominio exacto desde el cual se realiza la solicitud.
- **Solución**: Verifique que en `.env` la variable contenga el esquema `https://`:
  ```ini
  CSRF_TRUSTED_ORIGINS=https://erp.efintel.cl
  ```

### Error: `Locked out due to too many login failures`
- **Causa**: La IP del operador fue bloqueada por `django-axes` tras superar el límite de 5 intentos fallidos.
- **Solución**: Desbloquear la IP desde la consola de comandos:
  ```bash
  docker compose exec web python manage.py axes_reset
  ```

### Error: `psycopg2.OperationalError: could not connect to server`
- **Causa**: Restricción de red o credenciales erróneas hacia el pooler de Supabase.
- **Solución**:
  1. Compruebe la conectividad de salida hacia el puerto `6543` o `5432`:
     ```bash
     docker compose exec web nc -zv aws-0-sa-east-1.pooler.supabase.com 6543
     ```
  2. Verifique que la contraseña de base de datos no contenga caracteres especiales sin codificar en formato URL (URL-encoding).

### Error: `OperationalError: FATAL (EMAXCONNSESSION) max clients reached in session mode`
- **Causa**: Las peticiones HTTP o procesos worker conectan al puerto de Session Mode (5432), el cual está limitado a 15 clientes concurrentes (`pool_size: 15`), o `CONN_MAX_AGE` mantiene conexiones abiertas persistentes.
- **Solución**:
  1. Asegurar que `DATABASE_URL` apunte al puerto `6543` con `?pgbouncer=true`.
  2. Verificar que `CONN_MAX_AGE=0` esté configurado para que Django libere las conexiones al pooler tras cada solicitud (`request_finished`).
  3. Asegurar que `DISABLE_SERVER_SIDE_CURSORS = True` esté activo para compatibilidad con PgBouncer Transaction Mode.
  4. Reservar `DIRECT_URL` (puerto 5432) exclusivamente para `manage.py migrate` y comandos DDL.

### Error: `ProgrammingError: invalid dsn: invalid connection option "pgbouncer"`
- **Causa**: La librería `django-environ` traslada los parámetros de consulta URL (`?pgbouncer=true`) directamente a `OPTIONS['pgbouncer']`, lo cual no es reconocido por `libpq`/`psycopg2`.
- **Solución**: La configuración en `config/settings.py` sanea automáticamente el diccionario extrayendo `pgbouncer` mediante `OPTIONS.pop('pgbouncer', None)` antes de pasarlo a la conexión de PostgreSQL.
