"""Smart Trash Bin: kamera + YOLOv8n-cls + ESP32 + dashboard web lokal.

    python run.py --port COM6          # alat lengkap
    python run.py --no-serial          # tanpa ESP32
    python run.py --demo               # tanpa kamera, memutar gambar contoh
"""
from __future__ import annotations

import argparse
import logging
import socket
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def find_model(arg: str | None) -> Path | None:
    if arg:
        p = Path(arg)
        return p if p.is_absolute() else ROOT / p
    for name in ("model_sendiri.pt", "best.pt", "best 1.pt"):
        if (ROOT / name).exists():
            return ROOT / name
    return None


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Dashboard lokal Smart Trash Bin")
    ap.add_argument("--port", help="Port serial ESP32, misalnya COM6 (bawaan: dari config.json, awalnya COM6)")
    ap.add_argument("--cam", type=int, default=0, help="Indeks webcam (bawaan 0)")
    ap.add_argument("--model", help="Path file model (bawaan: best.pt di folder proyek)")
    ap.add_argument("--no-yolo", action="store_true",
                    help="Tanpa YOLO: hanya model latihan yang menilai seluruh gambar")
    ap.add_argument("--no-serial", action="store_true", help="Jalan tanpa ESP32")
    ap.add_argument("--mock-serial", action="store_true", help="Pakai ESP32 tiruan (untuk tes tanpa alat)")
    ap.add_argument("--demo", nargs="?", const="demo", metavar="FOLDER",
                    help="Tanpa kamera: putar gambar contoh dari FOLDER (bawaan demo/)")
    ap.add_argument("--sim-model", action="store_true",
                    help="Hanya dengan --demo: probabilitas dari naskah demo, bukan dari model")
    ap.add_argument("--http-port", type=int, default=8000, help="Port dashboard (bawaan 8000)")
    ap.add_argument("--no-browser", action="store_true", help="Jangan buka browser otomatis")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
    log = logging.getLogger("run")

    if args.sim_model and not args.demo:
        ap.error("--sim-model hanya boleh dipakai bersama --demo")
    if args.no_serial and args.mock_serial:
        ap.error("pilih salah satu: --no-serial atau --mock-serial")

    try:
        import uvicorn
        from app.camera import DemoSource, WebcamSource
        from app.classifier import Classifier, SimulatedClassifier
        from app.config import ConfigStore
        from app.engine import Engine
        from app.server import create_app
        from app.serial_link import PORT_RE
    except ImportError as exc:
        print(f"Paket belum terpasang: {exc.name}\nJalankan: pip install -r requirements.txt", file=sys.stderr)
        return 1

    if not port_free(args.http_port):
        print(f"Port {args.http_port} sudah dipakai (dashboard lain masih jalan?). "
              f"Tutup dulu, atau pakai --http-port {args.http_port + 1}", file=sys.stderr)
        return 1

    config = ConfigStore(ROOT / "config.json")
    if args.port:
        port = args.port.upper() if args.port.lower().startswith("com") else args.port
        if not PORT_RE.match(port):
            ap.error(f"format port tidak dikenal: {args.port} (contoh: COM6)")
        config.update({"port_serial": port})

    if args.demo:
        source = DemoSource(ROOT / args.demo)
    else:
        source = WebcamSource(args.cam)

    model_path = find_model(args.model)
    if model_path and model_path.name not in ("best.pt",):
        log.info("Memakai model %s", model_path.name)
    classifier = SimulatedClassifier(source) if args.sim_model else Classifier(model_path)

    serial_mode = "off" if args.no_serial else "mock" if args.mock_serial else "real"
    detector = None
    if not args.demo and not args.no_yolo:
        from app.detector import Detector
        detector = Detector(ROOT / "yolov8n.pt")
    engine = Engine(config, source, classifier, serial_mode, ROOT / "riwayat.csv", demo=bool(args.demo),
                    detector=detector)
    engine.start()

    app = create_app(engine, args.http_port, model_path)
    url = f"http://127.0.0.1:{args.http_port}"
    log.info("Dashboard: %s  (Ctrl+C untuk berhenti)", url)
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    try:
        # Hanya 127.0.0.1: dashboard tidak bisa diakses dari komputer lain.
        uvicorn.run(app, host="127.0.0.1", port=args.http_port, log_level="warning")
    finally:
        engine.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
