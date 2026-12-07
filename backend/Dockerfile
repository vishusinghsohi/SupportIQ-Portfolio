FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt requirements-rag.txt ./
ARG INSTALL_RAG=0
RUN pip install --no-cache-dir pip==26.2 && \
    if [ "$INSTALL_RAG" = "1" ]; then \
      pip install --no-cache-dir -r requirements-rag.txt; \
    else pip install --no-cache-dir -r requirements.txt; fi

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini
COPY sql ./sql

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
