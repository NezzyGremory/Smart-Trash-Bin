"""Koneksi USB serial ke ESP32 (tong_esp32.ino) dengan sambung ulang otomatis.

Hanya karakter 'O', '1', dan '0' yang boleh dikirim.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Callable

log = logging.getLogger(__name__)

ALLOWED = frozenset("O10")
BAUD = 115200
RESET_WAIT_S = 2.0   # ESP32 restart saat port dibuka
RETRY_S = 2.0
LAMA_BUKA_FIRMWARE_S = 3.5

PORT_RE = re.compile(r"^(COM\d{1,3}|/dev/tty[\w.\-]+)$")


def explain_serial_error(port: str, exc: Exception) -> str:
    msg = str(exc)
    low = msg.lower()
    if "access is denied" in low or "permissionerror" in low or "busy" in low or "akses" in low:
        return (f"{port} sedang dipakai program lain. Tutup Serial Monitor / Serial Plotter Arduino IDE "
                f"atau program lain yang membuka {port}.")
    if "filenotfounderror" in low or "could not open port" in low or "no such file" in low or "cannot find" in low:
        return f"{port} tidak ditemukan. Cek kabel USB ESP32, lalu lihat nomor port di Device Manager atau Arduino IDE."
    return f"{port}: {msg}"


class SerialLink(threading.Thread):
    """mode: 'real' (pyserial), 'mock' (ESP32 tiruan di memori), 'off' (tidak dipakai)."""

    def __init__(self, port: str, mode: str = "real", on_line: Callable[[str], None] | None = None):
        super().__init__(daemon=True)
        self.port = port
        self.mode = mode
        self.on_line = on_line or (lambda line: None)
        self.status = "off" if mode == "off" else "connecting"
        self.detail = "ESP32 tidak dipakai (--no-serial)" if mode == "off" else ""
        self._ser = None
        self._lock = threading.Lock()
        self._running = True
        self._port_changed = threading.Event()
        # status tiruan
        self._mock_auto_until: float | None = None
        self._mock_open = False
        self.mock_unplugged = False

    # ----------------------------------------------------------------- publik

    @property
    def connected(self) -> bool:
        return self.status == "ok"

    def send(self, char: str) -> bool:
        if char not in ALLOWED or len(char) != 1:
            raise ValueError(f"Karakter serial tidak diizinkan: {char!r}")
        if self.mode == "off":
            return False
        if self.mode == "mock":
            if not self.connected:
                return False
            self._mock_handle(char)
            return True
        with self._lock:
            ser = self._ser
            if ser is None or not self.connected:
                return False
            try:
                ser.write(char.encode("ascii"))
                ser.flush()
                return True
            except Exception as exc:
                self._drop(exc)
                return False

    def set_port(self, port: str) -> None:
        if not PORT_RE.match(port):
            raise ValueError("Format port tidak dikenal")
        if port == self.port:
            return
        self.port = port
        self._port_changed.set()

    def stop(self) -> None:
        self._running = False

    # ----------------------------------------------------------------- thread

    def run(self) -> None:
        if self.mode == "off":
            return
        if self.mode == "mock":
            self._run_mock()
            return
        import serial  # pyserial

        while self._running:
            if self._ser is None:
                port = self.port
                self._port_changed.clear()
                try:
                    ser = serial.Serial(port, BAUD, timeout=0.2, write_timeout=1)
                except Exception as exc:
                    detail = explain_serial_error(port, exc)
                    if detail != self.detail:
                        log.warning(detail)
                    self.status, self.detail = "error", detail
                    self._port_changed.wait(RETRY_S)
                    continue
                self.status, self.detail = "connecting", f"{port} terbuka, menunggu ESP32 restart"
                time.sleep(RESET_WAIT_S)
                try:
                    ser.reset_input_buffer()
                except Exception:
                    pass
                with self._lock:
                    self._ser = ser
                self.status, self.detail = "ok", f"{port} · {BAUD} baud"
                log.info("ESP32 tersambung di %s", port)
            if self._port_changed.is_set():
                self._drop(None, reason=f"Pindah ke {self.port}")
                continue
            try:
                raw = self._ser.readline()
            except Exception as exc:
                self._drop(exc)
                continue
            if raw:
                line = raw.decode("utf-8", errors="replace").strip()
                if line:
                    log.info("ESP32: %s", line)
                    self.on_line(line)
        self._close()

    def _drop(self, exc: Exception | None, reason: str | None = None) -> None:
        self._close()
        if reason:
            self.status, self.detail = "connecting", reason
        else:
            self.status = "error"
            self.detail = f"{self.port} terputus (kabel dicabut?). Mencoba menyambung ulang tiap {RETRY_S:.0f} detik."
            log.warning("%s (%s)", self.detail, exc)

    def _close(self) -> None:
        with self._lock:
            ser, self._ser = self._ser, None
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass

    # ------------------------------------------------------------------ tiruan

    def _run_mock(self) -> None:
        time.sleep(0.5)
        while self._running:
            if self.mock_unplugged:
                self.status = "error"
                self.detail = f"{self.port} (tiruan) terputus. Mencoba menyambung ulang tiap {RETRY_S:.0f} detik."
                time.sleep(0.2)
                continue
            if self.status != "ok":
                self.status, self.detail = "ok", f"ESP32 tiruan · {self.port}"
                self.on_line("TERTUTUP")
            if self._mock_auto_until and time.monotonic() >= self._mock_auto_until:
                self._mock_auto_until = None
                self._mock_open = False
                self.on_line("TERTUTUP")
            time.sleep(0.05)

    def _mock_handle(self, c: str) -> None:
        # Meniru loop() di tong_esp32.ino
        if c == "O":
            if self._mock_auto_until is None:
                self._mock_open = True
                self._mock_auto_until = time.monotonic() + LAMA_BUKA_FIRMWARE_S
                self.on_line("TERBUKA")
            else:
                self.on_line("O diabaikan, tutup masih terbuka")
        elif c == "1":
            self._mock_auto_until = None
            self._mock_open = True
            self.on_line("TERBUKA")
        elif c == "0":
            self._mock_auto_until = None
            self._mock_open = False
            self.on_line("TERTUTUP")
