FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

COPY pyproject.toml README.md ./
COPY src ./src
COPY data/raw ./data/raw

RUN pip install --no-cache-dir .
RUN groupadd --system app && useradd --system --gid app app

USER app

EXPOSE 8000

CMD ["uvicorn", "narsa_chatbot.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
