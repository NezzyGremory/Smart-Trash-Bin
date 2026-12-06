"""Latih model 3 kelas (kosong / non_organik / organik) dari foto di dataset_sendiri/.

    python train.py                 # latih, simpan ke model_sendiri.pt
    python train.py --epochs 60
    python train.py --size s        # model lebih besar (yolov8s-cls, unduh 12 MB sekali), lebih akurat tapi lebih lambat

Hasilnya dipakai otomatis oleh run.py (model_sendiri.pt didahulukan dari best.pt).
Hentikan dashboard dulu supaya kamera dan CPU bebas.

Pembagian latih/validasi dilakukan per SESI pengambilan foto, bukan acak. Foto yang diambil beruntun
hampir kembar; kalau dibagi acak, foto kembar masuk ke kedua sisi dan akurasi terlihat jauh lebih bagus
dari kenyataan. Dengan satu sesi utuh disisihkan, angkanya mendekati kinerja di alat.
"""
from __future__ import annotations

import argparse
import random
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LABELS = ("kosong", "non_organik", "organik")
MIN_PER_CLASS = 30
SESSION_GAP_MS = 3000   # jeda lebih dari ini antar foto = sesi baru


def timestamp_ms(path: Path) -> int | None:
    """Nama file dari dashboard: <catatan>_<ms>_<urut>.jpg"""
    parts = path.stem.split("_")
    if len(parts) >= 3 and parts[-2].isdigit():
        return int(parts[-2])
    return None


def group_sessions(files: list[Path]) -> list[list[Path]] | None:
    stamped = [(timestamp_ms(f), f) for f in files]
    if any(t is None for t, _ in stamped):
        return None
    stamped.sort(key=lambda x: x[0])
    groups: list[list[Path]] = []
    last = None
    for t, f in stamped:
        if last is None or t - last > SESSION_GAP_MS:
            groups.append([])
        groups[-1].append(f)
        last = t
    return groups


def split_class(files: list[Path], val_ratio: float, rng: random.Random) -> tuple[list[Path], list[Path], str]:
    groups = group_sessions(files)
    target = max(5, int(len(files) * val_ratio))
    if groups and len(groups) >= 2:
        order = list(range(len(groups)))
        rng.shuffle(order)
        val: list[Path] = []
        for i in order[:-1]:                      # selalu sisakan minimal satu sesi untuk latih
            if len(val) >= target:
                break
            val += groups[i]
        train = [f for g in groups for f in g if f not in set(val)]
        return train, val, f"{len(groups)} sesi"
    shuffled = files[:]
    rng.shuffle(shuffled)
    return shuffled[target:], shuffled[:target], "acak (hanya 1 sesi: akurasi akan terlalu optimis)"


def build_split(src: Path, dst: Path, val_ratio: float, seed: int) -> dict:
    if dst.exists():
        shutil.rmtree(dst)
    rng = random.Random(seed)
    report = {}
    for label in LABELS:
        files = sorted((src / label).glob("*.jpg")) if (src / label).is_dir() else []
        if len(files) < MIN_PER_CLASS:
            raise SystemExit(
                f"Kelas '{label}' baru punya {len(files)} foto, minimal {MIN_PER_CLASS} "
                f"(disarankan 80+). Tambah lewat dashboard: tab Data."
            )
        train, val, how = split_class(files, val_ratio, rng)
        for split, items in (("train", train), ("val", val)):
            out = dst / split / label
            out.mkdir(parents=True, exist_ok=True)
            for f in items:
                shutil.copy2(f, out / f.name)
        report[label] = (len(train), len(val), how)
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "dataset_sendiri"))
    ap.add_argument("--base", default=None, help="Bobot awal (bawaan: best.pt / best 1.pt, lalu yolov8n-cls.pt)")
    ap.add_argument("--size", choices=("n", "s"), default="n", help="n = kecil dan cepat, s = lebih akurat")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--out", default=str(ROOT / "model_sendiri.pt"))
    ap.add_argument("--val", type=float, default=0.2, help="Porsi foto untuk validasi")
    args = ap.parse_args()

    from ultralytics import YOLO

    split_dir = ROOT / "dataset_split"
    rep = build_split(Path(args.data), split_dir, args.val, seed=42)
    print("Pembagian foto (latih / validasi):")
    for label, (tr, va, how) in rep.items():
        print(f"  {label:12s} {tr:4d} / {va:3d}   {how}")

    base = args.base
    if base is None:
        if args.size == "s":
            base = "yolov8s-cls.pt"
        else:
            base = next((str(ROOT / n) for n in ("best.pt", "best 1.pt") if (ROOT / n).exists()), "yolov8n-cls.pt")
    print("Bobot awal:", base)

    model = YOLO(base)
    model.train(
        data=str(split_dir), epochs=args.epochs, imgsz=224, batch=16, workers=0, patience=15,
        project=str(ROOT / "runs"), name="sendiri", exist_ok=True, verbose=False,
        # augmentasi: cahaya, sudut, dan posisi benda berubah-ubah di alat nyata
        hsv_h=0.02, hsv_s=0.6, hsv_v=0.5, degrees=20, translate=0.15, scale=0.4,
        fliplr=0.5, flipud=0.3, erasing=0.3,
    )
    shutil.copy2(Path(model.trainer.best), args.out)

    final = YOLO(args.out)
    m = final.val(data=str(split_dir), imgsz=224, verbose=False, workers=0)
    names = [final.names[i] for i in range(len(final.names))]
    n_val = sum(v for _, v, _ in rep.values())
    print()
    print(f"Akurasi pada {n_val} foto validasi yang tidak dipakai melatih: {m.top1 * 100:.1f}%")
    print("Confusion matrix (baris = sebenarnya, kolom = tebakan):")
    print("  " + " " * 12 + "".join(f"{n[:11]:>12s}" for n in names))
    for i, row in enumerate(m.confusion_matrix.matrix.astype(int).T):
        print("  " + f"{names[i]:12s}" + "".join(f"{v:12d}" for v in row))
    print(f"Disimpan: {args.out}")
    print("Jalankan ulang: python run.py --port COM6")
    return 0


if __name__ == "__main__":
    sys.exit(main())
