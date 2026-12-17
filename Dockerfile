FROM docker.io/library/python:3.14-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin lucia

COPY --chown=lucia:lucia app ./app
COPY --chown=lucia:lucia alembic ./alembic
COPY --chown=lucia:lucia alembic.ini .

USER lucia

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
