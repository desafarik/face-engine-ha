ARG BUILD_FROM=docker.io/library/python:3.12-slim-bookworm
FROM ${BUILD_FROM}

ENV PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Шрифт с кириллицей — для имён на кадрах с разметкой
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
# До 8 попыток: на нестабильной сети (Wi-Fi приставки) загрузка рвётся с ошибками SSL.
# Уже скачанные пакеты остаются в кэше pip и не качаются заново; кэш удаляется в конце.
RUN for i in 1 2 3 4 5 6 7 8; do \
        pip install --retries 10 --timeout 60 -r /tmp/requirements.txt && ok=1 && break; \
        echo "pip: попытка $i не удалась, повтор через 10 с"; sleep 10; \
    done; \
    rm -rf /root/.cache/pip; \
    [ "$ok" = 1 ]

# Без этого FFmpeg внутри OpenCV не находит сертификаты и не открывает потоки https://.
# Стоит после установки пакетов, чтобы при пересборке не качать их заново.
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt

COPY app /app
COPY custom_components /integration

WORKDIR /app
CMD ["python", "-m", "server"]

LABEL io.hass.type="addon" io.hass.version="1.5.0"
