# Smart Trash Bin: dashboard lokal

Webcam melihat sampah, model YOLOv8n-cls menebak `organik` / `non_organik`, laptop mengirim perintah ke ESP32 lewat USB, servo membuka tutup hanya untuk non-organik. Semua jalan di laptop: tanpa cloud, tanpa CDN, tanpa akun. Dashboard hanya bisa dibuka dari laptop itu sendiri (`127.0.0.1`).

> **Status:** model sudah diuji di Colab, dan servo sudah diuji lewat Serial Monitor. Kamera + model + ESP32 **belum pernah diuji bersama** di alat asli.

## Instal

Python 3.10 ke atas.

```
pip install -r requirements.txt
```

(isinya: `ultralytics`, `opencv-python`, `pyserial`, `fastapi`, `uvicorn`, `python-multipart`)

Taruh file model di folder proyek dengan nama `best.pt`. Kalau tidak ada, program mencoba `best 1.pt`, atau pakai `--model <path>`.

## Menjalankan

```
python run.py --port COM6        # alat lengkap: kamera + model + ESP32
python run.py --no-serial        # tanpa ESP32
python run.py --demo             # tanpa kamera, memutar gambar contoh
python run.py --demo --sim-model --mock-serial   # tanpa alat sama sekali, untuk latihan presentasi
```

Browser terbuka otomatis ke `http://127.0.0.1:8000`. Hentikan dengan `Ctrl+C`.

| Argumen | Arti |
|---|---|
| `--port COM6` | Port serial ESP32. Disimpan ke `config.json` |
| `--cam 0` | Indeks webcam (0 = bawaan laptop, 1 = webcam USB biasanya) |
| `--model best.pt` | Path file model |
| `--no-serial` | Jalan tanpa ESP32. Perintah buka/tutup tidak dikirim |
| `--mock-serial` | ESP32 tiruan di memori, meniru `tong_esp32.ino` (tutup otomatis 7 s) |
| `--demo [FOLDER]` | Tanpa kamera. Memutar foto dari `demo/` (nama file diawali `organik` atau `non_organik`), atau gambar sintetis kalau folder kosong |
| `--sim-model` | Hanya dengan `--demo`: probabilitas diambil dari naskah demo, **bukan** dari model. UI menampilkan label "SIMULASI" |
| `--http-port 8000` | Port dashboard |
| `--no-browser` | Jangan buka browser otomatis |

### Mengganti COM port

Ada tiga cara, pilih salah satu:
1. `python run.py --port COM5`
2. Di dashboard: **Pengaturan > Port serial ESP32 > Terapkan**. Program langsung menyambung ulang tanpa restart.
3. Ubah `"port_serial"` di `config.json`.

Nomor port bisa dilihat di Arduino IDE > Tools > Port, atau di Device Manager > Ports (COM & LPT).

## Cara kerja

```
kamera ─► selisih dari latar kosong > ambang gerak? ─tidak─► KOSONG (model tidak jalan)
                        │ya
                        ▼
                 YOLOv8n-cls (224 px)
                        │
   keyakinan < ambang ──┼──► RAGU
                        │
        sama N frame berturut-turut? ─belum─► MENDETEKSI
                        │ya
        ┌───────────────┴───────────────┐
   non_organik                       organik
   kirim 'O' ► TERBUKA (7 s, firmware)   ORGANIK_DITOLAK (tutup tetap tertutup)
            ► JEDA (sampai 9 s sejak buka)
            ► KOSONG
```

- **Ambang gerak** = rata-rata selisih piksel abu-abu (0–255) antara frame (diperkecil ke 160×120) dan latar kosong. Nilai saat ini tampil di pojok kanan atas video, jadi kamu bisa menyetel ambang di alat asli: lihat nilainya saat kosong dan saat ada sampah, lalu pilih angka di antaranya.
- **Latar kosong** direkam 1 detik setelah kamera menyala. Kosongkan area kamera sebelum menjalankan program, atau tekan **Rekam ulang latar kosong** kapan saja.
- **Mode manual**: deteksi tetap jalan dan dicatat, tapi tutup hanya dibuka lewat tombol (`1` = buka tetap terbuka, `0` = tutup).
- Backend hanya mengirim tiga karakter ke ESP32: `O`, `1`, `0`. Balasan `TERBUKA` / `TERTUTUP` dari ESP32 dipakai sebagai posisi tutup yang sebenarnya.
- Setiap kejadian ditulis ke `riwayat.csv` (`waktu,hasil,keyakinan,aksi`). Berbeda dengan `smart_tong.py` yang hanya mencatat pembukaan, di sini organik yang ditolak dan aksi manual juga dicatat. Penghitung di dashboard hanya menghitung sesi yang sedang berjalan.
- Pengaturan (ambang keyakinan, jumlah frame, ambang gerak, lama jeda, mode, port) disimpan di `config.json` dan langsung berlaku. Nilai di luar rentang ditolak.

Pintasan: `P` = mode presentasi (layar penuh, teks besar).

## Kendala umum

| Gejala | Penyebab dan solusi |
|---|---|
| "Kamera 0 tidak bisa dibuka" | Kamera dipakai Zoom/Teams/Kamera Windows. Tutup aplikasinya. Untuk webcam USB coba `--cam 1` |
| "COM6 sedang dipakai program lain" | Serial Monitor atau Serial Plotter Arduino IDE masih terbuka. Tutup dulu (satu port hanya bisa dibuka satu program) |
| "COM6 tidak ditemukan" | Kabel belum tercolok, kabel hanya untuk daya (bukan data), atau nomor port berbeda. Cek Device Manager |
| ESP32 dicabut saat program jalan | Dashboard menampilkan "terputus" dengan warna merah, lalu program mencoba menyambung ulang tiap 2 detik. Kejadian yang terjadi saat terputus dicatat dengan "GAGAL: ESP32 tidak tersambung" |
| Tutup tidak terbuka padahal sampah terlihat | Lihat nilai **gerak** di video. Kalau "di bawah ambang", turunkan ambang gerak. Kalau state **RAGU**, keyakinan model di bawah ambang |
| Tutup terbuka untuk benda yang bukan sampah | Model hanya punya dua kelas, jadi tangan atau bayangan pun dipaksa jadi salah satunya. Naikkan ambang gerak atau jumlah frame |
| "best.pt tidak ditemukan" | Salin `best.pt` ke folder ini atau pakai `--model path/ke/best.pt` |
| "Port 8000 sudah dipakai" | Dashboard lain masih jalan. Tutup, atau pakai `--http-port 8001` |
| `riwayat.csv` tidak bertambah | File sedang dibuka di Excel (terkunci). Tutup Excel |

## Keterbatasan model (jujur)

- Akurasi 99,4% (179/180) diukur pada **foto dataset** (Kaggle Garbage Classification V2), bukan pada gambar webcam alat ini.
- Foto organik didominasi makanan. Daun, kayu, dan kertas kurang terwakili.
- Tidak ada kelas "kosong" atau "lainnya". Dalam mode `--demo` dengan model asli, gambar sintetis buah dan benda acak ditebak **non-organik**. Ini contoh nyata keterbatasan tersebut.
- Kesalahan yang diketahui: serpihan kayu (organik) ditebak non-organik dengan keyakinan 85%.

## Struktur

```
run.py               titik masuk
app/state_machine.py logika murni, tanpa I/O (diuji unit)
app/engine.py        thread inferensi, riwayat CSV
app/camera.py        webcam / sumber demo
app/classifier.py    YOLO, riwayat training dari checkpoint
app/serial_link.py   pyserial + sambung ulang + ESP32 tiruan
app/server.py        FastAPI: /video (MJPEG), /ws, /api/*
web/                 HTML/CSS/JS tanpa build, font IBM Plex lokal
tests/               python -m pytest
```

Tes: `pip install pytest httpx` lalu `python -m pytest`.
