"""Детектор лиц SCRFD (ONNX): рамки + 5 ключевых точек (глаза, нос, уголки рта)."""

from __future__ import annotations

import threading

import cv2
import numpy as np
import onnxruntime as ort


def _nms(dets: np.ndarray, thresh: float) -> list[int]:
    x1, y1, x2, y2, scores = dets[:, 0], dets[:, 1], dets[:, 2], dets[:, 3], dets[:, 4]
    areas = (x2 - x1 + 1) * (y2 - y1 + 1)
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size > 0:
        i = order[0]
        keep.append(int(i))
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        w = np.maximum(0.0, xx2 - xx1 + 1)
        h = np.maximum(0.0, yy2 - yy1 + 1)
        ovr = (w * h) / (areas[i] + areas[order[1:]] - w * h)
        order = order[np.where(ovr <= thresh)[0] + 1]
    return keep


class SCRFD:
    def __init__(self, session: ort.InferenceSession, det_size: int = 640, nms_thresh: float = 0.4):
        self.session = session
        self._lock = threading.Lock()  # одна сессия на все камеры; DirectML не любит параллельные вызовы
        self.input_name = self.session.get_inputs()[0].name
        self.output_names = [o.name for o in self.session.get_outputs()]
        self.nms_thresh = nms_thresh
        self.det_size = (det_size, det_size)

        n = len(self.output_names)
        if n == 9:
            self.fmc, self.strides, self.num_anchors = 3, [8, 16, 32], 2
        elif n == 15:
            self.fmc, self.strides, self.num_anchors = 5, [8, 16, 32, 64, 128], 1
        else:
            raise RuntimeError(f"Модель детектора без ключевых точек не поддерживается (выходов: {n})")
        self._centers: dict[tuple[int, int, int], np.ndarray] = {}

    def _anchor_centers(self, h: int, w: int, stride: int) -> np.ndarray:
        key = (h, w, stride)
        if key not in self._centers:
            centers = np.stack(np.mgrid[:h, :w][::-1], axis=-1).astype(np.float32)
            centers = (centers * stride).reshape(-1, 2)
            if self.num_anchors > 1:
                centers = np.stack([centers] * self.num_anchors, axis=1).reshape(-1, 2)
            self._centers[key] = centers
        return self._centers[key]

    def detect(self, img: np.ndarray, thresh: float = 0.5) -> tuple[np.ndarray, np.ndarray]:
        """Вернуть (dets[N,5]: x1,y1,x2,y2,score; kps[N,5,2]) в координатах исходного кадра."""
        det_w, det_h = self.det_size
        h, w = img.shape[:2]
        if h / w > det_h / det_w:
            new_h, new_w = det_h, max(1, int(det_h * w / h))
        else:
            new_w, new_h = det_w, max(1, int(det_w * h / w))
        scale = new_h / h

        canvas = np.zeros((det_h, det_w, 3), dtype=np.uint8)
        canvas[:new_h, :new_w] = cv2.resize(img, (new_w, new_h))
        blob = cv2.dnn.blobFromImage(canvas, 1.0 / 128, (det_w, det_h), (127.5, 127.5, 127.5), swapRB=True)
        with self._lock:
            outs = self.session.run(self.output_names, {self.input_name: blob})

        scores_all, boxes_all, kps_all = [], [], []
        for i, stride in enumerate(self.strides):
            scores = outs[i]
            boxes = outs[i + self.fmc]
            kps = outs[i + 2 * self.fmc]
            if scores.ndim == 3:  # модели с явной размерностью батча
                scores, boxes, kps = scores[0], boxes[0], kps[0]
            scores = scores.reshape(-1)
            boxes = boxes * stride
            kps = kps * stride

            centers = self._anchor_centers(det_h // stride, det_w // stride, stride)
            pos = np.where(scores >= thresh)[0]
            if pos.size == 0:
                continue
            c = centers[pos]
            b = boxes[pos]
            scores_all.append(scores[pos])
            boxes_all.append(np.stack([c[:, 0] - b[:, 0], c[:, 1] - b[:, 1], c[:, 0] + b[:, 2], c[:, 1] + b[:, 3]], axis=-1))
            k = kps[pos].reshape(-1, 5, 2)
            kps_all.append(k + c[:, None, :])

        if not scores_all:
            return np.zeros((0, 5), np.float32), np.zeros((0, 5, 2), np.float32)

        scores = np.concatenate(scores_all)
        boxes = np.concatenate(boxes_all) / scale
        kps = np.concatenate(kps_all) / scale
        dets = np.hstack([boxes, scores[:, None]]).astype(np.float32)
        keep = _nms(dets, self.nms_thresh)
        dets, kps = dets[keep], kps[keep]

        dets[:, [0, 2]] = dets[:, [0, 2]].clip(0, w - 1)
        dets[:, [1, 3]] = dets[:, [1, 3]].clip(0, h - 1)
        return dets, kps.astype(np.float32)
