FROM python:3.15-slim AS application-bytecode

WORKDIR /compiled

COPY config/ config/
COPY expenses/ expenses/
COPY payroll/ payroll/
COPY procurement/ procurement/
COPY talent/ talent/
COPY manage.py ./

# Keep only importable bytecode in this intermediate artifact.  This stage is
# never published, so the readable source is absent from final image layers.
RUN python -m compileall -q -b config expenses payroll procurement talent manage.py \
    && find config expenses payroll procurement talent -type f -name '*.py' -delete \
    && rm manage.py


FROM python:3.15-slim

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

# Copy only runtime resources and the bytecode artifact.  Do not use `COPY .`
# here: it would retain readable source in the final image history.
COPY --chown=djangouser:djangouser templates/ templates/
COPY --chown=djangouser:djangouser static/ static/
COPY --chown=djangouser:djangouser entrypoint.sh ./
COPY --from=application-bytecode --chown=djangouser:djangouser /compiled/config/ config/
COPY --from=application-bytecode --chown=djangouser:djangouser /compiled/expenses/ expenses/
COPY --from=application-bytecode --chown=djangouser:djangouser /compiled/payroll/ payroll/
COPY --from=application-bytecode --chown=djangouser:djangouser /compiled/procurement/ procurement/
COPY --from=application-bytecode --chown=djangouser:djangouser /compiled/talent/ talent/
COPY --from=application-bytecode --chown=djangouser:djangouser /compiled/manage.pyc ./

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
