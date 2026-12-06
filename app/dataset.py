"""Foto latih buatan sendiri, diambil dari kamera yang sama dengan yang dipakai alat."""
from __future__ import annotations

import itertools
import re
import threading
import time
from pathlib import Path

import cv2
import numpy as np

LABELS = ("kosong", "organik", "non_organik")
MIN_PER_CLASS = 30           # di bawah ini pelatihan ditolak
RECOMMENDED = 80
_BAD = re.compile(r"[^a-z0-9-]")


def clean_tag(tag: str) -> str:
    """Catatan jenis benda (kardus, plastik, hp). Hanya huruf kecil, angka, strip."""
    return _BAD.sub("-", (tag or "").strip().lower().replace("_", "-").replace(" ", "-"))[:24].strip("-")


class Dataset:
    def __init__(self, root: Path):
        self.root = root
        self._lock = threading.Lock()
        self._seq = itertools.count(1)

    def save(self, label: str, tag: str, frame: np.ndarray) -> Path:
        if label not in LABELS:
            raise ValueError(f"Kelas harus salah satu dari: {', '.join(LABELS)}")
        folder = self.root / label
        name = f"{clean_tag(tag) or 'foto'}_{int(time.time() * 1000)}_{next(self._seq)}.jpg"
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
        if not ok:
            raise ValueError("Frame tidak bisa disimpan")
        with self._lock:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / name
            path.write_bytes(buf.tobytes())
        return path

    def counts(self) -> dict:
        out = {}
        for label in LABELS:
            folder = self.root / label
            files = sorted(folder.glob("*.jpg")) if folder.is_dir() else []
            tags: dict[str, int] = {}
            for f in files:
                t = f.name.split("_")[0]
                tags[t] = tags.get(t, 0) + 1
            out[label] = {"total": len(files), "tags": tags}
        return out

    def ready(self) -> bool:
        return all(v["total"] >= MIN_PER_CLASS for v in self.counts().values())
