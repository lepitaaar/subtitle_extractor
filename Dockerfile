FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --gid 1000 anissia \
    && useradd --uid 1000 --gid anissia --create-home anissia

COPY pyproject.toml README.md ./
COPY app ./app
RUN pip install .

RUN mkdir -p /app/data /media/downloads/anime \
    && chown -R anissia:anissia /app /media/downloads/anime

USER anissia

CMD ["anissia-subs", "--config", "/app/config.yml", "watch"]
