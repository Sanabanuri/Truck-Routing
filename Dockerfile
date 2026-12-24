# One image: builds the React app, then serves it and the API from Django.
# The same image runs the Celery worker (docker-compose `worker` service).

FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Vite bakes VITE_* values into the public bundle at build time; never put secrets in them.
ARG VITE_SENTRY_DSN=""
ARG VITE_APP_ENV="production"
ARG VITE_APP_VERSION=""
ENV VITE_SENTRY_DSN=$VITE_SENTRY_DSN VITE_APP_ENV=$VITE_APP_ENV VITE_APP_VERSION=$VITE_APP_VERSION
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10 \
    FRONTEND_DIST=/app/frontend/dist DATA_DIR=/app/data PORT=8000
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./
COPY --from=web /web/dist /app/frontend/dist
# collectstatic needs settings but no secrets; the dev module accepts a throwaway key.
RUN DJANGO_SETTINGS_MODULE=config.settings.dev DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput \
    && useradd --create-home --uid 1000 app \
    && mkdir -p /app/data && chown -R app:app /app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/api/health', timeout=4)"
# Shell form so ${PORT} (set by Render and other platforms) expands; exec so gunicorn receives signals.
# Each worker takes only as many connections as it has threads, so a burst waits in the shared backlog
# for whichever worker is free instead of queueing behind one busy worker. Size GUNICORN_WORKERS to the
# CPU cores: a trip plan costs about 0.25 s of CPU (see "Load test" in the README).
# Migrations run before the web server starts (one instance; set MIGRATE_ON_START=0 when a
# separate release step runs them). The worker overrides this command and never migrates.
CMD if [ "${MIGRATE_ON_START:-1}" = "1" ]; then python manage.py migrate --noinput; fi \
    && exec gunicorn config.wsgi --bind 0.0.0.0:${PORT} --workers ${GUNICORN_WORKERS:-2} \
       --threads ${GUNICORN_THREADS:-4} --worker-connections ${GUNICORN_THREADS:-4} --timeout 90 --access-logfile -
