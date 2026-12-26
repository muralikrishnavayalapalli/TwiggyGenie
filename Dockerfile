FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml .
RUN pip install --no-cache-dir ".[dev]"
COPY app ./app
COPY alembic ./alembic
COPY data ./data
COPY alembic.ini .
COPY start.sh .
RUN chmod +x start.sh
EXPOSE 8000
CMD ["./start.sh"]
