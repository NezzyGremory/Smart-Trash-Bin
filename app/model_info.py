"""Hasil evaluasi model pada data test (dari notebook Colab). Angka tetap, bukan hasil hitung ulang."""

TEST_RESULTS = {
    "model": "YOLOv8n-cls",
    "metode": "CNN klasifikasi, transfer learning (Ultralytics)",
    "dataset": "Kaggle Garbage Classification V2",
    "komposisi": {
        "organik": "biological, 600 foto",
        "non_organik": "plastic, metal, glass, masing-masing 200 foto",
    },
    "split": {"latih": 840, "validasi": 180, "test": 180},
    "epoch": 20,
    "imgsz": 224,
    "akurasi": 0.994,
    "benar": 179,
    "total": 180,
    # baris = label sebenarnya, kolom = tebakan
    "confusion": {
        "labels": ["organik", "non_organik"],
        "matrix": [[89, 1], [0, 90]],
    },
    "per_kelas": {
        "organik": {"precision": 1.000, "recall": 0.989, "f1": 0.994},
        "non_organik": {"precision": 0.989, "recall": 1.000, "f1": 0.994},
    },
    "keterbatasan": [
        "Diukur pada foto dataset, bukan gambar dari webcam alat ini.",
        "Foto organik didominasi makanan; organik lain (daun, kayu) kurang terwakili.",
        "Tidak ada kelas 'kosong' atau 'lainnya': benda apa pun dipaksa menjadi salah satu dari dua kelas.",
        "Kesalahan yang diketahui: serpihan kayu (organik) ditebak non-organik dengan keyakinan 85%.",
    ],
    "status_integrasi": "Model diuji di Colab, servo diuji lewat Serial Monitor. Kamera + model + ESP32 belum pernah diuji bersama.",
}
