"""Pengujian menyeluruh fitur Dietary Restriction Awareness (6 skenario utama + validasi keras)."""
import os
import tempfile

os.environ.setdefault("RECIPEMATE_DB", tempfile.mktemp(suffix=".db"))

import pytest
from tests.helpers import OfflineOwnerClient
from app.dietary import audit_recipe_dietary
from app.main import app
from app.recipes import RecipeStore
from app.recommender import get_recommender


@pytest.fixture(scope="module")
def client():
    with OfflineOwnerClient(app) as c:
        yield c


def _chat(client, msg, sid=None):
    res = client.post("/api/chat", json={"message": msg, "session_id": sid})
    assert res.status_code == 200, res.text
    return res.json()


def test_skenario_1_pantangan_babi_dan_bahasa_informal(client):
    """Skenario 1: 'Aku tidak boleh makan babi.' / 'Aku gabisa makan babi.' -> 'Rekomendasikan makanan pedas dan berkuah.'"""
    rec = get_recommender()
    store = RecipeStore(rec)

    # Uji bahasa informal tanpa spasi ("gabisa")
    r0 = _chat(client, "Aku gabisa makan babi.")
    sid0 = r0["session_id"]
    assert r0["intent"] == "atur_pantangan"
    assert r0["picks"] == []
    assert "babi" in r0["active_restrictions"]["pantangan"]
    assert "babi" not in r0["reply"].lower().split("rekomendasikan")[0] or "mencatat" in r0["reply"].lower()
    client.delete(f"/api/sessions/{sid0}")

    # Skenario 1 utama
    r1 = _chat(client, "Aku tidak boleh makan babi.")
    sid = r1["session_id"]
    assert r1["intent"] == "atur_pantangan"
    assert r1["picks"] == []
    assert "babi" in r1["active_restrictions"]["pantangan"]

    r2 = _chat(client, "Rekomendasikan makanan pedas dan berkuah.", sid)
    assert r2["picks"]
    assert "babi" in r2["active_restrictions"]["pantangan"]
    for p in r2["picks"]:
        audit = audit_recipe_dietary(rec, store, p["id"], ["babi"])
        assert audit.allowed, f"Resep melanggar pantangan babi: {p['name']} ({audit.notes()})"
        assert p.get("checked_ingredients", 0) > 0
        assert p.get("dietary_status") in {"terverifikasi", "belum_terverifikasi"}

    client.delete(f"/api/sessions/{sid}")


def test_skenario_2_pertanyaan_kandungan_makanan(client):
    """Skenario 2: 'Sup Asam Pedas mengandung babi nggak?' dijawab langsung tanpa rekomendasi & tanpa jadi pantangan."""
    r1 = _chat(client, "Sup Asam Pedas mengandung babi nggak?")
    sid = r1["session_id"]
    assert r1["intent"] == "cek_kandungan_bahan"
    assert r1["picks"] == []
    assert "babi" not in r1["active_restrictions"].get("pantangan", [])
    assert "babi" not in r1["active_restrictions"].get("alergi", [])
    low = r1["reply"].lower()
    assert "sup asam pedas" in low
    assert "babi" in low
    assert "ya" in low or "mengandung" in low
    client.delete(f"/api/sessions/{sid}")

    # Masakan yang belum ada di database -> tidak boleh mengarang komposisi
    r2 = _chat(client, "Seblak ceker bandung mengandung babi nggak?")
    assert r2["intent"] == "cek_kandungan_bahan"
    assert r2["picks"] == []
    assert "belum" in r2["reply"].lower() or "berbeda" in r2["reply"].lower()
    client.delete(f"/api/sessions/{r2['session_id']}")


def test_skenario_3_pantangan_beberapa_bahan(client):
    """Skenario 3: 'Aku tidak boleh makan babi dan udang.' -> 'Carikan resep makanan berkuah.'"""
    rec = get_recommender()
    store = RecipeStore(rec)

    r1 = _chat(client, "Aku tidak boleh makan babi dan udang.")
    sid = r1["session_id"]
    assert r1["intent"] == "atur_pantangan"
    assert {"babi", "udang"}.issubset(set(r1["active_restrictions"]["pantangan"]))

    r2 = _chat(client, "Carikan resep makanan berkuah.", sid)
    assert r2["picks"]
    for p in r2["picks"]:
        audit = audit_recipe_dietary(rec, store, p["id"], ["babi", "udang"])
        assert audit.allowed, f"Resep melanggar babi/udang: {p['name']} ({audit.notes()})"

    client.delete(f"/api/sessions/{sid}")


def test_skenario_4_pantangan_alergi_kacang_thailand(client):
    """Skenario 4: 'Aku alergi kacang.' -> 'Rekomendasikan makanan Thailand.' (cek saus/bumbu & status belum_terverifikasi)."""
    rec = get_recommender()
    store = RecipeStore(rec)

    r1 = _chat(client, "Aku alergi kacang.")
    sid = r1["session_id"]
    assert r1["intent"] == "atur_pantangan"
    assert "kacang" in r1["active_restrictions"]["alergi"]
    assert "kacang" not in r1["active_restrictions"]["pantangan"]  # kategori terpisah!

    r2 = _chat(client, "Rekomendasikan makanan Thailand.", sid)
    assert r2["picks"]
    saw_unverified = False
    for p in r2["picks"]:
        assert p["country"] == "Thailand"
        audit = audit_recipe_dietary(rec, store, p["id"], ["kacang"])
        assert audit.allowed, f"Resep Thailand mengandung kacang: {p['name']} ({audit.notes()})"
        if p.get("dietary_status") == "belum_terverifikasi":
            saw_unverified = True
    # Jika ada resep Thailand berbahan saus/pasta kari olahan, status belum terverifikasi harus tercermin di balasan
    if saw_unverified:
        assert "belum terverifikasi" in r2["reply"].lower()

    client.delete(f"/api/sessions/{sid}")


def test_skenario_5_memperbarui_pantangan_secara_eksplisit(client):
    """Skenario 5: Pantangan tetap bertahan sampai dihapus secara eksplisit oleh pengguna."""
    r1 = _chat(client, "Aku tidak boleh makan babi.")
    sid = r1["session_id"]
    assert "babi" in r1["active_restrictions"]["pantangan"]

    # Sekadar bertanya kandungan babi TIDAK boleh menghapus pantangan babi
    r2 = _chat(client, "Sup Asam Pedas mengandung babi nggak?", sid)
    assert r2["intent"] == "cek_kandungan_bahan"
    assert "babi" in r2["active_restrictions"]["pantangan"]

    # Ganti topik masakan TIDAK boleh menghapus pantangan babi
    r3 = _chat(client, "Cari resep masakan Italia", sid)
    assert "babi" in r3["active_restrictions"]["pantangan"]

    # Tambah alergi kacang untuk memastikan hapus pantangan babi tidak menghapus alergi lain
    r1b = _chat(client, "Aku alergi kacang.", sid)
    assert "kacang" in r1b["active_restrictions"]["alergi"]

    # Penghapusan eksplisit hanya menghapus pantangan babi, alergi kacang tetap terjaga
    r4 = _chat(client, "Hapus pantangan babi", sid)
    assert r4["intent"] == "atur_pantangan"
    assert "babi" not in r4["active_restrictions"]["pantangan"]
    assert "kacang" in r4["active_restrictions"]["alergi"]

    client.delete(f"/api/sessions/{sid}")


def test_skenario_6_tidak_ada_resep_yang_sesuai_pantangan(client):
    """Skenario 6: Jika semua variasi resep yang diminta melanggar pantangan, jangan memaksakan rekomendasi."""
    r1 = _chat(client, "Aku tidak boleh makan babi, udang, dan telur.")
    sid = r1["session_id"]
    assert {"babi", "udang", "telur"}.issubset(set(r1["active_restrictions"]["pantangan"]))

    # Semua variasi Babi Asam Manis mengandung babi (dan/atau telur) -> tidak boleh direkomendasikan
    r2 = _chat(client, "Carikan resep Babi Asam Manis", sid)
    assert r2["picks"] == []
    low = r2["reply"].lower()
    assert "belum menemukan" in low or "tidak" in low

    client.delete(f"/api/sessions/{sid}")


def test_variasi_kalimat_dan_pemisahan_kategori_pantangan(client):
    """Pengenalan berbagai variasi kalimat informal/formal serta pemisahan alergi, pantangan, tidak_suka, dan diet."""
    r1 = _chat(client, "Aku alergi udang")
    sid = r1["session_id"]
    assert "udang" in r1["active_restrictions"]["alergi"]

    r2 = _chat(client, "Hindari alkohol", sid)
    assert r2["intent"] == "atur_pantangan"
    assert "alkohol" in r2["active_restrictions"]["pantangan"]

    r3 = _chat(client, "Aku tidak suka terong", sid)
    assert r3["intent"] == "atur_pantangan"
    assert "terong" in r3["active_restrictions"]["tidak_suka"]

    r4 = _chat(client, "Aku vegetarian", sid)
    assert r4["intent"] == "atur_pantangan"
    assert "vegetarian" in r4["active_restrictions"]["diet"]

    # Pastikan kategori tetap terpisah
    ar = r4["active_restrictions"]
    assert "udang" in ar["alergi"] and "udang" not in ar["pantangan"]
    assert "alkohol" in ar["pantangan"] and "alkohol" not in ar["alergi"]
    assert "terong" in ar["tidak_suka"]
    assert "vegetarian" in ar["diet"]

    # Permintaan resep eksplisit dengan pantangan -> langsung cari & lolos validasi
    r5 = _chat(client, "Tolong carikan resep tanpa telur")
    rec = get_recommender()
    store = RecipeStore(rec)
    assert r5["picks"]
    assert "telur" in r5["active_restrictions"]["pantangan"]
    for p in r5["picks"]:
        assert audit_recipe_dietary(rec, store, p["id"], ["telur"]).allowed

    client.delete(f"/api/sessions/{sid}")
    client.delete(f"/api/sessions/{r5['session_id']}")
