import pytest
from pydantic import ValidationError

from app.config import ConfigStore, Settings, limits


def test_bawaan():
    s = Settings()
    assert s.ambang_keyakinan == 0.80
    assert s.jumlah_frame == 5
    assert s.ambang_gerak == 12
    assert s.lama_buka_s == 3.5
    assert s.lama_jeda_s == 5


@pytest.mark.parametrize("changes", [
    {"ambang_keyakinan": 1.5},
    {"ambang_keyakinan": 0.2},
    {"jumlah_frame": 0},
    {"jumlah_frame": 100},
    {"ambang_gerak": -1},
    {"lama_jeda_s": 3},       # lebih pendek dari lama buka (3,5 s)
    {"lama_buka_s": 0.2},
    {"mode": "turbo"},
    {"port_serial": "COM6; rm"},
    {"warna": "merah"},       # kunci tak dikenal ditolak
])
def test_nilai_di_luar_rentang_ditolak(tmp_path, changes):
    store = ConfigStore(tmp_path / "config.json")
    with pytest.raises(ValidationError):
        store.update(changes)
    assert store.get() == Settings()


def test_update_disimpan_dan_dibaca_ulang(tmp_path):
    p = tmp_path / "config.json"
    ConfigStore(p).update({"ambang_keyakinan": 0.9, "jumlah_frame": 7})
    s = ConfigStore(p).get()
    assert s.ambang_keyakinan == 0.9
    assert s.jumlah_frame == 7


def test_file_rusak_pakai_bawaan(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("{bukan json", encoding="utf-8")
    assert ConfigStore(p).get() == Settings()


def test_limits():
    lim = limits()
    assert lim["jumlah_frame"] == {"min": 1, "max": 30}
