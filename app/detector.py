"""Detektor objek YOLOv8n (COCO, 80 kelas) sebagai gerbang dan penentu untuk benda yang dikenalnya.

- Benda yang ada di daftar NON_ORGANIK / ORGANIK (botol, gelas, HP, pisang, dst.) diputuskan langsung dari
  namanya, jadi servo bergerak andal untuk benda umum.
- Benda lain yang terdeteksi tetapi tidak ada di daftar dinilai oleh model organik/non-organik (best.pt)
  pada potongan kotaknya.
- Orang, perabot, dan perangkat diabaikan.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

NON_ORGANIK = frozenset({
    "bottle", "cup", "wine glass", "bowl", "cell phone", "book", "scissors", "fork", "knife", "spoon",
    "vase", "toothbrush", "handbag", "backpack", "umbrella",
})
ORGANIK = frozenset({"banana", "apple", "orange", "broccoli", "carrot"})

NAMA_ID = {
    "bottle": "botol", "cup": "gelas", "wine glass": "gelas anggur", "bowl": "mangkuk", "cell phone": "ponsel",
    "book": "buku", "scissors": "gunting", "fork": "garpu", "knife": "pisau", "spoon": "sendok", "vase": "vas",
    "toothbrush": "sikat gigi", "handbag": "tas", "backpack": "ransel", "umbrella": "payung",
    "banana": "pisang", "apple": "apel", "orange": "jeruk", "broccoli": "brokoli", "carrot": "wortel",
    "sandwich": "roti isi", "hot dog": "hot dog", "pizza": "pizza", "donut": "donat", "cake": "kue",
    "sports ball": "bola", "frisbee": "frisbee", "suitcase": "koper", "teddy bear": "boneka",
    "kite": "layang-layang", "skateboard": "skateboard",
}

# Bukan sampah: orang, perabot, perangkat, kendaraan, hewan. Terdeteksi pun diabaikan.
IGNORED = frozenset({
    "person", "chair", "couch", "bed", "dining table", "toilet", "tv", "laptop", "keyboard",
    "mouse", "remote", "bench", "potted plant", "refrigerator", "oven", "microwave", "sink",
    "clock", "car", "truck", "bus", "motorcycle", "bicycle", "train", "airplane", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe",
})
CONF = 0.40
MIN_AREA = 0.01      # kotak minimal 1% luas frame
PAD = 0.15           # tambah 15% di sekeliling kotak saat dipotong
MIN_PRIOR = 0.85     # keyakinan minimal untuk keputusan dari nama benda


def nama_id(name: str) -> str:
    return NAMA_ID.get(name, name)


def prior_from_name(name: str, conf: float) -> dict[str, float] | None:
    """Keputusan dari nama benda saja. None kalau namanya tidak ada di daftar (dinilai model)."""
    if name in NON_ORGANIK:
        p = min(0.99, max(MIN_PRIOR, conf))
        return {"non_organik": p, "organik": round(1 - p, 4)}
    if name in ORGANIK:
        p = min(0.99, max(MIN_PRIOR, conf))
        return {"non_organik": round(1 - p, 4), "organik": p}
    return None


@dataclass(frozen=True)
class Detection:
    name: str                          # nama COCO (Inggris)
    conf: float                        # keyakinan YOLO
    box: tuple[int, int, int, int]     # x1, y1, x2, y2
    probs: dict | None = None          # keputusan organik / non_organik untuk benda ini
    source: str = ""                   # "nama" (dari daftar) atau "model" (best.pt)

    @property
    def area(self) -> int:
        return max(0, self.box[2] - self.box[0]) * max(0, self.box[3] - self.box[1])


def crop_box(frame: np.ndarray, box: tuple[int, int, int, int], pad: float = PAD) -> np.ndarray:
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = box
    px, py = int((x2 - x1) * pad), int((y2 - y1) * pad)
    x1, y1, x2, y2 = max(0, x1 - px), max(0, y1 - py), min(w, x2 + px), min(h, y2 + py)
    return frame[y1:y2, x1:x2]


def pick_best(dets: list[Detection]) -> Detection | None:
    """Benda yang dipakai: keyakinan x luas terbesar."""
    return max(dets, key=lambda d: d.conf * d.area, default=None)


class Detector:
    def __init__(self, path: Path):
        self.path = path
        self.status = "starting"
        self.detail = ""
        self.last_ms: float | None = None
        self._model = None
        self._lock = threading.Lock()

    @property
    def ready(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        try:
            from ultralytics import YOLO
            from ultralytics.utils.downloads import attempt_download_asset
        except ImportError:
            self.status, self.detail = "error", "Paket ultralytics belum terpasang."
            return
        try:
            if not self.path.exists():
                log.info("Mengunduh bobot %s sekali saja dari GitHub Ultralytics (6 MB)", self.path.name)
                attempt_download_asset(self.path)
            if not self.path.exists():
                raise FileNotFoundError(self.path.name)
            model = YOLO(str(self.path))
            model.predict(np.zeros((480, 640, 3), np.uint8), imgsz=416, verbose=False)
            self._model = model
            self.status, self.detail = "ok", f"{self.path.name} · COCO 80 kelas"
            log.info("Detektor dimuat: %s", self.detail)
        except Exception as exc:
            self.status = "error"
            self.detail = (f"Detektor YOLO ({self.path.name}) tidak bisa dimuat: {exc}. Salin {self.path.name} ke folder "
                           f"proyek, atau jalankan dengan --no-yolo.")
            log.exception("Gagal memuat detektor")

    def detect(self, frame: np.ndarray) -> list[Detection]:
        if self._model is None:
            return []
        h, w = frame.shape[:2]
        with self._lock:
            t0 = time.perf_counter()
            res = self._model.predict(frame, imgsz=416, conf=CONF, verbose=False)[0]
            self.last_ms = (time.perf_counter() - t0) * 1000
        out = []
        for box, cls, conf in zip(res.boxes.xyxy.tolist(), res.boxes.cls.tolist(), res.boxes.conf.tolist()):
            name = res.names[int(cls)]
            if name in IGNORED:
                continue
            d = Detection(name, float(conf), tuple(int(v) for v in box))
            if d.area >= MIN_AREA * w * h:
                out.append(d)
        return out
