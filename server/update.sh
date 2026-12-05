#!/bin/sh
# Обновление Face Engine на сервере с Podman: скачать готовый образ из GitHub и, если он новый,
# пересоздать контейнер и перезапустить Home Assistant (чтобы загрузилась обновлённая интеграция).
#
#   ./update.sh          — обновить, если есть новая версия
#   ./update.sh --force  — пересоздать контейнер, даже если образ не менялся (например, после правки настроек ниже)
#
# Данные (база лиц, токен, модели) лежат в DATA_DIR и при обновлении не затрагиваются.

set -eu

# ---------- настройки ----------
IMAGE="${IMAGE:-ghcr.io/desafarik/face-engine:latest}"
NAME="face-engine"
DATA_DIR="/root/FaceHa/data"
HA_CONFIG_VOLUME="homeassistant_config"    # том Podman, который у Home Assistant смонтирован как /config
HA_CONTAINER="homeassistant"
FACE_MODEL="buffalo_s"                     # buffalo_l точнее, но в 3–5 раз медленнее
FACE_DET_SIZE="480"                        # 640 / 480 / 320
FACE_PROCESS_FPS="1"                       # кадров в секунду на камеру (можно дробное: 0.5)
TZ_NAME="Europe/Moscow"
# Вход в реестр нужен, только если образ приватный: podman login --authfile "$AUTH_FILE" ghcr.io
AUTH_FILE="/root/.config/containers/auth.json"
# --------------------------------

log() { echo "$(date '+%F %T') $*"; }

FORCE=0
[ "${1:-}" = "--force" ] && FORCE=1

AUTH=""
[ -f "$AUTH_FILE" ] && AUTH="--authfile $AUTH_FILE"

old_id="$(podman image inspect --format '{{.Id}}' "$IMAGE" 2>/dev/null || true)"

# Связь с GitHub бывает нестабильной — до 10 попыток скачать образ.
pulled=0
for i in 1 2 3 4 5 6 7 8 9 10; do
    # shellcheck disable=SC2086
    if podman pull -q $AUTH "$IMAGE" >/dev/null; then
        pulled=1
        break
    fi
    log "Не удалось скачать образ (попытка $i), повтор через 15 с"
    sleep 15
done
if [ "$pulled" != 1 ]; then
    log "Образ не скачан — оставляю текущую версию"
    exit 1
fi

new_id="$(podman image inspect --format '{{.Id}}' "$IMAGE")"
running="$(podman ps -q --filter "name=^${NAME}$")"

if [ "$old_id" = "$new_id" ] && [ -n "$running" ] && [ "$FORCE" = 0 ]; then
    log "Обновлений нет"
    exit 0
fi

version="$(podman image inspect --format '{{index .Labels "io.hass.version"}}' "$IMAGE" 2>/dev/null || echo '?')"
log "Запускаю Face Engine $version"

mkdir -p "$DATA_DIR"
podman rm -f "$NAME" >/dev/null 2>&1 || true
podman run -d --name "$NAME" --network host --restart unless-stopped \
    -v "$DATA_DIR:/data" \
    -v "$HA_CONFIG_VOLUME:/homeassistant" \
    -e TZ="$TZ_NAME" \
    -e FACE_MODEL="$FACE_MODEL" \
    -e FACE_DET_SIZE="$FACE_DET_SIZE" \
    -e FACE_PROCESS_FPS="$FACE_PROCESS_FPS" \
    "$IMAGE" >/dev/null

# Дождаться запуска API (до 3 минут: при первом запуске скачиваются модели).
for i in $(seq 1 36); do
    if tail -n 20 "$DATA_DIR/engine.log" 2>/dev/null | grep -q "API на порту"; then
        break
    fi
    sleep 5
done
tail -n 3 "$DATA_DIR/engine.log" 2>/dev/null || true

# Интеграция в Home Assistant обновляется контейнером при запуске; чтобы она загрузилась — перезапуск.
if [ "$old_id" != "$new_id" ]; then
    log "Перезапускаю Home Assistant, чтобы загрузилась новая версия интеграции"
    podman restart "$HA_CONTAINER" >/dev/null 2>&1 || log "Не удалось перезапустить $HA_CONTAINER — перезапустите вручную"
fi

# Убрать старые версии образа, чтобы не занимали место.
podman image prune -f >/dev/null 2>&1 || true
log "Готово"
