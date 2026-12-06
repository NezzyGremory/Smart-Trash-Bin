"""Tes integrasi dengan sumber gambar tiruan, model simulasi, dan ESP32 tiruan (tanpa alat)."""
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.camera import FrameSource
from app.config import ConfigStore
from app.engine import Engine, prep_gray, smooth_probs
from app.server import create_app
from app.serial_link import SerialLink, explain_serial_error


class ScriptSource(FrameSource):
    """Latar kosong, lalu benda muncul saat show=True."""

    def __init__(self):
        super().__init__()
        self.show = False
        self.bg = np.full((480, 640, 3), 90, np.uint8)
        self.obj = self.bg.copy()
        self.obj[100:380, 200:440] = 230

    def scripted_probs(self):
        return self.probs

    def run(self):
        self.status = "ok"
        while self._running:
            self._publish(self.obj if self.show else self.bg)
            time.sleep(0.02)


class FakeClassifier:
    status, detail, names, last_ms = "ok", "palsu", {0: "non_organik", 1: "organik"}, 1.0
    ready = True

    def __init__(self):
        self.probs = {"non_organik": 0.95, "organik": 0.05}
        self.calls = 0

    def load(self):
        pass

    def predict(self, frame):
        self.calls += 1
        return self.probs


def wait_for(cond, timeout=5.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def rig(tmp_path):
    cfg = ConfigStore(tmp_path / "config.json")
    src, clf = ScriptSource(), FakeClassifier()
    eng = Engine(cfg, src, clf, "mock", tmp_path / "riwayat.csv")
    eng.start()
    assert wait_for(lambda: eng.snapshot()["background_ready"], 4)
    yield eng, src, clf, tmp_path
    eng.stop()


def test_model_tidak_dijalankan_saat_kosong(rig):
    eng, src, clf, _ = rig
    time.sleep(0.5)
    assert clf.calls == 0
    assert eng.snapshot()["state"] == "KOSONG"


def test_non_organik_membuka_lewat_esp32_tiruan(rig):
    eng, src, clf, tmp = rig
    assert wait_for(lambda: eng.serial.connected, 3)
    src.show = True
    assert wait_for(lambda: eng.snapshot()["state"] == "TERBUKA", 3)
    assert wait_for(lambda: eng.last_serial_line == "TERBUKA", 2)
    snap = eng.snapshot()
    assert snap["counters"]["pembukaan"] == 1
    assert 0 < snap["countdown"] <= 3.5
    csv = (tmp / "riwayat.csv").read_text(encoding="utf-8").splitlines()
    assert csv[0] == "waktu,hasil,keyakinan,aksi"
    assert "non_organik" in csv[1] and "buka otomatis" in csv[1]


def test_organik_tidak_membuka(rig):
    eng, src, clf, _ = rig
    clf.probs = {"non_organik": 0.1, "organik": 0.9}
    src.show = True
    assert wait_for(lambda: eng.snapshot()["state"] == "ORGANIK_DITOLAK", 3)
    time.sleep(0.5)
    snap = eng.snapshot()
    assert not snap["lid_open"]
    assert snap["counters"] == {"non_organik": 0, "organik_ditolak": 1, "pembukaan": 0}


def test_esp32_terputus_tidak_crash_dan_dicatat(rig):
    eng, src, clf, tmp = rig
    assert wait_for(lambda: eng.serial.connected, 3)
    eng.serial.mock_unplugged = True
    assert wait_for(lambda: eng.snapshot()["health"]["serial"]["status"] == "error", 2)
    src.show = True
    assert wait_for(lambda: eng.snapshot()["state"] == "TERBUKA", 3)
    assert "GAGAL" in (tmp / "riwayat.csv").read_text(encoding="utf-8")
    eng.serial.mock_unplugged = False
    assert wait_for(lambda: eng.serial.connected, 2)


def test_serial_hanya_karakter_diizinkan():
    link = SerialLink("COM99", "mock")
    for bad in ("A", "OO", "\n", "2", "o"):
        with pytest.raises(ValueError):
            link.send(bad)


def test_pesan_port_sibuk():
    msg = explain_serial_error("COM6", Exception("could not open port 'COM6': PermissionError(13, 'Access is denied.')"))
    assert "Serial Monitor" in msg


def test_api(rig):
    eng, src, clf, _ = rig
    client = TestClient(create_app(eng, 8000, None))
    r = client.put("/api/config", json={"ambang_keyakinan": 2})
    assert r.status_code == 422
    assert "di antara 50% dan 99%" in r.json()["errors"][0]["message"]
    r = client.put("/api/config", json={"jumlah_frame": 3})
    assert r.status_code == 200 and eng.fsm.params.jumlah_frame == 3
    # halaman lain tidak boleh menekan tombol
    r = client.post("/api/lid/open", headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    r = client.post("/api/lid/open", headers={"Origin": "http://127.0.0.1:8000"})
    assert r.status_code == 200 and eng.snapshot()["lid_open"]
    r = client.post("/api/mode", json={"mode": "manual"})
    assert r.json()["mode"] == "manual"
    assert client.get("/api/history.csv").status_code == 200
    assert client.get("/").status_code == 200
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "history"
        assert ws.receive_json()["type"] == "state"


def test_model_3_kelas_memutuskan_sendiri(tmp_path):
    cfg = ConfigStore(tmp_path / "config.json")
    src = ScriptSource()
    clf = FakeClassifier()
    clf.names = {0: "kosong", 1: "non_organik", 2: "organik"}
    clf.probs = {"kosong": 0.98, "non_organik": 0.01, "organik": 0.01}
    eng = Engine(cfg, src, clf, "mock", tmp_path / "riwayat.csv")
    eng.start()
    try:
        assert wait_for(lambda: eng.snapshot()["background_ready"], 4)
        assert wait_for(lambda: eng.serial.connected, 3)
        src.show = True          # ada kotak objek, tapi potongan itu dikenali model sebagai kosong
        time.sleep(1.2)
        s = eng.snapshot()
        assert s["gate"] == "model" and s["state"] == "KOSONG" and s["counters"]["pembukaan"] == 0
        assert s["probs"]["kosong"] == 0.98
        clf.probs = {"kosong": 0.02, "non_organik": 0.97, "organik": 0.01}
        assert wait_for(lambda: eng.snapshot()["state"] == "TERBUKA", 4)
    finally:
        eng.stop()


def test_api_dataset(rig):
    eng, src, _clf, tmp = rig
    client = TestClient(create_app(eng, 8000, None, dataset_dir=tmp / "foto"))
    r = client.post("/api/dataset/capture", json={"label": "kosong", "tag": "uji"},
                    headers={"Origin": "http://127.0.0.1:8000"})
    assert r.status_code == 200 and r.json()["counts"]["kosong"]["total"] == 1
    r = client.post("/api/dataset/capture", json={"label": "../x"}, headers={"Origin": "http://127.0.0.1:8000"})
    assert r.status_code == 422
    assert client.post("/api/dataset/capture", json={"label": "kosong"},
                       headers={"Origin": "http://evil.example"}).status_code == 403


# ------------------------------------------------- akurasi keputusan, latar, 3,5 detik


def test_smoothing_satu_frame_aneh_tidak_membalik_keputusan():
    bagus = {"kosong": 0.02, "non_organik": 0.96, "organik": 0.02}
    aneh = {"kosong": 0.02, "non_organik": 0.30, "organik": 0.68}
    avg = smooth_probs([bagus, bagus, aneh])
    assert max(avg, key=avg.get) == "non_organik"
    assert smooth_probs([]) is None and smooth_probs([None]) is None


def test_engine_model_kosong_tanpa_latar_kosong(tmp_path):
    cfg = ConfigStore(tmp_path / "config.json")
    src, clf = ScriptSource(), FakeClassifier()
    clf.names = {0: "kosong", 1: "non_organik", 2: "organik"}
    clf.probs = {"kosong": 0.98, "non_organik": 0.01, "organik": 0.01}
    eng = Engine(cfg, src, clf, "mock", tmp_path / "r.csv")
    eng.start()
    try:
        assert wait_for(lambda: eng.serial.connected, 3)
        clf.probs = {"kosong": 0.03, "non_organik": 0.95, "organik": 0.02}   # sampah muncul
        assert wait_for(lambda: eng.snapshot()["state"] == "TERBUKA", 4)   # tanpa menunggu latar
        assert clf.calls > 0
    finally:
        eng.stop()


def test_engine_latar_tidak_direkam_dari_gambar_bergoyang(tmp_path):
    class Flicker(ScriptSource):
        def run(self):
            self.status = "ok"
            i = 0
            while self._running:
                i += 1
                self._publish(np.full((480, 640, 3), 40 if i % 2 else 200, np.uint8))
                time.sleep(0.02)

    cfg = ConfigStore(tmp_path / "config.json")
    eng = Engine(cfg, Flicker(), FakeClassifier(), "off", tmp_path / "r.csv")
    eng.start()
    try:
        time.sleep(2.5)
        assert not eng.snapshot()["background_ready"]
    finally:
        eng.stop()


def test_tutup_dikirim_pada_3_5_detik(rig):
    eng, src, clf, _ = rig
    assert wait_for(lambda: eng.serial.connected, 3)
    sent = []
    real = eng.serial.send
    eng.serial.send = lambda c: (sent.append((c, time.monotonic())), real(c))[1]
    src.show = True
    assert wait_for(lambda: any(c == "O" for c, _ in sent), 4)
    t_open = next(t for c, t in sent if c == "O")
    assert wait_for(lambda: any(c == "0" for c, _ in sent), 6)
    t_close = next(t for c, t in sent if c == "0")
    assert 3.0 <= t_close - t_open <= 4.2


# ------------------------------------------------------------- YOLO + nama benda

from app.detector import Detection, IGNORED, crop_box, nama_id, pick_best, prior_from_name


class FakeDetector:
    status, detail, last_ms = "ok", "palsu", 1.0
    ready = True

    def __init__(self):
        self.dets = []

    def load(self):
        pass

    def detect(self, frame):
        return self.dets


@pytest.fixture
def yolo_rig(tmp_path):
    cfg = ConfigStore(tmp_path / "config.json")
    src, clf, det = ScriptSource(), FakeClassifier(), FakeDetector()
    eng = Engine(cfg, src, clf, "mock", tmp_path / "riwayat.csv", detector=det)
    eng.start()
    assert wait_for(lambda: eng.serial.connected, 3)
    yield eng, src, clf, det
    eng.stop()


def test_prior_dari_nama_benda():
    p = prior_from_name("bottle", 0.55)
    assert p["non_organik"] >= 0.85 and abs(sum(p.values()) - 1) < 1e-3
    assert prior_from_name("banana", 0.5)["organik"] >= 0.85
    assert prior_from_name("frisbee", 0.9) is None          # tidak ada di daftar: dinilai model
    assert nama_id("bottle") == "botol" and nama_id("aneh") == "aneh"
    assert {"person", "laptop", "chair"} <= IGNORED


def test_yolo_tanpa_objek_tidak_membuka(yolo_rig):
    eng, src, clf, det = yolo_rig
    src.show = True            # gambar berubah besar (mis. layar putih iVCam), tapi YOLO tidak melihat apa pun
    time.sleep(1.5)
    assert eng.snapshot()["state"] == "KOSONG" and clf.calls == 0


def test_yolo_botol_membuka_servo_tanpa_menunggu_model(yolo_rig):
    eng, src, clf, det = yolo_rig
    det.dets = [Detection("bottle", 0.62, (200, 100, 440, 380))]
    assert wait_for(lambda: eng.snapshot()["state"] == "TERBUKA", 4)
    snap = eng.snapshot()
    assert snap["gate"] == "yolo" and snap["objek"] == {"name": "botol", "conf": 0.62, "sumber": "nama"}
    assert clf.calls == 0
    assert wait_for(lambda: eng.last_serial_line == "TERBUKA", 2)
    jpg = eng.jpeg()[1]
    assert jpg and jpg[:2] == bytes([0xFF, 0xD8])


def test_yolo_pisang_organik_ditolak(yolo_rig):
    eng, src, clf, det = yolo_rig
    det.dets = [Detection("banana", 0.8, (100, 100, 300, 300))]
    assert wait_for(lambda: eng.snapshot()["state"] == "ORGANIK_DITOLAK", 4)
    assert not eng.snapshot()["lid_open"]


def test_yolo_benda_tak_dikenal_dinilai_model_pada_potongan(yolo_rig):
    eng, src, clf, det = yolo_rig
    shapes = []
    orig = clf.predict
    clf.predict = lambda f: (shapes.append(f.shape), orig(f))[1]
    det.dets = [Detection("frisbee", 0.7, (200, 100, 440, 380))]
    assert wait_for(lambda: eng.snapshot()["state"] == "TERBUKA", 4)
    assert shapes and shapes[0][0] < 480 and shapes[0][1] < 640
    assert eng.snapshot()["objek"]["sumber"] == "model"


def test_pick_best_dan_crop():
    a = Detection("cup", 0.9, (0, 0, 50, 50))
    b = Detection("bottle", 0.7, (0, 0, 300, 300))
    assert pick_best([a, b]) is b and pick_best([]) is None
    frame = np.zeros((480, 640, 3), np.uint8)
    assert crop_box(frame, (600, 440, 700, 520)).shape[0] > 0

