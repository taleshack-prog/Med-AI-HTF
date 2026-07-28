FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Dependências primeiro (cache de camada)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Código
COPY app ./app

EXPOSE 8000

# Em produção, remova --reload e ajuste workers conforme a carga.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
