import numpy as np
import pytest

from app.dataset import Dataset, clean_tag


def test_tag_dibersihkan():
    assert clean_tag("Kardus Keras!") == "kardus-keras"
    assert clean_tag("../../x") == "x"
    assert clean_tag("a_b") == "a-b"
    assert clean_tag("") == ""


def test_simpan_dan_hitung(tmp_path):
    ds = Dataset(tmp_path)
    img = np.full((48, 64, 3), 120, np.uint8)
    ds.save("non_organik", "hp", img)
    ds.save("non_organik", "hp", img)
    ds.save("kosong", "", img)
    c = ds.counts()
    assert c["non_organik"] == {"total": 2, "tags": {"hp": 2}}
    assert c["kosong"]["tags"] == {"foto": 1}
    assert c["organik"]["total"] == 0
    assert not ds.ready()


def test_kelas_tak_dikenal_ditolak(tmp_path):
    with pytest.raises(ValueError):
        Dataset(tmp_path).save("../etc", "x", np.zeros((8, 8, 3), np.uint8))
