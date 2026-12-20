FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /data \
    && chown 10001:10001 /data

COPY --chown=10001:10001 bot.py i18n.py services.py store.py voting.py ./
USER 10001:10001

ENV BALLOTBOT_DB=/data/elections.json

CMD ["python", "bot.py"]
