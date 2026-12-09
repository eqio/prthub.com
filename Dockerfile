# PRTHub web + worker image (same codebase, different command)
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends gettext postgresql-client \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ARG PIP_INDEX_URL=https://pypi.org/simple
COPY requirements.txt requirements-dev.txt ./
RUN pip install --index-url "$PIP_INDEX_URL" -r requirements.txt
COPY . .
RUN DJANGO_SETTINGS_MODULE=prthub.settings.build python manage.py compilemessages -v0 \
    && DJANGO_SETTINGS_MODULE=prthub.settings.build python manage.py collectstatic --noinput -v0
RUN useradd --create-home prthub && chown -R prthub /app
USER prthub
EXPOSE 8000
CMD ["gunicorn", "prthub.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "30"]
