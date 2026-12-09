FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app
COPY pyproject.toml ./
COPY savesmi ./savesmi
COPY migrations ./migrations

RUN pip install --no-cache-dir .

# Cloud Run runs containers as a non-root user cleanly.
RUN useradd -m appuser
USER appuser

EXPOSE 8080
CMD ["sh", "-c", "uvicorn savesmi.api:app --host 0.0.0.0 --port ${PORT}"]
