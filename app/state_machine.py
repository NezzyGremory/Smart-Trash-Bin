"""State machine tong sampah. Murni: tanpa kamera, tanpa serial, tanpa jam sistem.

Setiap pemanggilan menerima `now` (detik) dan mengembalikan daftar keluaran
(perintah serial dan kejadian) yang dieksekusi oleh engine.

Alur: KOSONG -> MENDETEKSI -> TERBUKA -> JEDA -> KOSONG
      plus ORGANIK_DITOLAK dan RAGU (keyakinan di bawah ambang).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class State(str, Enum):
    KOSONG = "KOSONG"
    MENDETEKSI = "MENDETEKSI"
    TERBUKA = "TERBUKA"
    JEDA = "JEDA"
    ORGANIK_DITOLAK = "ORGANIK_DITOLAK"
    RAGU = "RAGU"


KOSONG_LABEL = "kosong"   # kelas opsional pada model buatan sendiri
NON_ORGANIK = "non_organik"
ORGANIK = "organik"


@dataclass(frozen=True)
class Command:
    char: str  # 'O', '1', atau '0'


@dataclass(frozen=True)
class Event:
    hasil: str          # "non_organik", "organik", atau "-" untuk aksi manual
    keyakinan: float | None
    aksi: str           # kode aksi: buka_otomatis, tidak_dibuka_manual, ditolak, buka_manual, tutup_manual


@dataclass
class Params:
    ambang_keyakinan: float = 0.80
    jumlah_frame: int = 5
    lama_jeda_s: float = 5.0
    lama_buka_s: float = 3.5
    otomatis: bool = True


@dataclass
class Counters:
    non_organik: int = 0
    organik_ditolak: int = 0
    pembukaan: int = 0


@dataclass
class TrashBinFSM:
    params: Params = field(default_factory=Params)
    state: State = State.KOSONG
    label: str | None = None
    confidence: float = 0.0
    probs: dict[str, float] = field(default_factory=dict)
    streak: int = 0
    streak_label: str | None = None
    lid_open: bool = False
    held_open: bool = False        # dibuka dengan '1': tidak menutup sendiri
    opened_at: float | None = None
    counters: Counters = field(default_factory=Counters)
    outbox: list = field(default_factory=list)   # perintah yang timbul karena waktu (tutup otomatis)
    _latched: str | None = None    # label yang sudah dicatat untuk benda yang sedang terlihat

    # ------------------------------------------------------------------ input

    def step(self, now: float, changed: bool, probs: dict[str, float] | None) -> list:
        """Satu frame. `changed` = gambar berbeda dari latar. `probs` = hasil model atau None."""
        out: list = []
        self._tick(now)

        if probs:
            self.probs = dict(probs)
            self.label, self.confidence = max(probs.items(), key=lambda kv: kv[1])
        elif not changed:
            self.label, self.confidence, self.probs = None, 0.0, {}

        if self.state in (State.TERBUKA, State.JEDA):
            self._reset_streak()
            return out

        if not changed or not probs or self.label == KOSONG_LABEL:
            self.state = State.KOSONG
            self._reset_streak()
            self._latched = None
            return out

        if self.confidence < self.params.ambang_keyakinan:
            self.state = State.RAGU
            self._reset_streak()
            return out

        if self.label == self.streak_label:
            self.streak = min(self.streak + 1, self.params.jumlah_frame)
        else:
            self.streak_label, self.streak = self.label, 1
            if self._latched != self.label:
                self._latched = None

        if self.streak < self.params.jumlah_frame:
            self.state = State.MENDETEKSI
            return out

        if self.label == NON_ORGANIK:
            if self.params.otomatis:
                out.append(Command("O"))
                out.append(Event(NON_ORGANIK, self.confidence, "buka_otomatis"))
                self.counters.non_organik += 1
                self.counters.pembukaan += 1
                self._open(now, manual=False)
            else:
                self.state = State.MENDETEKSI
                if self._latched != NON_ORGANIK:
                    self._latched = NON_ORGANIK
                    self.counters.non_organik += 1
                    out.append(Event(NON_ORGANIK, self.confidence, "tidak_dibuka_manual"))
        elif self.label == ORGANIK:
            self.state = State.ORGANIK_DITOLAK
            if self._latched != ORGANIK:
                self._latched = ORGANIK
                self.counters.organik_ditolak += 1
                out.append(Event(ORGANIK, self.confidence, "ditolak"))
        else:
            self.state = State.RAGU
        return out

    def drain(self) -> list:
        """Ambil perintah yang tertunda (aman dipanggil kapan saja)."""
        out, self.outbox = self.outbox, []
        return out

    def tick(self, now: float) -> None:
        """Maju waktu tanpa frame baru (misalnya saat kamera mati)."""
        self._tick(now)

    def manual_open(self, now: float) -> list:
        self._open(now, manual=True)
        self.counters.pembukaan += 1
        return [Command("1"), Event("-", None, "buka_manual")]

    def manual_close(self, now: float) -> list:
        self._after_close(now)
        return [Command("0"), Event("-", None, "tutup_manual")]

    def lid_reported(self, now: float, is_open: bool) -> None:
        """Balasan ESP32 ("TERBUKA"/"TERTUTUP") adalah sumber kebenaran posisi tutup."""
        if not is_open and self.lid_open:
            self._after_close(now)
        elif is_open and not self.lid_open:
            self._open(now, manual=True)

    def set_mode(self, otomatis: bool) -> None:
        self.params.otomatis = otomatis
        self._reset_streak()

    def reset_detection(self) -> None:
        """Dipanggil saat latar kosong direkam ulang."""
        self._reset_streak()
        self._latched = None
        if self.state not in (State.TERBUKA, State.JEDA):
            self.state = State.KOSONG

    # ------------------------------------------------------------- keluaran UI

    def countdown(self, now: float) -> float | None:
        """Sisa detik sampai tutup menutup sendiri, None kalau tidak berlaku."""
        if self.state == State.TERBUKA and not self.held_open and self.opened_at is not None:
            return max(0.0, self.opened_at + self.params.lama_buka_s - now)
        return None

    def cooldown(self, now: float) -> float | None:
        if self.state == State.JEDA and self.opened_at is not None:
            return max(0.0, self.opened_at + self.params.lama_jeda_s - now)
        return None

    # ----------------------------------------------------------------- privat

    def _open(self, now: float, manual: bool) -> None:
        self.state = State.TERBUKA
        self.lid_open = True
        self.held_open = manual
        self.opened_at = now
        self._reset_streak()

    def _after_close(self, now: float) -> None:
        was_auto = self.state == State.TERBUKA and not self.held_open
        self.lid_open = False
        self.held_open = False
        self._reset_streak()
        if was_auto and self.opened_at is not None and now < self.opened_at + self.params.lama_jeda_s:
            self.state = State.JEDA
        elif self.state in (State.TERBUKA, State.JEDA):
            self.state = State.KOSONG
            self.opened_at = None

    def _tick(self, now: float) -> None:
        if self.state == State.TERBUKA and not self.held_open and self.opened_at is not None:
            if now >= self.opened_at + self.params.lama_buka_s:
                self.lid_open = False
                self.state = State.JEDA
                self.outbox.append(Command("0"))   # tutup tepat waktu, tidak bergantung firmware
        if self.state == State.JEDA and self.opened_at is not None:
            if now >= self.opened_at + self.params.lama_jeda_s:
                self.state = State.KOSONG
                self.opened_at = None
                self._latched = None

    def _reset_streak(self) -> None:
        self.streak = 0
        self.streak_label = None
