"""Sumber gambar: webcam (OpenCV) atau naskah demo tanpa kamera."""
from __future__ import annotations

import logging
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger(__name__)

FRAME_W, FRAME_H = 640, 480


class _FpsMeter:
    def __init__(self):
        self.times: list[float] = []

    def tick(self) -> None:
        now = time.monotonic()
        self.times.append(now)
        while self.times and now - self.times[0] > 2.0:
            self.times.pop(0)

    @property
    def fps(self) -> float:
        if len(self.times) < 2:
            return 0.0
        return (len(self.times) - 1) / (self.times[-1] - self.times[0])


class FrameSource(threading.Thread):
    """Menyimpan frame terbaru. Thread lain membaca dengan latest()."""

    def __init__(self):
        super().__init__(daemon=True)
        self._lock = threading.Lock()
        self._frame: np.ndarray | None = None
        self._id = 0
        self._running = True
        self.status = "starting"
        self.detail = ""
        self.meter = _FpsMeter()

    def latest(self) -> tuple[np.ndarray | None, int]:
        with self._lock:
            return self._frame, self._id

    def _publish(self, frame: np.ndarray) -> None:
        with self._lock:
            self._frame = frame
            self._id += 1
        self.meter.tick()

    def stop(self) -> None:
        self._running = False

    @property
    def fps(self) -> float:
        return self.meter.fps if self.status == "ok" else 0.0


class WebcamSource(FrameSource):
    def __init__(self, index: int):
        super().__init__()
        self.index = index

    def _open(self):
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        cap = cv2.VideoCapture(self.index, backend)
        if not cap.isOpened():
            cap.release()
            return None
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_W)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_H)
        return cap

    def run(self) -> None:
        fail_msg = (f"Kamera {self.index} tidak bisa dibuka. Tutup Zoom/Teams/aplikasi kamera lain, "
                    f"atau coba indeks lain: python run.py --cam {1 if self.index == 0 else 0}")
        cap = None
        while self._running:
            if cap is None:
                cap = self._open()
                if cap is None:
                    if self.status != "error":
                        log.error(fail_msg)
                    self.status, self.detail = "error", fail_msg
                    time.sleep(3)
                    continue
                self.status, self.detail = "ok", f"Kamera {self.index}"
                log.info("Kamera %d terbuka", self.index)
            ok, frame = cap.read()
            if not ok or frame is None:
                log.warning("Kamera %d berhenti mengirim gambar, mencoba membuka ulang", self.index)
                cap.release()
                cap = None
                self.status = "error"
                self.detail = f"Kamera {self.index} berhenti mengirim gambar (kabel dicabut atau dipakai aplikasi lain). Mencoba lagi."
                time.sleep(1)
                continue
            if frame.shape[1] != FRAME_W:
                frame = cv2.resize(frame, (FRAME_W, int(frame.shape[0] * FRAME_W / frame.shape[1])))
            self._publish(frame)
        if cap is not None:
            cap.release()


# ---------------------------------------------------------------------- demo

# (detik, label naskah, probabilitas non_organik untuk --sim-model)
DEMO_SCRIPT = [
    (3.0, None, None),
    (2.5, "non_organik", 0.97),
    (9.5, None, None),
    (5.0, "organik", 0.06),
    (3.0, None, None),
    (4.0, "ragu", 0.64),
    (3.0, None, None),
]


def _desk_background() -> np.ndarray:
    rng = np.random.default_rng(7)
    y = np.linspace(0, 1, FRAME_H)[:, None]
    base = np.zeros((FRAME_H, FRAME_W, 3), np.float32)
    base[..., 0] = 78 + 18 * y
    base[..., 1] = 92 + 20 * y
    base[..., 2] = 104 + 22 * y
    base += rng.normal(0, 3, base.shape)
    return np.clip(base, 0, 255).astype(np.uint8)


def _draw_synthetic(label: str, bg: np.ndarray) -> np.ndarray:
    """Benda sederhana dari jarak dekat, mengisi sebagian besar frame seperti kamera di atas tong."""
    img = bg.copy()
    cx, cy = FRAME_W // 2, FRAME_H // 2 + 30
    if label == "non_organik":  # botol plastik rebah
        cv2.rectangle(img, (cx - 230, cy - 95), (cx + 150, cy + 95), (200, 165, 110), -1)
        cv2.rectangle(img, (cx + 150, cy - 45), (cx + 225, cy + 45), (185, 150, 100), -1)
        cv2.rectangle(img, (cx + 220, cy - 55), (cx + 260, cy + 55), (40, 120, 230), -1)
        cv2.rectangle(img, (cx - 120, cy - 95), (cx + 20, cy + 95), (235, 235, 240), -1)
        cv2.line(img, (cx - 220, cy - 60), (cx + 140, cy - 60), (235, 215, 180), 6)
    elif label == "organik":  # sisa buah
        cv2.circle(img, (cx - 40, cy), 150, (25, 30, 120), -1)
        cv2.ellipse(img, (cx + 140, cy + 40), (120, 60), 20, 0, 360, (70, 215, 245), -1)
        cv2.ellipse(img, (cx + 10, cy - 165), (55, 20), -30, 0, 360, (40, 140, 60), -1)
        cv2.circle(img, (cx - 90, cy - 50), 35, (100, 130, 230), -1)
    else:  # benda yang tidak jelas
        pts = np.array([[cx - 250, cy + 120], [cx - 60, cy - 170], [cx + 190, cy - 110], [cx + 250, cy + 140]])
        cv2.fillPoly(img, [pts], (150, 158, 150))
        cv2.line(img, (cx - 170, cy + 60), (cx + 170, cy - 40), (50, 50, 50), 14)
    return img


def _fit_onto(photo: np.ndarray, bg: np.ndarray) -> np.ndarray:
    img = bg.copy()
    h, w = photo.shape[:2]
    s = min(360 / h, 440 / w)
    photo = cv2.resize(photo, (int(w * s), int(h * s)))
    h, w = photo.shape[:2]
    y0, x0 = (FRAME_H - h) // 2, (FRAME_W - w) // 2
    img[y0:y0 + h, x0:x0 + w] = photo
    return img


class DemoSource(FrameSource):
    """Memutar naskah: latar kosong bergantian dengan benda contoh.

    Foto asli bisa ditaruh di folder demo/ dengan nama diawali 'organik' atau 'non_organik'.
    Tanpa foto, dipakai gambar sintetis sederhana.
    """

    def __init__(self, folder: Path | None, fps: float = 20.0):
        super().__init__()
        self.period = 1.0 / fps
        self.bg = _desk_background()
        self.frames: dict[str, list[np.ndarray]] = {}
        photos = 0
        if folder and folder.is_dir():
            for p in sorted(folder.iterdir()):
                if p.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
                    continue
                name = p.stem.lower()
                label = "non_organik" if name.startswith("non") else "organik" if name.startswith("organik") else "ragu"
                im = cv2.imread(str(p))
                if im is not None:
                    self.frames.setdefault(label, []).append(_fit_onto(im, self.bg))
                    photos += 1
        for label in ("non_organik", "organik", "ragu"):
            self.frames.setdefault(label, [_draw_synthetic(label, self.bg)])
        self.cycle = sum(d for d, *_ in DEMO_SCRIPT)
        self._t0 = time.monotonic()
        self._rounds: dict[str, int] = {}
        self.detail = f"Mode demo · {photos} foto dari folder demo/" if photos else "Mode demo · gambar sintetis"

    def _segment(self):
        t = (time.monotonic() - self._t0) % self.cycle
        rnd = int((time.monotonic() - self._t0) // self.cycle)
        for dur, label, p in DEMO_SCRIPT:
            if t < dur:
                return label, p, rnd
            t -= dur
        return None, None, rnd

    def scripted_probs(self) -> dict[str, float] | None:
        label, p, _ = self._segment()
        if label is None or p is None:
            return None
        rng = np.random.default_rng()
        p = float(np.clip(p + rng.normal(0, 0.01), 0.01, 0.99))
        return {"non_organik": p, "organik": 1.0 - p}

    def run(self) -> None:
        self.status = "ok"
        rng = np.random.default_rng(1)
        while self._running:
            label, _, rnd = self._segment()
            if label is None:
                frame = self.bg
            else:
                options = self.frames[label]
                frame = options[rnd % len(options)]
            noise = rng.integers(-2, 3, frame.shape, dtype=np.int16)
            self._publish(np.clip(frame.astype(np.int16) + noise, 0, 255).astype(np.uint8))
            time.sleep(self.period)
