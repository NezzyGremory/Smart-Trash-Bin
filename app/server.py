"""HTTP API, video MJPEG, dan WebSocket. Hanya untuk 127.0.0.1."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
from fastapi import FastAPI, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool

from .classifier import training_history
from .config import limits
from .dataset import LABELS, MIN_PER_CLASS, RECOMMENDED, Dataset
from .engine import CSV_HEADER, Engine
from .model_info import TEST_RESULTS

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
MAX_UPLOAD = 10 * 1024 * 1024
FIELD_NAMES = {
    "ambang_keyakinan": "Ambang keyakinan",
    "jumlah_frame": "Jumlah frame",
    "ambang_gerak": "Ambang gerak",
    "lama_jeda_s": "Lama jeda",
    "lama_buka_s": "Lama buka",
    "mode": "Mode",
    "port_serial": "Port serial",
}


def _placeholder_jpeg(text: str) -> bytes:
    img = np.full((480, 640, 3), (22, 20, 22), np.uint8)
    cv2.putText(img, text, (40, 250), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (120, 130, 140), 2, cv2.LINE_AA)
    return cv2.imencode(".jpg", img)[1].tobytes()


def _validation_message(exc: ValidationError) -> list[dict]:
    out = []
    for err in exc.errors():
        field = str(err["loc"][0]) if err["loc"] else "lama_jeda_s"
        name = FIELD_NAMES.get(field, field)
        ctx = err.get("ctx") or {}
        if not err["loc"]:
            msg = err["msg"].removeprefix("Value error, ")
        elif err["type"] == "extra_forbidden":
            msg = f"Pengaturan '{field}' tidak dikenal."
        elif field == "ambang_keyakinan" and ("ge" in ctx or "le" in ctx):
            msg = f"{name} harus di antara 50% dan 99%."
        elif "ge" in ctx or "le" in ctx:
            lim = limits().get(field, {})
            msg = f"{name} harus di antara {lim.get('min')} dan {lim.get('max')}."
        elif err["type"] == "string_pattern_mismatch":
            msg = f"{name} harus berbentuk COM<angka>, misalnya COM6."
        else:
            msg = f"{name}: nilai tidak valid."
        out.append({"field": field, "message": msg})
    return out


class CaptureBody(BaseModel):
    label: str
    tag: str = ""


class ModeBody(BaseModel):
    mode: Literal["otomatis", "manual"]


def create_app(engine: Engine, http_port: int, model_path: Path | None, dataset_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="Smart Trash Bin", docs_url=None, redoc_url=None, openapi_url=None)
    allowed_origins = {f"http://127.0.0.1:{http_port}", f"http://localhost:{http_port}"}
    history_cache: dict = {}
    no_frame = _placeholder_jpeg("Menunggu gambar kamera")

    @app.middleware("http")
    async def same_origin_only(request: Request, call_next):
        # Halaman web lain di laptop yang sama tidak boleh menekan tombol buka/tutup.
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            if origin is not None and origin not in allowed_origins:
                return JSONResponse({"detail": "Origin tidak diizinkan"}, status_code=403)
        return await call_next(request)

    # ------------------------------------------------------------------ video

    @app.get("/video")
    async def video():
        async def gen():
            last = -1
            while True:
                fid, jpg = await run_in_threadpool(engine.jpeg)
                if jpg is None:
                    jpg, fid = no_frame, -2
                    if fid == last:
                        await asyncio.sleep(0.5)
                        continue
                elif fid == last:
                    await asyncio.sleep(0.01)
                    continue
                last = fid
                yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                       + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n")
                await asyncio.sleep(0.03)  # batasi ~30 fps

        return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame",
                                 headers={"Cache-Control": "no-store"})

    @app.get("/api/snapshot.jpg")
    async def snapshot_jpg():
        _, jpg = await run_in_threadpool(engine.jpeg)
        return Response(jpg or no_frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    # -------------------------------------------------------------- websocket

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        origin = socket.headers.get("origin")
        if origin is not None and origin not in allowed_origins:
            await socket.close(code=1008)
            return
        await socket.accept()
        sent_seq = 0
        try:
            await socket.send_json({"type": "history", "items": engine.history.since(0)})
            sent_seq = engine.history.seq
            while True:
                snap = engine.snapshot()
                await socket.send_json(snap)
                if snap["event_seq"] > sent_seq:
                    for item in engine.history.since(sent_seq):
                        await socket.send_json({"type": "event", **item})
                    sent_seq = snap["event_seq"]
                await asyncio.sleep(0.1)
        except (WebSocketDisconnect, RuntimeError):
            pass

    # ---------------------------------------------------------------- kontrol

    @app.get("/api/state")
    async def state():
        return engine.snapshot()

    @app.post("/api/lid/open")
    async def lid_open():
        engine.open_lid()
        return {"ok": True}

    @app.post("/api/lid/close")
    async def lid_close():
        engine.close_lid()
        return {"ok": True}

    @app.post("/api/background/reset")
    async def bg_reset():
        engine.reset_background()
        return {"ok": True}

    @app.post("/api/mode")
    async def set_mode(body: ModeBody):
        s = engine.config.update({"mode": body.mode})
        engine.apply_settings(s)
        return s.model_dump()

    @app.get("/api/config")
    async def get_config():
        return {"settings": engine.config.get().model_dump(), "limits": limits(),
                "lama_buka_s": engine.config.get().lama_buka_s}

    @app.put("/api/config")
    async def put_config(request: Request):
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "Body harus JSON")
        if not isinstance(body, dict):
            raise HTTPException(400, "Body harus objek JSON")
        try:
            s = engine.config.update(body)
        except ValidationError as exc:
            return JSONResponse({"errors": _validation_message(exc)}, status_code=422)
        engine.apply_settings(s)
        return {"settings": s.model_dump()}

    # ---------------------------------------------------------------- riwayat

    @app.get("/api/history")
    async def history():
        return {"items": engine.history.since(0)}

    @app.get("/api/history.csv")
    async def history_csv():
        p = engine.history.path
        if not p.exists():
            return Response(",".join(CSV_HEADER) + "\n", media_type="text/csv",
                            headers={"Content-Disposition": "attachment; filename=riwayat.csv"})
        return FileResponse(p, media_type="text/csv", filename="riwayat.csv")

    # ------------------------------------------------------------------ model

    @app.get("/api/model")
    async def model():
        if "h" not in history_cache:
            history_cache["h"] = await run_in_threadpool(training_history, model_path)
        clf = engine.classifier
        return {
            "test": TEST_RESULTS,
            "training": history_cache["h"],
            "loaded": {"status": clf.status, "detail": clf.detail,
                       "names": list(clf.names.values()),
                       "file": model_path.name if model_path else None},
        }

    @app.post("/api/predict")
    async def predict(file: UploadFile = File(...)):
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Foto lebih dari 10 MB")
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise HTTPException(400, "File bukan gambar yang bisa dibaca (pakai JPG atau PNG)")
        clf = engine.classifier
        if clf.status == "sim":
            raise HTTPException(409, "Tes foto butuh model asli. Jalankan tanpa --sim-model.")
        if not clf.ready:
            raise HTTPException(503, clf.detail or "Model belum siap")
        probs = await run_in_threadpool(clf.predict, img)
        label, conf = max(probs.items(), key=lambda kv: kv[1])
        return {"probs": probs, "label": label, "confidence": conf, "ms": clf.last_ms,
                "ambang": engine.config.get().ambang_keyakinan}

    # ------------------------------------------------------- foto latih sendiri

    dataset = Dataset(dataset_dir or WEB_DIR.parent / "dataset_sendiri")

    @app.get("/api/dataset")
    async def dataset_counts():
        c = dataset.counts()
        return {"counts": c, "min": MIN_PER_CLASS, "recommended": RECOMMENDED,
                "ready": all(v["total"] >= MIN_PER_CLASS for v in c.values()), "labels": list(LABELS)}

    @app.post("/api/dataset/capture")
    async def dataset_capture(body: CaptureBody):
        if body.label not in LABELS:
            raise HTTPException(422, "Kelas tidak dikenal")
        if engine.source.status != "ok":
            raise HTTPException(409, "Tidak ada gambar dari kamera")
        try:
            img = await run_in_threadpool(engine.training_image, body.label)
        except ValueError as exc:
            raise HTTPException(409, str(exc))
        await run_in_threadpool(dataset.save, body.label, body.tag, img)
        return dataset_counts_sync()

    def dataset_counts_sync():
        c = dataset.counts()
        return {"counts": c, "ready": all(v["total"] >= MIN_PER_CLASS for v in c.values())}

    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app
