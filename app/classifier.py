"""Pembungkus model YOLOv8n-cls. Nama kelas dibaca dari model.names."""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)


def normalize_label(name: str) -> str:
    return name.strip().lower().replace("-", "_").replace(" ", "_")


class Classifier:
    def __init__(self, path: Path | None):
        self.path = path
        self.names: dict[int, str] = {}
        self.status = "starting"
        self.detail = ""
        self.last_ms: float | None = None
        self._model = None
        self._lock = threading.Lock()  # model tidak dipanggil dari dua thread sekaligus

    @property
    def ready(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        if self.path is None or not self.path.exists():
            self.status = "error"
            self.detail = "File model best.pt tidak ditemukan di folder proyek. Salin best.pt atau pakai --model <path>."
            log.error(self.detail)
            return
        try:
            from ultralytics import YOLO
        except ImportError:
            self.status = "error"
            self.detail = "Paket ultralytics belum terpasang. Jalankan: pip install ultralytics"
            log.error(self.detail)
            return
        try:
            model = YOLO(str(self.path))
            if model.task != "classify":
                raise ValueError(f"model bertugas '{model.task}', bukan klasifikasi")
            self.names = {int(k): normalize_label(v) for k, v in model.names.items()}
            model.predict(np.zeros((224, 224, 3), np.uint8), imgsz=224, verbose=False)  # pemanasan
            self._model = model
            self.status = "ok"
            self.detail = f"{self.path.name} · kelas: {', '.join(self.names.values())}"
            log.info("Model dimuat: %s", self.detail)
        except Exception as exc:  # file rusak, versi tidak cocok, dll.
            self.status = "error"
            self.detail = f"Gagal memuat {self.path.name}: {exc}"
            log.exception("Gagal memuat model")

    def predict(self, frame_bgr: np.ndarray) -> dict[str, float] | None:
        if self._model is None:
            return None
        with self._lock:
            t0 = time.perf_counter()
            res = self._model.predict(frame_bgr, imgsz=224, verbose=False)[0]
            self.last_ms = (time.perf_counter() - t0) * 1000
        data = res.probs.data.tolist()
        return {self.names[i]: float(p) for i, p in enumerate(data)}


class SimulatedClassifier:
    """Hanya untuk --demo --sim-model: probabilitas diambil dari naskah demo, bukan dari model."""

    status = "sim"
    detail = "Simulasi: probabilitas berasal dari naskah demo, bukan dari best.pt"
    names = {0: "non_organik", 1: "organik"}
    ready = True
    last_ms = 0.0

    def __init__(self, source):
        self.source = source

    def load(self) -> None:
        pass

    def predict(self, frame_bgr) -> dict[str, float] | None:
        t0 = time.perf_counter()
        probs = self.source.scripted_probs()
        self.last_ms = (time.perf_counter() - t0) * 1000
        return probs


def training_history(path: Path | None) -> dict | None:
    """Kurva per epoch yang disimpan Ultralytics di dalam checkpoint (train_results)."""
    if path is None or not path.exists():
        return None
    try:
        import torch
        ckpt = torch.load(str(path), map_location="cpu", weights_only=False)
        tr = ckpt.get("train_results")
        if not isinstance(tr, dict) or "epoch" not in tr:
            return None
        pick = {
            "epoch": "epoch",
            "train_loss": "train/loss",
            "val_loss": "val/loss",
            "val_acc": "metrics/accuracy_top1",
        }
        out = {k: [float(x) for x in tr[v]] for k, v in pick.items() if v in tr}
        args = ckpt.get("train_args") or {}
        out["args"] = {k: args.get(k) for k in ("model", "epochs", "imgsz", "batch")}
        return out
    except Exception:
        log.exception("Tidak bisa membaca riwayat training dari checkpoint")
        return None
