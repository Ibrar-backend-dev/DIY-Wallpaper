FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN groupadd --system --gid 10001 wallpaper \
    && useradd --system --uid 10001 --gid wallpaper --home-dir /app wallpaper

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=wallpaper:wallpaper app ./app
COPY --chown=wallpaper:wallpaper migrations ./migrations
COPY --chown=wallpaper:wallpaper scripts ./scripts
COPY --chown=wallpaper:wallpaper alembic.ini .

RUN mkdir -p /data/media \
    && chown -R wallpaper:wallpaper /app /data

ENV WS_DATABASE_URL=sqlite:////data/wallstudio.sqlite3 \
    WS_MEDIA_DIR=/data/media

USER wallpaper

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)" || exit 1

CMD ["sh", "-c", "python -m alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${WS_WORKERS:-1}"]
