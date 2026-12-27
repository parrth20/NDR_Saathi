# One image for everything: API (gunicorn) and the workers (Celery).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Collect CSS/JS at build time (dummy values: settings need them, nothing connects).
RUN DJANGO_SECRET_KEY=build POSTGRES_DB=x POSTGRES_USER=x POSTGRES_PASSWORD=x \
    python manage.py collectstatic --noinput

# Don't run as root inside the container.
RUN useradd --create-home app
USER app

EXPOSE 8000
# Threads: an eval-hook request can wait ~30 s on TMS retries; others keep being served.
# Timeout above that wait, below nginx's 120 s.
CMD ["gunicorn", "saathi.wsgi", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "4", \
     "--timeout", "110"]
