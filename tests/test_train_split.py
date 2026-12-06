from pathlib import Path
import random

from train import group_sessions, split_class, timestamp_ms


def _files(sesi, per, t0=1_700_000_000_000):
    out, t = [], t0
    for s in range(sesi):
        t += 10_000
        for i in range(per):
            t += 300
            out.append(Path(f"kardus_{t}_{s * per + i}.jpg"))
    return out


def test_timestamp_dari_nama_file():
    assert timestamp_ms(Path("hp_1700000000123_5.jpg")) == 1700000000123
    assert timestamp_ms(Path("foto.jpg")) is None


def test_sesi_dikelompokkan_dari_jeda():
    groups = group_sessions(_files(4, 10))
    assert [len(g) for g in groups] == [10, 10, 10, 10]


def test_validasi_berisi_sesi_utuh_tanpa_foto_kembar_di_latih():
    files = _files(5, 12)
    train, val, how = split_class(files, 0.2, random.Random(1))
    assert "5 sesi" in how
    assert not set(train) & set(val)
    assert len(train) + len(val) == len(files)
    ts_train = sorted(timestamp_ms(f) for f in train)
    for v in val:      # tidak ada foto latih yang berjarak < 3 detik dari foto validasi
        assert all(abs(timestamp_ms(v) - t) > 3000 for t in ts_train)


def test_satu_sesi_jatuh_ke_acak_dan_diberi_peringatan():
    train, val, how = split_class(_files(1, 40), 0.2, random.Random(1))
    assert "optimis" in how and val and train
