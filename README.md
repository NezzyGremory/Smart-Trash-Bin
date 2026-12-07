<div align="center">

<img src="assets/hero.svg" alt="A bottle is detected by the camera, the dashboard sends a command over USB, and the bin lid opens for 3.5 seconds" width="900">

# Smart Trash Bin

**A camera-guided trash bin that opens its lid only for non-organic waste.**
YOLOv8 sees the object, a state machine decides, an ESP32 moves the servo.

![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-local%20only-009688?logo=fastapi&logoColor=white)
![YOLOv8](https://img.shields.io/badge/Ultralytics-YOLOv8-111F68)
![ESP32](https://img.shields.io/badge/ESP32-servo-E7352C?logo=espressif&logoColor=white)
![Tests](https://img.shields.io/badge/tests-63%20passing-2F6B4F)
![Offline](https://img.shields.io/badge/cloud-none-444)

</div>

---

## What it does

1. A camera (webcam or a phone through iVCam) watches the area in front of the bin.
2. **YOLOv8n** draws a box and a name on each object (bottle, cup, phone, banana...).
3. Known names are decided straight away: bottle, cup, phone, book → **non-organic**; banana, apple, orange → **organic**. Anything else is cropped and judged by a trained organic / non-organic classifier.
4. A pure, unit-tested **state machine** waits for several consistent frames, then the laptop sends one character over USB serial.
5. The **ESP32** turns the servo: the lid opens for **3.5 s** for non-organic waste and stays shut for organic waste.

Everything runs on your laptop. No cloud, no CDN, no account. The dashboard only listens on `127.0.0.1`.

<div align="center">
<img src="assets/dashboard.png" alt="Dashboard screenshot in demo mode, showing a detected object, class confidence bars, lid status and controls" width="900">
<br><sub>Dashboard in <code>--demo --sim-model</code> mode (synthetic image and scripted probabilities, no hardware). The UI is in Indonesian.</sub>
</div>

## Features

| | |
|---|---|
| **Live detection** | MJPEG video with named boxes, per-class confidence, and a consecutive-frame counter |
| **Safe lid logic** | Opens only after N consistent frames; refuses organic waste; cools down for 5 s between openings |
| **Live settings** | Confidence threshold, frame count, motion threshold, open time and cool-down, applied instantly and validated |
| **Real hardware link** | Auto-reconnect to the ESP32, only `O`, `1`, `0` ever sent, mock ESP32 for rehearsals |
| **Train on your own photos** | Capture a dataset from the **Data** tab and run `train.py` |
| **History** | Every event is logged to `riwayat.csv` and downloadable from the UI |
| **Health indicators** | Camera, model, detector and ESP32 status always visible |
| **Presentation mode** | Press `P` for a full-screen, large-text view |
| **Demo mode** | Runs without a camera, model or board |

## Architecture

```mermaid
flowchart LR
    CAM[Camera<br/>webcam / iVCam] --> DET[YOLOv8n<br/>COCO objects]
    DET -->|known name| PRI[Name to decision]
    DET -->|unknown object| CLS[Classifier<br/>organic / non-organic]
    PRI --> FSM{{State machine<br/>smoothing · N frames · cool-down}}
    CLS --> FSM
    FSM -->|O / 1 / 0| SER[USB serial]
    SER --> ESP[ESP32] --> SRV[Servo lid]
    FSM --> WEB[FastAPI<br/>MJPEG · WebSocket · REST]
    WEB --> UI[Dashboard<br/>127.0.0.1:8000]
```

States: `KOSONG` (empty) → `MENDETEKSI` (detecting) → `TERBUKA` (open) → `JEDA` (cool-down), plus `ORGANIK_DITOLAK` (organic rejected) and `RAGU` (unsure).

## Quick start

Python 3.10 or newer.

```bash
pip install -r requirements.txt
python run.py --port COM6          # camera + model + ESP32
```

The browser opens at <http://127.0.0.1:8000>. Stop with `Ctrl+C`.

Put your classifier at `best.pt` (or `best 1.pt`, or `model_sendiri.pt` after training). The COCO detector `yolov8n.pt` (6 MB) is downloaded once on first run.

No hardware yet? Try the demo:

```bash
python run.py --demo --sim-model --mock-serial
```

### Command-line options

| Option | Meaning |
|---|---|
| `--port COM6` | ESP32 serial port (saved to `config.json`) |
| `--cam 0` | Camera index. With iVCam installed, 0 is usually the phone, 1 the laptop webcam |
| `--model PATH` | Classifier weights |
| `--no-yolo` | Skip the object detector; only the trained classifier decides |
| `--no-serial` | Run without an ESP32 (commands are not sent) |
| `--mock-serial` | In-memory fake ESP32 that mimics the firmware |
| `--demo [FOLDER]` | No camera. Plays photos from `demo/` or a synthetic scene |
| `--sim-model` | With `--demo`: probabilities come from a script, not a model. The UI shows "SIMULASI" |
| `--http-port 8000` | Dashboard port |
| `--no-browser` | Do not open the browser |

## Hardware

- ESP32 dev board (CP210x USB-UART), servo on **GPIO 18**
- Three LEDs, each through a 220 Ω resistor to GND: red **GPIO 25**, yellow **GPIO 26**, green **GPIO 27**.
  Lid closed: red → yellow → green light up one at a time in a loop. Lid open: only green stays on.
- Active buzzer: (+) to **GPIO 14** (no resistor), (−) to GND. It sounds continuously while the lid is open.
- Any camera OpenCV can read (USB webcam or iVCam)
- Firmware: [`tong_esp32.ino`](tong_esp32.ino), needs the **ESP32Servo** library

Serial protocol, 115200 baud, one character each:

| Char | Action |
|---|---|
| `O` | Open the lid, close itself after 3.5 s |
| `1` | Open and hold |
| `0` | Close |

The ESP32 answers `TERBUKA` / `TERTUTUP`, which the dashboard uses as the true lid position. The backend also sends `0` itself at 3.5 s, so timing holds even if the firmware was not re-flashed.

## Train on your own photos

The bundled classifier was trained on internet photos and has no "empty" class. For better accuracy on your camera:

1. Open the **Data** tab, pick a class, name the object and press **Ambil 30** while moving the item around. Collect at least 30 photos per class (`kosong`, `non_organik`, `organik`), ideally 80+, over several separate sessions.
2. Stop the dashboard and run `python train.py` (`--size s` for a bigger model).
3. Restart. `model_sendiri.pt` is picked up automatically.

Validation uses whole capture sessions held out, not random photos. Photos taken back to back are near-duplicates, and a random split would make the accuracy look better than it is.

## Troubleshooting

| Symptom | Fix |
|---|---|
| White video, "Waiting for iVCam connection" | Open the iVCam app on the phone first |
| "Camera 0 cannot be opened" | Another app (Zoom, Teams) holds it. Try `--cam 1` |
| "COM6 not found" | Charge-only USB cable, or a different port. Check Device Manager |
| "COM6 in use" | Close the Arduino Serial Monitor |
| Lid never opens | Check the object name on the video. State `RAGU` means confidence is below the threshold. Lower **jumlah frame** to 3 if it feels slow |
| "Port 8000 already in use" | Another dashboard is running, or use `--http-port 8001` |
| `riwayat.csv` not growing | The file is locked by Excel |

## Honest limitations

- **Tested on real hardware:** the dashboard's Open / Close buttons move the servo through the ESP32. **Not yet tested end to end:** a real object in front of the camera opening the lid automatically. Expect to tune thresholds.
- The bundled classifier's 99.4% (179/180) was measured on **dataset photos**, not on this device's camera.
- COCO knows 80 object types. Items it does not know (a lighter, a snack wrapper) fall back to the classifier, which can be wrong. Train on your own photos for those.
- The name-to-class table in [`app/detector.py`](app/detector.py) is a simple heuristic: a paper cup is still "cup", a banana peel is not "banana".
- Detection quality depends on lighting and camera angle. The dashboard is not a safety device.

## Project layout

```
run.py                entry point
train.py              train the 3-class model from your photos
tong_esp32.ino        ESP32 firmware
app/state_machine.py  pure decision logic, no I/O (unit-tested)
app/engine.py         inference thread, history, drawing
app/detector.py       YOLOv8n objects and name table
app/classifier.py     organic / non-organic classifier
app/camera.py         webcam and demo sources
app/serial_link.py    pyserial, auto-reconnect, mock ESP32
app/server.py         FastAPI: /video, /ws, /api/*
web/                  plain HTML / CSS / JS, local IBM Plex fonts
tests/                pytest suite
assets/               README images
```

Run the tests with `pip install pytest httpx` then `python -m pytest`.

## Credits

Built with [Ultralytics YOLOv8](https://github.com/ultralytics/ultralytics), [FastAPI](https://fastapi.tiangolo.com/), [OpenCV](https://opencv.org/), and IBM Plex (SIL OFL).
