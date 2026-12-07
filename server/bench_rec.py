"""Сравнение моделей распознавания на приставке: лёгкая (buffalo_s, MobileFaceNet) и тяжёлая (buffalo_l, ResNet50).

Запуск внутри контейнера Face Engine (там есть onnxruntime, база и фото лиц):

    podman exec -i face-engine python - < bench_rec.py

1. Скорость: сколько миллисекунд считается «отпечаток» одного лица.
2. Точность — на уже сохранённых фото лиц из базы (вырезанные лица 112×112): насколько похожи фото
   одного человека между собой и насколько не похожи фото разных людей. Печатаются только итоговые
   числа, фото никуда не отправляются. Базу и фото скрипт не меняет.

Тяжёлая модель один раз скачивается в /data/models/buffalo_l/ (архив ~275 МБ, после распаковки
остаётся ~166 МБ, архив удаляется).
"""

from __future__ import annotations

import itertools
import os
import sqlite3
import statistics
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

DATA = Path("/data")
MODELS = DATA / "models"
URL = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"
MAX_CROPS = 200


def heavy_model() -> Path:
    target = MODELS / "buffalo_l" / "w600k_r50.onnx"
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    archive = MODELS / "buffalo_l.zip"
    for attempt in range(1, 8):
        try:
            print(f"Скачиваю buffalo_l (попытка {attempt})…", flush=True)
            urllib.request.urlretrieve(URL, archive)
            break
        except Exception as err:  # noqa: BLE001 — сеть приставки нестабильна
            print(f"  не вышло: {err}", flush=True)
            time.sleep(10)
    else:
        sys.exit("Модель не скачалась")
    with zipfile.ZipFile(archive) as zf:
        member = next(m for m in zf.namelist() if m.endswith("w600k_r50.onnx"))
        with zf.open(member) as src, open(target, "wb") as dst:
            dst.write(src.read())
    archive.unlink()
    return target


def session(path: Path) -> ort.InferenceSession:
    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    opts.intra_op_num_threads = os.cpu_count() or 4
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])


def embed(sess: ort.InferenceSession, crops: list[np.ndarray]) -> np.ndarray:
    name = sess.get_inputs()[0].name
    out = []
    for c in crops:  # по одному: у части моделей фиксированный размер пакета
        blob = cv2.dnn.blobFromImage(c, 1.0 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True)
        v = sess.run(None, {name: blob})[0][0].astype(np.float32)
        out.append(v / (np.linalg.norm(v) + 1e-12))
    return np.vstack(out)


def crops_from_db() -> tuple[list[np.ndarray], list[int], dict[int, bool]]:
    con = sqlite3.connect(DATA / "faces.db")
    unknown = {pid: bool(u) for pid, u in con.execute("SELECT id, is_unknown FROM persons")}
    rows = con.execute("SELECT person_id, image_path FROM embeddings WHERE image_path IS NOT NULL").fetchall()
    crops, owners = [], []
    for pid, path in rows:
        p = Path(path)
        if not p.is_file():
            p = DATA / "faces" / p.parent.name / p.name
        img = cv2.imread(str(p)) if p.is_file() else None
        if img is None or img.shape[:2] != (112, 112):  # только вырезанные лица, не целые кадры
            continue
        crops.append(img)
        owners.append(pid)
    # Не больше MAX_CROPS: поровну от каждого человека, чтобы тяжёлая модель не считала полчаса
    if len(crops) > MAX_CROPS:
        by = {}
        for c, o in zip(crops, owners):
            by.setdefault(o, []).append(c)
        per = max(2, MAX_CROPS // max(1, len(by)))
        crops, owners = [], []
        for o, cs in by.items():
            crops += cs[:per]
            owners += [o] * len(cs[:per])
    return crops, owners, unknown


def separation(emb: np.ndarray, owners: list[int], keep) -> dict:
    same, diff = [], []
    for i, j in itertools.combinations(range(len(owners)), 2):
        if not (keep(owners[i]) and keep(owners[j])):
            continue
        s = float(emb[i] @ emb[j])
        (same if owners[i] == owners[j] else diff).append(s)
    if len(same) < 3 or len(diff) < 3:
        return {}
    far1 = float(np.percentile(diff, 99))  # порог, при котором 1 % пар разных людей «совпадает»
    return {
        "same": statistics.mean(same), "diff": statistics.mean(diff),
        "gap": statistics.mean(same) - statistics.mean(diff),
        "tar": sum(s > far1 for s in same) / len(same), "far_thr": far1,
        "n_same": len(same), "n_diff": len(diff),
    }


def main() -> None:
    light = next(iter(sorted((MODELS / "buffalo_s").glob("w600k_*.onnx"))), None)
    if light is None:
        sys.exit("Не нашёл лёгкую модель в /data/models/buffalo_s")
    heavy = heavy_model()
    models = {"лёгкая (buffalo_s)": session(light), "тяжёлая (buffalo_l)": session(heavy)}

    print("\nСкорость, одно лицо:", flush=True)
    face = np.random.default_rng(0).integers(0, 255, (112, 112, 3), np.uint8)
    for name, sess in models.items():
        embed(sess, [face])
        times = []
        for _ in range(10):
            t = time.perf_counter()
            embed(sess, [face])
            times.append((time.perf_counter() - t) * 1000)
        print(f"  {name}: {statistics.median(times):.0f} мс", flush=True)

    crops, owners, unknown = crops_from_db()
    people = len(set(owners))
    print(f"\nФото лиц из базы: {len(crops)} от {people} людей "
          f"(знакомых: {len({o for o in owners if not unknown.get(o, True)})})", flush=True)
    if people < 2:
        sys.exit("Мало людей с фото для сравнения точности")
    for name, sess in models.items():
        t = time.perf_counter()
        emb = embed(sess, crops)
        print(f"\n{name} (посчитано за {time.perf_counter() - t:.0f} с):", flush=True)
        for label, keep in (("все люди", lambda o: True),
                            ("только знакомые", lambda o: not unknown.get(o, True))):
            r = separation(emb, owners, keep)
            if not r:
                print(f"  {label}: мало пар для сравнения")
                continue
            print(f"  {label}: один человек — сходство {r['same']:.3f}, разные — {r['diff']:.3f}, "
                  f"разрыв {r['gap']:.3f}; узнаётся {r['tar'] * 100:.0f} % пар при 1 % ложных "
                  f"(порог {r['far_thr']:.2f}; пар {r['n_same']}/{r['n_diff']})", flush=True)
    print("\nНезнакомцы-дубли (один человек под разными unknown_N) считаются «разными людьми», "
          "поэтому строка «все люди» занижает обе модели одинаково.")


if __name__ == "__main__":
    main()
