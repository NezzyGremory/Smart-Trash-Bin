"""Menyatukan kamera, model, ESP32, state machine, dan riwayat CSV."""
from __future__ import annotations

import csv
import logging
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from .camera import FrameSource, _FpsMeter
from .config import ConfigStore, Settings
from .detector import Detection, crop_box, nama_id, pick_best, prior_from_name
from .serial_link import SerialLink
from .state_machine import Command, Event, Params, TrashBinFSM

log = logging.getLogger(__name__)

AKSI_TEKS = {
    "buka_otomatis": "buka otomatis",
    "tidak_dibuka_manual": "tidak dibuka (mode manual)",
    "ditolak": "ditolak",
    "buka_manual": "buka manual",
    "tutup_manual": "tutup manual",
}
CSV_HEADER = ["waktu", "hasil", "keyakinan", "aksi"]
BG_WARMUP_S = 1.5       # beri waktu auto-exposure kamera sebelum merekam latar
BG_STABLE_FRAMES = 10   # latar baru direkam kalau gambar tidak bergoyang sebanyak ini
SMOOTH_FRAMES = 3       # probabilitas dirata-rata sebanyak ini frame terakhir
COL_NON, COL_ORG, COL_IDLE = (147, 191, 111), (58, 164, 224), (140, 136, 122)   # BGR: hijau / amber / abu
# Benda berwarna api yang sudah dikenali YOLO tidak dihitung sebagai nyala api


def motion_score(gray: np.ndarray, background: np.ndarray) -> float:
    """Rata-rata selisih absolut (0-255) antara frame dan latar kosong. Dipakai hanya bila model tanpa kelas 'kosong'."""
    return float(cv2.absdiff(gray, background.astype(np.uint8) if background.dtype != np.uint8 else background).mean())


def smooth_probs(history) -> dict[str, float] | None:
    """Rata-rata probabilitas beberapa frame terakhir: satu frame yang aneh tidak mengubah keputusan."""
    items = [h for h in history if h]
    if not items:
        return None
    keys = items[0].keys()
    return {k: sum(h.get(k, 0.0) for h in items) / len(items) for k in keys}


def prep_gray(frame: np.ndarray) -> np.ndarray:
    small = cv2.resize(frame, (160, 120), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    return cv2.GaussianBlur(gray, (5, 5), 0)


class HistoryLog:
    def __init__(self, path: Path, keep: int = 200):
        self.path = path
        self.items: deque[dict] = deque(maxlen=keep)
        self.seq = 0
        self._lock = threading.Lock()

    def add(self, hasil: str, keyakinan: float | None, aksi: str) -> dict:
        with self._lock:
            self.seq += 1
            item = {
                "seq": self.seq,
                "waktu": datetime.now().isoformat(timespec="seconds"),
                "hasil": hasil,
                "keyakinan": None if keyakinan is None else round(keyakinan, 4),
                "aksi": aksi,
            }
            self.items.append(item)
            self._append_csv(item)
            return item

    def since(self, seq: int) -> list[dict]:
        with self._lock:
            return [i for i in self.items if i["seq"] > seq]

    def _append_csv(self, item: dict) -> None:
        try:
            new = not self.path.exists() or self.path.stat().st_size == 0
            with self.path.open("a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(CSV_HEADER)
                k = "" if item["keyakinan"] is None else f"{item['keyakinan']:.4f}"
                w.writerow([item["waktu"], item["hasil"], k, item["aksi"]])
        except OSError as exc:
            # riwayat.csv dibuka Excel (terkunci) tidak boleh menghentikan sistem
            log.error("Gagal menulis %s: %s", self.path, exc)


class Engine:
    def __init__(self, config: ConfigStore, source: FrameSource, classifier, serial_mode: str,
                 history_path: Path, demo: bool = False, detector=None):
        self.config = config
        self.detector = detector      # YOLO COCO: gerbang + penentu benda umum. None = model latihan saja (--no-yolo)
        self.objects: list[Detection] = []
        self.target: Detection | None = None
        self._huge_motion = 0
        self._hist: deque = deque(maxlen=SMOOTH_FRAMES)
        self._prev_gray: np.ndarray | None = None
        self._stable = 0
        self.source = source
        self.classifier = classifier
        self.demo = demo
        s = config.get()
        self.fsm = TrashBinFSM(params=self._params(s))
        self.serial = SerialLink(s.port_serial, serial_mode, on_line=self._on_serial_line)
        self.history = HistoryLog(history_path)
        self._lock = threading.RLock()
        self._running = True
        self._background: np.ndarray | None = None
        self._bg_request = True
        self._first_frame_at: float | None = None
        self.motion = 0.0
        self.infer_meter = _FpsMeter()
        self.last_serial_line = ""
        self._jpeg_cache: tuple[int, bytes] | None = None
        self._thread = threading.Thread(target=self._loop, daemon=True, name="inferensi")

    @staticmethod
    def _params(s: Settings) -> Params:
        return Params(ambang_keyakinan=s.ambang_keyakinan, jumlah_frame=s.jumlah_frame,
                      lama_jeda_s=s.lama_jeda_s, lama_buka_s=s.lama_buka_s,
                      otomatis=s.mode == "otomatis")

    # ---------------------------------------------------------------- siklus

    def start(self) -> None:
        threading.Thread(target=self.classifier.load, daemon=True, name="muat-model").start()
        if self.detector is not None:
            threading.Thread(target=self.detector.load, daemon=True, name="muat-detektor").start()
        self.source.start()
        self.serial.start()
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self.source.stop()
        self.serial.stop()

    def _loop(self) -> None:
        last_id = 0
        while self._running:
            frame, fid = self.source.latest()
            now = time.monotonic()
            if frame is None or fid == last_id:
                with self._lock:
                    self.fsm.tick(now)
                self._drain()
                time.sleep(0.005)
                continue
            last_id = fid
            try:
                self._process(frame, now)
            except Exception:
                log.exception("Kesalahan saat memproses frame")
                time.sleep(0.2)

    def _drain(self) -> None:
        with self._lock:
            out = self.fsm.drain()
        if out:
            self._execute(out)

    def _process(self, frame: np.ndarray, now: float) -> None:
        gray = prep_gray(frame)
        self._maybe_record_background(gray, now)
        if self.detector is not None:
            changed, probs = self._gate_yolo(frame)
        else:
            changed, probs = self._decide_input(frame, gray)
        with self._lock:
            outputs = self.fsm.step(now, changed, probs)
        self._execute(outputs)
        self._drain()

    def _maybe_record_background(self, gray: np.ndarray, now: float) -> None:
        """Rekam latar kosong hanya setelah gambar stabil (bukan layar hitam saat kamera baru menyala)."""
        if self._first_frame_at is None:
            self._first_frame_at = now
        if self._prev_gray is not None and self._prev_gray.shape == gray.shape:
            wobble = float(cv2.absdiff(gray, self._prev_gray).mean())
            self._stable = self._stable + 1 if wobble < 2.0 else 0
        self._prev_gray = gray
        if self._bg_request and now - self._first_frame_at >= BG_WARMUP_S and self._stable >= BG_STABLE_FRAMES:
            self._background = gray
            self._bg_request = False
            self._huge_motion = 0
            with self._lock:
                self.fsm.reset_detection()
            log.info("Latar kosong direkam")

    @property
    def model_has_kosong(self) -> bool:
        """Model 3 kelas (ada 'kosong') memutuskan sendiri apakah ada sampah."""
        return self.classifier.ready and "kosong" in self.classifier.names.values()

    def _gate_yolo(self, frame: np.ndarray):
        """YOLO melihat benda? Nama yang dikenal menentukan langsung; selain itu potongannya dinilai model."""
        if not self.detector.ready:
            self.objects, self.target = [], None
            return False, None
        dets = []
        for d in self.detector.detect(frame):
            prior = prior_from_name(d.name, d.conf)
            dets.append(Detection(d.name, d.conf, d.box, prior, "nama" if prior else ""))
        best = pick_best(dets)
        if best is not None and best.probs is None and self.classifier.ready:
            crop = crop_box(frame, best.box)
            if crop.size:
                probs = self.classifier.predict(crop)
                self.infer_meter.tick()
                dets = [Detection(d.name, d.conf, d.box, probs, "model") if d is best else d for d in dets]
                best = next(d for d in dets if d.box == best.box and d.name == best.name)
        self.objects, self.target = dets, best
        if best is None or best.probs is None:
            return False, None
        return True, best.probs

    def _decide_input(self, frame: np.ndarray, gray: np.ndarray):
        """Kembalikan (ada_benda, probabilitas). Yang menilai selalu model hasil latihan, pada seluruh frame."""
        if not self.classifier.ready:
            return False, None
        if self.model_has_kosong:
            probs = self.classifier.predict(frame)
            self.infer_meter.tick()
            self._hist.append(probs)
            return True, smooth_probs(self._hist)
        # Model 2 kelas (tanpa 'kosong'): butuh latar kosong untuk tahu kapan ada benda.
        if self._bg_request:          # menunggu gambar stabil untuk merekam latar baru
            self._hist.clear()
            return False, None
        bg = self._background
        if bg is None or bg.shape != gray.shape:
            return False, None
        self.motion = motion_score(gray, bg)
        s = self.config.get()
        self._huge_motion = self._huge_motion + 1 if self.motion > 100 else 0
        if self._huge_motion > 40:   # seluruh gambar berubah terus: kamera/cahaya berganti, bukan benda
            log.warning("Seluruh gambar berubah terus (gerak %.0f). Latar direkam ulang.", self.motion)
            self.reset_background()
            self._hist.clear()
            return False, None
        if self.motion <= s.ambang_gerak:
            self._hist.clear()
            return False, None
        probs = self.classifier.predict(frame)
        self.infer_meter.tick()
        self._hist.append(probs)
        return True, smooth_probs(self._hist)

    # --------------------------------------------------------------- keluaran

    def _execute(self, outputs: list) -> None:
        note = ""
        for o in outputs:
            if isinstance(o, Command):
                if self.serial.mode == "off":
                    note = " · tanpa ESP32"
                elif not self.serial.send(o.char):
                    note = " · GAGAL: ESP32 tidak tersambung"
                    log.warning("Perintah %r tidak terkirim: ESP32 tidak tersambung", o.char)
            elif isinstance(o, Event):
                self.history.add(o.hasil, o.keyakinan, AKSI_TEKS.get(o.aksi, o.aksi) + note)

    def _on_serial_line(self, line: str) -> None:
        self.last_serial_line = line
        up = line.strip().upper()
        if up in ("TERBUKA", "TERTUTUP"):
            with self._lock:
                self.fsm.lid_reported(time.monotonic(), up == "TERBUKA")

    # ----------------------------------------------------------------- kontrol

    def open_lid(self) -> None:
        with self._lock:
            out = self.fsm.manual_open(time.monotonic())
        self._execute(out)

    def close_lid(self) -> None:
        with self._lock:
            out = self.fsm.manual_close(time.monotonic())
        self._execute(out)

    def training_image(self, label: str) -> np.ndarray:
        """Gambar untuk dataset: seluruh frame, persis yang dinilai model saat berjalan."""
        frame, _ = self.source.latest()
        if frame is None:
            raise ValueError("Tidak ada gambar dari kamera")
        return frame.copy()

    def reset_background(self) -> None:
        self._bg_request = True
        self._stable = 0
        self._first_frame_at = time.monotonic() - BG_WARMUP_S  # rekam begitu gambar stabil

    def apply_settings(self, s: Settings) -> None:
        with self._lock:
            mode_changed = self.fsm.params.otomatis != (s.mode == "otomatis")
            self.fsm.params = self._params(s)
            if mode_changed:
                self.fsm.set_mode(s.mode == "otomatis")
        self.serial.set_port(s.port_serial)

    # ------------------------------------------------------------------ video

    def jpeg(self) -> tuple[int, bytes | None]:
        frame, fid = self.source.latest()
        if frame is None:
            return 0, None
        cache = self._jpeg_cache
        if cache and cache[0] == fid:
            return cache
        img = frame
        objs = list(self.objects)
        if objs:
            img = frame.copy()
            thr = self.config.get().ambang_keyakinan
            for d in objs:
                x1, y1, x2, y2 = d.box
                lead = max(d.probs, key=d.probs.get) if d.probs else None
                if lead == "organik" and d.probs[lead] >= thr:
                    col, tag = COL_ORG, "organik"
                elif lead == "non_organik" and d.probs[lead] >= thr:
                    col, tag = COL_NON, "non-organik"
                else:
                    col, tag = COL_IDLE, "ragu"
                text = f"{nama_id(d.name)} {d.conf * 100:.0f}%" + (f" > {tag}" if d is self.target else "")
                cv2.rectangle(img, (x1, y1), (x2, y2), col, 3 if d is self.target else 1)
                (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
                ty = y1 - 4 if y1 > th + 8 else y1 + th + 6
                cv2.rectangle(img, (x1, ty - th - 4), (x1 + tw + 8, ty + 4), (20, 19, 15), -1)
                cv2.putText(img, text, (x1 + 4, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.55, col, 1, cv2.LINE_AA)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            return fid, None
        self._jpeg_cache = (fid, buf.tobytes())
        return self._jpeg_cache

    # ---------------------------------------------------------------- snapshot

    def snapshot(self) -> dict:
        now = time.monotonic()
        s = self.config.get()
        with self._lock:
            f = self.fsm
            f.tick(now)  # transisi waktu tidak menunggu frame berikutnya (perintah '0' diambil oleh _loop)
            fsm = {
                "state": f.state.value,
                "label": f.label,
                "confidence": round(f.confidence, 4),
                "probs": {k: round(v, 4) for k, v in f.probs.items()},
                "streak": f.streak,
                "streak_label": f.streak_label,
                "needed": f.params.jumlah_frame,
                "lid_open": f.lid_open,
                "held_open": f.held_open,
                "countdown": f.countdown(now),
                "cooldown": f.cooldown(now),
                "counters": vars(f.counters).copy(),
            }
        cam, clf, ser = self.source, self.classifier, self.serial
        return {
            "type": "state",
            **fsm,
            "mode": s.mode,
            "ambang_keyakinan": s.ambang_keyakinan,
            "lama_buka_s": s.lama_buka_s,
            "lama_jeda_s": s.lama_jeda_s,
            "gate": "yolo" if self.detector is not None else "model" if self.model_has_kosong else "gerak",
            "objek": None if self.target is None else {"name": nama_id(self.target.name), "conf": round(self.target.conf, 3),
                                                       "sumber": self.target.source},
            "objek_jumlah": len(self.objects),
            "motion": round(self.motion, 1),
            "ambang_gerak": s.ambang_gerak,
            "background_ready": self._background is not None and not self._bg_request,
            "demo": self.demo,
            "health": {
                "camera": {"status": cam.status, "detail": cam.detail, "fps": round(cam.fps, 1)},
                "model": {"status": clf.status, "detail": clf.detail,
                          "ms": None if clf.last_ms is None else round(clf.last_ms, 1),
                          "fps": round(self.infer_meter.fps, 1)},
                "detector": None if self.detector is None else {
                    "status": self.detector.status, "detail": self.detector.detail,
                    "ms": None if self.detector.last_ms is None else round(self.detector.last_ms, 1)},
                "serial": {"status": ser.status, "detail": ser.detail, "port": ser.port,
                           "mode": ser.mode, "last": self.last_serial_line},
            },
            "event_seq": self.history.seq,
        }
