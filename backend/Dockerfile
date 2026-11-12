FROM python:3.13.5-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

COPY requirements.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock

COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src

RUN useradd --uid 10001 --create-home app
USER app

CMD ["uvicorn", "hr_platform.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
