#!/bin/bash
set -e

echo "[entrypoint] Running database migrations..."
DATABASE_URL="${DIRECT_URL:-$DATABASE_URL}" python manage.pyc migrate --noinput

echo "[entrypoint] Collecting static files..."
python manage.pyc collectstatic --noinput

if [ $# -gt 0 ]; then
    echo "[entrypoint] Executing custom command: $@"
    exec "$@"
fi

echo "[entrypoint] Starting Gunicorn with Uvicorn workers..."
exec gunicorn config.asgi:application \
    -k uvicorn.workers.UvicornWorker \
    --bind 0.0.0.0:8000 \
    --workers 3 \
    --access-logfile - \
    --error-logfile -
