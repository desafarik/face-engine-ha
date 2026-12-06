"""Замер скорости на приставке: детектор лиц, распознавание и лёгкий детектор людей (YOLOX-nano).

Запуск (на приставке, внутри образа Face Engine — там уже есть onnxruntime и модели лиц):

    cp bench_person.py /root/FaceHa/data/
    podman exec face-engine python /data/bench_person.py
    podman exec face-engine python /data/bench_person.py /data/кадр.jpg   # на своём кадре

Скрипт ничего не меняет в работе Face Engine. Модель YOLOX-nano (~3,7 МБ, лицензия Apache-2.0) он
один раз скачивает в /data/models/yolox_nano.onnx; если GitHub недоступен — положите файл туда вручную.
Пока скрипт работает, Face Engine тоже занимает процессор, поэтому запускайте, когда у подъезда тихо.
"""

from __future__ import annotations

import os
import platform
import statistics
import sys
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

sys.path.insert(0, "/app")
from face_engine.detector import SCRFD  # noqa: E402
from face_engine.embedder import ArcFace  # noqa: E402

MODELS = Path(os.environ.get("BENCH_MODELS", "/data/models"))
PACK = os.environ.get("FACE_MODEL", "buffalo_s")
YOLO_PATH = MODELS / "yolox_nano.onnx"
YOLO_URL = "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx"
RUNS = int(os.environ.get("BENCH_RUNS", "15"))


def session(path: Path, threads: int) -> ort.InferenceSession:
    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    opts.intra_op_num_threads = threads
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])


def measure(func, runs: int = RUNS) -> float:
    """Медиана, мс (первый запуск — прогрев, не считается)."""
    func()
    times = []
    for _ in range(runs):
        t = time.perf_counter()
        func()
        times.append((time.perf_counter() - t) * 1000)
    return statistics.median(times)


def download_yolo() -> bool:
    if YOLO_PATH.exists() and YOLO_PATH.stat().st_size > 1_000_000:
        return True
    YOLO_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = YOLO_PATH.with_suffix(".part")
    for attempt in range(1, 6):
        try:
            print(f"Скачиваю YOLOX-nano (попытка {attempt})…", flush=True)
            urllib.request.urlretrieve(YOLO_URL, tmp)
            if tmp.stat().st_size > 1_000_000:
                tmp.replace(YOLO_PATH)
                return True
        except Exception as err:  # noqa: BLE001 — сеть приставки нестабильна, просто пробуем ещё
            print(f"  не вышло: {err}", flush=True)
            time.sleep(5)
    tmp.unlink(missing_ok=True)
    return False


class YoloxPersons:
    """YOLOX-nano 416×416 (COCO): находит людей, остальные классы отбрасывает."""

    def __init__(self, sess: ort.InferenceSession):
        self.sess = sess
        self.inp = sess.get_inputs()[0].name
        self.size = int(sess.get_inputs()[0].shape[2])
        grids, strides = [], []
        for s in (8, 16, 32):
            n = self.size // s
            xv, yv = np.meshgrid(np.arange(n), np.arange(n))
            grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
            strides.append(np.full((n * n, 1), s))
        self.grids = np.concatenate(grids).astype(np.float32)
        self.strides = np.concatenate(strides).astype(np.float32)

    def detect(self, img: np.ndarray, thresh: float = 0.4) -> np.ndarray:
        h, w = img.shape[:2]
        r = min(self.size / h, self.size / w)
        canvas = np.full((self.size, self.size, 3), 114, np.uint8)
        canvas[: int(h * r), : int(w * r)] = cv2.resize(img, (int(w * r), int(h * r)))
        blob = canvas.transpose(2, 0, 1)[None].astype(np.float32)
        out = self.sess.run(None, {self.inp: blob})[0][0]
        xy = (out[:, :2] + self.grids) * self.strides
        wh = np.exp(out[:, 2:4]) * self.strides
        score = out[:, 4] * out[:, 5]  # объектность × «человек» (класс 0 в COCO)
        keep = score > thresh
        if not keep.any():
            return np.zeros((0, 5), np.float32)
        xy, wh, score = xy[keep], wh[keep], score[keep]
        boxes = np.hstack([xy - wh / 2, xy + wh / 2]) / r
        xywh = np.hstack([boxes[:, :2], boxes[:, 2:] - boxes[:, :2]])
        idx = cv2.dnn.NMSBoxes(xywh.tolist(), score.tolist(), thresh, 0.45)
        idx = np.array(idx).reshape(-1)
        return np.hstack([boxes[idx], score[idx, None]]).astype(np.float32)


def find_face_models() -> tuple[Path, Path]:
    pack = MODELS / PACK
    det = next(iter(sorted(pack.glob("det_*.onnx"))), None)
    rec = next(iter(sorted(pack.glob("w600k_*.onnx"))), None)
    if not (det and rec):
        sys.exit(f"Не нашёл модели лиц в {pack} — запускайте внутри контейнера face-engine")
    return det, rec


def main() -> None:
    frame = None
    if len(sys.argv) > 1:
        frame = cv2.imread(sys.argv[1])
        if frame is None:
            sys.exit(f"Не открылся кадр {sys.argv[1]}")
    if frame is None:  # без своего кадра — шум 1280×720: скорость нейросетей от содержимого не зависит
        frame = np.random.default_rng(0).integers(0, 255, (720, 1280, 3), np.uint8)
    h, w = frame.shape[:2]

    print(f"Процессор: {platform.machine()}, ядер {os.cpu_count()}; onnxruntime {ort.__version__}; "
          f"кадр {w}×{h}; модель лиц {PACK}; повторов {RUNS}\n", flush=True)

    det_path, rec_path = find_face_models()
    threads = os.cpu_count() or 4
    results: dict[str, float] = {}

    det_sess = session(det_path, threads)
    for size in (640, 480, 320):
        det = SCRFD(det_sess, det_size=size)
        results[f"face_det_{size}"] = measure(lambda d=det: d.detect(frame, 0.5))
        print(f"Поиск лиц во всём кадре, {size} px:        {results[f'face_det_{size}']:7.0f} мс", flush=True)

    # Поиск лица только в верхней части рамки человека (то, что предлагается делать после YOLO)
    crop = frame[: h // 2, w // 3: w // 3 + w // 5]
    for size in (256, 160):
        det = SCRFD(det_sess, det_size=size)
        results[f"face_crop_{size}"] = measure(lambda d=det: d.detect(crop, 0.5))
        print(f"Поиск лица в рамке человека, {size} px:     {results[f'face_crop_{size}']:7.0f} мс", flush=True)

    emb = ArcFace(session(rec_path, threads))
    face = np.ascontiguousarray(cv2.resize(frame[:112, :112], (112, 112)))
    results["rec"] = measure(lambda: emb.embed([face]))
    print(f"Распознавание одного лица:              {results['rec']:7.0f} мс", flush=True)

    if download_yolo():
        for t in sorted({threads, 2}, reverse=True):
            yolo = YoloxPersons(session(YOLO_PATH, t))
            key = f"yolo_{t}"
            results[key] = measure(lambda y=yolo: y.detect(frame))
            print(f"YOLOX-nano 416, поиск людей ({t} потока):   {results[key]:7.0f} мс", flush=True)
        if len(sys.argv) > 1:
            people = YoloxPersons(session(YOLO_PATH, threads)).detect(frame)
            print(f"  людей на кадре: {len(people)}", flush=True)
    else:
        print("YOLOX-nano не скачалась — положите yolox_nano.onnx в /data/models/ и запустите снова")

    det_now = results.get("face_det_480", 0)
    print("\nИтог на одного человека в кадре:")
    print(f"  сейчас (лица 480 + распознавание):          {det_now + results['rec']:6.0f} мс")
    if "yolo_" + str(threads) in results:
        y = results[f"yolo_{threads}"]
        print(f"  YOLO + лицо в рамке 256 + распознавание:     {y + results['face_crop_256'] + results['rec']:6.0f} мс")
        print(f"  YOLO отдельно, только для подсчёта:           до {1000 / y:4.1f} кадр/с, если больше ничего не делать")


if __name__ == "__main__":
    main()
