from app.state_machine import Command, Event, Params, State, TrashBinFSM

NON = {"non_organik": 0.95, "organik": 0.05}
ORG = {"non_organik": 0.08, "organik": 0.92}
RAGU = {"non_organik": 0.62, "organik": 0.38}


def make(**kw):
    return TrashBinFSM(params=Params(**kw))


def feed(fsm, probs, n, t0=0.0, dt=0.1, changed=True):
    out = []
    t = t0
    for _ in range(n):
        out += fsm.step(t, changed, probs)
        t += dt
    return out, t


def commands(out):
    return [o.char for o in out if isinstance(o, Command)]


def events(out):
    return [o for o in out if isinstance(o, Event)]


def test_awal_kosong():
    fsm = make()
    fsm.step(0, False, None)
    assert fsm.state == State.KOSONG
    assert not fsm.lid_open


def test_non_organik_butuh_n_frame_berturut():
    fsm = make(jumlah_frame=5)
    out, _ = feed(fsm, NON, 4)
    assert fsm.state == State.MENDETEKSI
    assert fsm.streak == 4
    assert commands(out) == []
    out, _ = feed(fsm, NON, 1, t0=0.4)
    assert commands(out) == ["O"]
    assert fsm.state == State.TERBUKA
    assert fsm.lid_open
    assert fsm.counters.pembukaan == 1
    assert fsm.counters.non_organik == 1
    assert events(out)[0].aksi == "buka_otomatis"


def test_frame_ragu_memutus_hitungan():
    fsm = make(jumlah_frame=5)
    feed(fsm, NON, 4)
    fsm.step(0.5, True, RAGU)
    assert fsm.state == State.RAGU
    assert fsm.streak == 0
    out, _ = feed(fsm, NON, 4, t0=0.6)
    assert commands(out) == []


def test_ambang_keyakinan_diterapkan():
    fsm = make(ambang_keyakinan=0.80)
    feed(fsm, {"non_organik": 0.79, "organik": 0.21}, 10)
    assert fsm.state == State.RAGU
    assert fsm.counters.pembukaan == 0


def test_benda_diangkat_kembali_kosong():
    fsm = make()
    feed(fsm, NON, 3)
    fsm.step(1.0, False, None)
    assert fsm.state == State.KOSONG
    assert fsm.streak == 0


def test_terbuka_lalu_jeda_lalu_kosong():
    fsm = make(jumlah_frame=1, lama_buka_s=7, lama_jeda_s=9)
    fsm.step(0.0, True, NON)
    assert fsm.state == State.TERBUKA
    assert fsm.countdown(3.0) == 4.0
    fsm.step(6.9, True, NON)
    assert fsm.state == State.TERBUKA
    fsm.step(7.0, True, NON)
    assert fsm.state == State.JEDA
    assert not fsm.lid_open
    assert abs(fsm.cooldown(8.0) - 1.0) < 1e-9
    fsm.step(9.0, False, None)
    assert fsm.state == State.KOSONG


def test_tidak_membuka_ulang_selama_terbuka_dan_jeda():
    fsm = make(jumlah_frame=1, lama_buka_s=7, lama_jeda_s=9)
    fsm.step(0.0, True, NON)
    out, _ = feed(fsm, NON, 80, t0=0.1, dt=0.1)  # sampai t=8.0
    assert commands(out) == []
    assert fsm.counters.pembukaan == 1


def test_bisa_membuka_lagi_setelah_jeda():
    fsm = make(jumlah_frame=2, lama_buka_s=7, lama_jeda_s=9)
    feed(fsm, NON, 2)
    out, _ = feed(fsm, NON, 2, t0=9.5)
    assert commands(out) == ["O"]
    assert fsm.counters.pembukaan == 2


def test_organik_ditolak_dicatat_sekali_per_benda():
    fsm = make(jumlah_frame=3)
    out, _ = feed(fsm, ORG, 20)
    assert fsm.state == State.ORGANIK_DITOLAK
    assert commands(out) == []
    assert len(events(out)) == 1
    assert fsm.counters.organik_ditolak == 1
    assert not fsm.lid_open


def test_organik_berkedip_ragu_tidak_dihitung_ulang():
    fsm = make(jumlah_frame=3)
    feed(fsm, ORG, 3)
    fsm.step(1.0, True, RAGU)
    out, _ = feed(fsm, ORG, 3, t0=1.1)
    assert events(out) == []
    assert fsm.counters.organik_ditolak == 1


def test_organik_baru_setelah_kosong_dihitung_lagi():
    fsm = make(jumlah_frame=3)
    feed(fsm, ORG, 3)
    fsm.step(1.0, False, None)
    feed(fsm, ORG, 3, t0=2.0)
    assert fsm.counters.organik_ditolak == 2


def test_mode_manual_tidak_membuka_otomatis():
    fsm = make(jumlah_frame=2, otomatis=False)
    out, _ = feed(fsm, NON, 10)
    assert commands(out) == []
    assert not fsm.lid_open
    assert fsm.counters.non_organik == 1
    assert events(out)[0].aksi == "tidak_dibuka_manual"


def test_buka_manual_tetap_terbuka_sampai_ditutup():
    fsm = make()
    out = fsm.manual_open(0.0)
    assert commands(out) == ["1"]
    assert fsm.state == State.TERBUKA
    assert fsm.countdown(1.0) is None
    fsm.step(60.0, True, NON)
    assert fsm.state == State.TERBUKA
    out = fsm.manual_close(61.0)
    assert commands(out) == ["0"]
    assert fsm.state == State.KOSONG
    assert not fsm.lid_open


def test_tutup_manual_saat_siklus_otomatis_masuk_jeda():
    fsm = make(jumlah_frame=1, lama_jeda_s=9)
    fsm.step(0.0, True, NON)
    fsm.manual_close(2.0)
    assert fsm.state == State.JEDA
    assert not fsm.lid_open


def test_laporan_esp32_tertutup_mengakhiri_terbuka():
    fsm = make(jumlah_frame=1, lama_jeda_s=9)
    fsm.step(0.0, True, NON)
    fsm.lid_reported(6.95, is_open=False)
    assert fsm.state == State.JEDA
    assert not fsm.lid_open


def test_laporan_esp32_terbuka_tak_terduga():
    fsm = make()
    fsm.lid_reported(1.0, is_open=True)
    assert fsm.state == State.TERBUKA
    assert fsm.lid_open


def test_kedua_probabilitas_disimpan():
    fsm = make()
    fsm.step(0.0, True, ORG)
    assert fsm.probs == ORG
    assert fsm.label == "organik"


def test_label_tak_dikenal_jadi_ragu():
    fsm = make(jumlah_frame=1)
    fsm.step(0.0, True, {"lainnya": 0.99, "organik": 0.01})
    assert fsm.state == State.RAGU


def test_reset_latar_menghapus_hitungan():
    fsm = make()
    feed(fsm, NON, 3)
    fsm.reset_detection()
    assert fsm.state == State.KOSONG
    assert fsm.streak == 0


def test_label_kosong_dari_model_tidak_pernah_membuka():
    fsm = make(jumlah_frame=2)
    out, _ = feed(fsm, {"kosong": 0.97, "non_organik": 0.02, "organik": 0.01}, 20)
    assert commands(out) == []
    assert fsm.state == State.KOSONG
    assert fsm.label == "kosong" and fsm.probs["kosong"] == 0.97   # tetap tampil di UI


def test_dari_kosong_ke_non_organik_membuka():
    fsm = make(jumlah_frame=3)
    feed(fsm, {"kosong": 0.99, "non_organik": 0.005, "organik": 0.005}, 5)
    out, _ = feed(fsm, {"kosong": 0.02, "non_organik": 0.97, "organik": 0.01}, 3, t0=1.0)
    assert commands(out) == ["O"]


def test_tutup_otomatis_mengeluarkan_perintah_0_tepat_waktu():
    fsm = make(jumlah_frame=1, lama_buka_s=3.5, lama_jeda_s=5)
    out = fsm.step(0.0, True, NON)
    assert commands(out) == ["O"]
    fsm.tick(3.4)
    assert fsm.drain() == [] and fsm.state == State.TERBUKA
    fsm.tick(3.5)
    assert [c.char for c in fsm.drain()] == ["0"]
    assert fsm.state == State.JEDA and fsm.drain() == []     # hanya sekali


def test_buka_manual_tidak_mengirim_0_otomatis():
    fsm = make(lama_buka_s=3.5)
    fsm.manual_open(0.0)
    fsm.tick(60.0)
    assert fsm.drain() == []
