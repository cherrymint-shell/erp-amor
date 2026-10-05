#!/bin/bash
set -e

# Bypass migrations and collectstatic for worker services (Celery)
if [ "$1" = "celery" ]; then
    echo "[entrypoint] Starting Celery worker directly: $@"
    exec "$@"
fi

if [ -f "manage.py" ]; then
    MANAGE_CMD="python manage.py"
elif [ -f "manage.pyc" ]; then
    MANAGE_CMD="python manage.pyc"
else
    echo "[entrypoint] Error: neither manage.py nor manage.pyc found!"
    exit 1
fi

echo "[entrypoint] Running database migrations..."
DATABASE_URL="${DIRECT_URL:-$DATABASE_URL}" $MANAGE_CMD migrate --noinput

echo "[entrypoint] Collecting static files..."
$MANAGE_CMD collectstatic --noinput --clear

if [ $# -gt 0 ]; then
    echo "[entrypoint] Executing custom command: $@"
    if [ "$1" = "python" ] && [ "$2" = "manage.py" ] && [ ! -f "manage.py" ] && [ -f "manage.pyc" ]; then
        shift 2
        exec python manage.pyc "$@"
    fi
    exec "$@"
fi

echo "[entrypoint] Starting Gunicorn with Uvicorn workers..."
exec gunicorn config.asgi:application \
    -k uvicorn.workers.UvicornWorker \
    --bind 0.0.0.0:8000 \
    --workers 3 \
    --access-logfile - \
    --error-logfile -
