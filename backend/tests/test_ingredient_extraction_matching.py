"""Pengujian ekstraksi, normalisasi sinonim, pencocokan, skor, dan penggabungan bahan sesi (Kasus A–F + Gulai Cumi Isi Tahu)."""
import os
import tempfile

os.environ.setdefault("RECIPEMATE_DB", tempfile.mktemp(suffix=".db"))

import pytest
from tests.helpers import OfflineOwnerClient
from app.main import app
from app.recommender import get_recommender


@pytest.fixture(scope="module")
def client():
    with OfflineOwnerClient(app) as c:
        yield c


def _chat(client, msg, sid=None):
    res = client.post("/api/chat", json={"message": msg, "session_id": sid})
    assert res.status_code == 200, res.text
    return res.json()


def test_normalisasi_sinonim_dan_tanda_hubung():
    rec = get_recommender()
    assert rec.normalize("cumi") == "cumi-cumi"
    assert rec.normalize("cumi-cumi") == "cumi-cumi"
    assert rec.normalize("cumi cumi") == "cumi-cumi"
    assert rec.normalize("squid") == "cumi-cumi"
    assert rec.normalize("udang") == "udang"
    assert rec.normalize("shrimp") == "udang"
    assert rec.normalize("prawn") == "udang"
    assert rec.normalize("telur") == "telur"
    assert rec.normalize("egg") == "telur"
    assert rec.normalize("tahu") == "tahu"
    assert rec.normalize("tofu") == "tahu"
    assert rec.normalize("tempe") == "tempe"
    assert rec.normalize("tempeh") == "tempe"
    assert rec.normalize("cabe") == "cabai"
    assert rec.normalize("chili") == "cabai"
    assert rec.normalize("garlic") == "bawang putih"


def test_kasus_utama_gulai_cumi_isi_tahu(client):
    """Validasi kasus utama: 'Aku punya cumi tahu dan telur, masak apa ya?' -> Gulai Cumi Isi Tahu cocok 3/3 bahan utama."""
    rec = get_recommender()
    r = _chat(client, "Aku punya cumi tahu dan telur, masak apa ya?")
    extracted = {b["nama"] for b in r["entities"]["bahan"]}
    assert {"cumi-cumi", "tahu", "telur"}.issubset(extracted), extracted
    assert r["picks"]

    # Gulai Cumi Isi Tahu harus masuk rekomendasi teratas dengan cumi-cumi, tahu putih, dan telur semuanya cocok
    gulai = next((p for p in r["picks"] if "gulai cumi isi tahu" in p["name"].lower()), None)
    assert gulai is not None, [p["name"] for p in r["picks"]]
    assert "cumi-cumi" in gulai["matched"]
    assert any("tahu" in m for m in gulai["matched"])
    assert "telur" in gulai["matched"]
    assert gulai["missing_main"] == []

    # Tidak boleh ada bahan yang sudah dimiliki muncul di missing_main pada resep mana pun
    for p in r["picks"]:
        for miss in p["missing_main"]:
            assert all(rec.credit(u, miss).credit == 0 for u in extracted), (p["name"], miss, extracted)

    client.delete(f"/api/sessions/{r['session_id']}")


def test_kasus_wajib_a_sampai_d(client):
    # A. "Aku punya cumi tahu dan telur." (tanpa koma)
    ra = _chat(client, "Aku punya cumi tahu dan telur.")
    assert {"cumi-cumi", "tahu", "telur"}.issubset({b["nama"] for b in ra["entities"]["bahan"]})
    assert ra["picks"]
    client.delete(f"/api/sessions/{ra['session_id']}")

    # B. "Di kulkas ada udang, wortel, sama telur."
    rb = _chat(client, "Di kulkas ada udang, wortel, sama telur.")
    assert {"udang", "wortel", "telur"}.issubset({b["nama"] for b in rb["entities"]["bahan"]})
    assert rb["picks"]
    client.delete(f"/api/sessions/{rb['session_id']}")

    # C. "Aku punya cabe, bawang putih, dan ayam."
    rc = _chat(client, "Aku punya cabe, bawang putih, dan ayam.")
    assert {"cabai", "bawang putih", "ayam"}.issubset({b["nama"] for b in rc["entities"]["bahan"]})
    assert rc["picks"]
    client.delete(f"/api/sessions/{rc['session_id']}")

    # D. "Ada tofu, squid, sama egg." (sinonim bahasa Inggris)
    rd = _chat(client, "Ada tofu, squid, sama egg.")
    assert {"tahu", "cumi-cumi", "telur"}.issubset({b["nama"] for b in rd["entities"]["bahan"]})
    assert rd["picks"]
    assert any("gulai cumi isi tahu" in p["name"].lower() for p in rd["picks"])
    client.delete(f"/api/sessions/{rd['session_id']}")


def test_kasus_wajib_e_dan_f_stok_dan_gabung_sesi(client):
    """Kasus E ('tidak punya telur') diikuti Kasus F ('Tambahkan telur ke bahan yang tadi.')."""
    rec = get_recommender()

    # E. "Aku punya cumi dan tahu, tapi tidak punya telur."
    re_ = _chat(client, "Aku punya cumi dan tahu, tapi tidak punya telur.")
    sid = re_["session_id"]
    assert {"cumi-cumi", "tahu"}.issubset({b["nama"] for b in re_["entities"]["bahan"]})
    assert "telur" not in {b["nama"] for b in re_["entities"]["bahan"]}
    assert "telur" in re_["entities"]["bahan_dikecualikan"]
    assert re_["picks"]
    for p in re_["picks"]:
        assert rec.avoid_ok(p["id"], ["telur"]), f"Resep memakai telur padahal tidak punya: {p['name']}"
        assert "telur" not in p["matched"]

    # F. "Tambahkan telur ke bahan yang tadi." -> harus menggabungkan cumi-cumi + tahu + telur
    rf = _chat(client, "Tambahkan telur ke bahan yang tadi.", sid)
    assert rf["picks"]
    gulai = next((p for p in rf["picks"] if "gulai cumi isi tahu" in p["name"].lower()), None)
    assert gulai is not None, [p["name"] for p in rf["picks"]]
    assert "cumi-cumi" in gulai["matched"]
    assert any("tahu" in m for m in gulai["matched"])
    assert "telur" in gulai["matched"]
    assert gulai["missing_main"] == []

    # Penggantian eksplisit mengganti daftar bahan sebelumnya
    rg = _chat(client, "Ganti bahan jadi ayam dan wortel saja", sid)
    assert rg["picks"]
    assert not any("cumi-cumi" in p["matched"] for p in rg["picks"])

    client.delete(f"/api/sessions/{sid}")
