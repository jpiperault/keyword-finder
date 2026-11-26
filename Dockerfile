# Image Keyword finder pour Hangar : deux étapes, image d'exécution minimale, utilisateur non-root 10001.
# Construction : docker build --platform linux/amd64 -t keyword-finder .
FROM python:3.12-slim AS build
WORKDIR /build
COPY requirements.txt .
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH=/opt/venv/bin:$PATH \
    DATA_DIR=/data MPLCONFIGDIR=/tmp/matplotlib
COPY --from=build /opt/venv /opt/venv
WORKDIR /srv
COPY app ./app
RUN mkdir -p /data && chown 10001:10001 /data
USER 10001:10001
EXPOSE 8080
# --proxy-headers : le protocole (https) vient de X-Forwarded-Proto (Caddy) ; --no-access-log : pas d'adresse IP dans les logs
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--forwarded-allow-ips", "*", "--timeout-graceful-shutdown", "6", "--no-server-header", "--no-access-log"]
