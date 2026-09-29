FROM python:3.14-slim

# Establecer variables de entorno
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Establecer directorio de trabajo
WORKDIR /app

# Crear un usuario no-root por seguridad ANTES de copiar
RUN adduser --disabled-password djangouser

# Instalar dependencias del sistema
RUN apt-get update && apt-get install -y \
    postgresql-client \
    netcat-traditional \
    libmagic1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Instalar dependencias de Python
COPY requirements.txt /app/
RUN pip install --upgrade pip && pip install --no-cache-dir -r requirements.txt

# Copiar el proyecto
COPY --chown=djangouser:djangouser . /app/

# Crear directorios para logs, estáticos y media con permisos adecuados
RUN mkdir -p /app/logs /app/staticfiles /app/media && chown -R djangouser:djangouser /app/logs /app/staticfiles /app/media

# Dar permisos de ejecución al entrypoint
RUN chmod +x /app/entrypoint.sh

# Exponer el puerto
EXPOSE 8000

USER djangouser

# Healthcheck
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
  CMD curl -f http://localhost:8000/health/ready/ || exit 1

ENTRYPOINT ["./entrypoint.sh"]
