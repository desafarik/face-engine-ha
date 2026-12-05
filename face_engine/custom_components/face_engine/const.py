"""Константы интеграции Face Engine."""

DOMAIN = "face_engine"

SUBENTRY_RULE = "rule"

CONF_CAMERA = "camera"
CONF_PERSONS = "persons"
CONF_DELAY_OFF = "delay_off"
CONF_VIDEO_MODE = "video_mode"
CONF_ZONES = "zones"  # в настройках интеграции: {id потока: [лево, верх, право, низ]} в долях кадра

# Особые значения в списке людей правила.
ANY_KNOWN = "any_known"
ANY_UNKNOWN = "any_unknown"

# Камера правила: "server:<имя>" — камера из config.yaml движка, "camera.xxx" — камера Home Assistant,
# "rtsp://…" / "http://…" — адрес потока, введённый вручную.
SERVER_CAMERA_PREFIX = "server:"
URL_SCHEMES = ("rtsp://", "rtsps://", "rtmp://", "http://", "https://")

VIDEO_AUTO = "auto"  # видеопоток камеры, если он есть, иначе снимки
VIDEO_STREAM = "stream"  # только видеопоток (дополнение открывает его само)
VIDEO_SNAPSHOTS = "snapshots"  # снимки через Home Assistant (для камер без потока или недоступных дополнению)

DEFAULT_PORT = 8765
DEFAULT_DELAY_OFF = 5
SNAPSHOT_FPS = 2.0  # сколько снимков в секунду отправлять в дополнение для камер в режиме «снимки»

EVENT_FACE = f"{DOMAIN}_event"  # событие на шине Home Assistant при распознавании


def signal_update(entry_id: str) -> str:
    return f"{DOMAIN}_{entry_id}_update"
