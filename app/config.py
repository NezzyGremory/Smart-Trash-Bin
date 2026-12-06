"""Pengaturan yang bisa diubah saat berjalan, divalidasi dan disimpan ke config.json."""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

log = logging.getLogger(__name__)

# Firmware (tong_esp32.ino) menutup sendiri setelah LAMA_BUKA. Backend juga mengirim '0' tepat
# pada lama_buka_s, jadi lama buka tetap benar walau firmware lama (7 s) belum di-upload ulang.
LAMA_BUKA_FIRMWARE_S = 3.5


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ambang_keyakinan: float = Field(0.80, ge=0.50, le=0.99)
    jumlah_frame: int = Field(5, ge=1, le=30)
    ambang_gerak: float = Field(12.0, ge=1.0, le=100.0)     # hanya dipakai bila model tanpa kelas 'kosong'
    lama_buka_s: float = Field(3.5, ge=1.0, le=10.0)
    lama_jeda_s: float = Field(5.0, ge=1.0, le=60.0)        # dihitung sejak tutup mulai terbuka
    mode: Literal["otomatis", "manual"] = "otomatis"
    port_serial: str = Field("COM6", pattern=r"^(COM\d{1,3}|/dev/tty[\w.\-]+)$")

    @model_validator(mode="after")
    def _bulatkan(self) -> "Settings":
        self.ambang_keyakinan = round(self.ambang_keyakinan, 2)
        self.ambang_gerak = round(self.ambang_gerak, 1)
        self.lama_jeda_s = round(self.lama_jeda_s, 1)
        self.lama_buka_s = round(self.lama_buka_s, 1)
        if self.lama_jeda_s < self.lama_buka_s:
            raise ValueError(f"Lama jeda tidak boleh lebih pendek dari lama buka ({self.lama_buka_s} s).")
        return self


class ConfigStore:
    """Menyimpan Settings di memori dan di file. Aman dipakai dari banyak thread."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._settings = self._load()

    def _load(self) -> Settings:
        if not self.path.exists():
            return Settings()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return Settings(**data)
        except (OSError, ValueError, ValidationError) as exc:
            log.warning("config.json tidak valid (%s), memakai nilai bawaan.", exc)
            return Settings()

    def get(self) -> Settings:
        with self._lock:
            return self._settings.model_copy()

    def update(self, changes: dict) -> Settings:
        """Validasi perubahan sebagian. Melempar ValidationError kalau ada nilai di luar rentang."""
        with self._lock:
            merged = {**self._settings.model_dump(), **changes}
            new = Settings(**merged)
            self._settings = new
            self._save(new)
            return new.model_copy()

    def _save(self, s: Settings) -> None:
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(s.model_dump(), indent=2), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            log.error("Gagal menyimpan %s: %s", self.path, exc)


def limits() -> dict:
    """Rentang tiap pengaturan, untuk atribut min/max di formulir UI."""
    out = {}
    for name, field in Settings.model_fields.items():
        lo = hi = None
        for m in field.metadata:
            lo = getattr(m, "ge", lo)
            hi = getattr(m, "le", hi)
        if lo is not None:
            out[name] = {"min": lo, "max": hi}
    return out
