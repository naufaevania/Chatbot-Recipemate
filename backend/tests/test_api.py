import os, tempfile, types
os.environ["RECIPEMATE_DB"] = tempfile.mktemp(suffix=".db")
import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health(client):
    d = client.get("/api/health").json()
    assert d["status"] == "ok" and d["n_recipes"] == 1000


def test_chat_memory_flow(client):
    a = client.post("/api/chat", json={"message": "aku punya telur, tahu, bawang putih"}).json()
    assert a["picks"] and a["session_id"]
    b = client.post("/api/chat", json={"message": "bahan-bahannya apa saja?", "session_id": a["session_id"]}).json()
    assert b["intent"] == "tanya_bahan" and b["picks"][0]["id"] == a["picks"][0]["id"]
    msgs = client.get(f"/api/sessions/{a['session_id']}").json()["messages"]
    assert len(msgs) == 4
    assert client.delete(f"/api/sessions/{a['session_id']}").status_code == 200


def test_recipes_endpoints(client):
    lst = client.get("/api/recipes", params={"q": "rendang", "size": 3}).json()
    assert lst["total"] > 0
    d = client.get(f"/api/recipes/{lst['items'][0]['id']}").json()
    assert d["ingredients"] and d["steps"]
    assert client.get("/api/recipes/999999").status_code == 404


def test_empty_message_rejected(client):
    assert client.post("/api/chat", json={"message": "   "}).status_code == 422


def test_allergy_is_respected(client):
    r = client.post("/api/chat", json={"message": "aku punya ayam, kentang, wortel tapi alergi susu"}).json()
    from app.recommender import get_recommender
    rec = get_recommender()
    assert r["picks"] and all(rec.avoid_ok(p["id"], ["susu"]) for p in r["picks"])


def _chat(client, msg, sid=None):
    return client.post("/api/chat", json={"message": msg, "session_id": sid}).json()


def test_preference_pedas_dan_mudah(client):
    r = _chat(client, "aku ingin masak yang pedas")
    assert r["picks"] and "pedas" in r["entities"]["preferensi"]
    r = _chat(client, "aku ingin makanan gampang")
    assert r["picks"] and "mudah" in r["entities"]["preferensi"]


def test_resep_lainnya_bukan_nama_masakan(client):
    r = _chat(client, "resep lainnya")
    assert r["picks"] and not any("lainnya" in p["name"].lower() for p in r["picks"])


def test_kecap_manis_bukan_preferensi_manis(client):
    r = _chat(client, "bahan di rumah tempe, kecap manis, cabai rawit")
    assert "manis" not in r["entities"]["preferensi"] and any("tempe" in p["name"].lower() for p in r["picks"])


def test_refinement_vegetarian_tidak_dianggap_tanya_bahan(client):
    a = _chat(client, "resep masakan italia")
    b = _chat(client, "yang vegetarian saja", a["session_id"])
    assert b["intent"] != "tanya_bahan" and b["picks"] and all(p["country"] == "Italia" for p in b["picks"])


def test_negara_tidak_mengubah_pertanyaan_umum(client):
    r = _chat(client, "siapa presiden pertama indonesia?")
    assert r["intent"] == "di_luar_topik" and not r["picks"]


def test_pertanyaan_penggantian_dua_bahan(client):
    r = _chat(client, "kalau tempe diganti tahu bisa?")
    assert r["intent"] == "cari_pengganti_bahan" and "tahu" in r["reply"].lower() and "bisa" in r["reply"].lower()
    r = _chat(client, "kalau kecap manis diganti santan bisa?")
    assert "belum punya data" in r["reply"].lower()      # tanpa bukti, tidak boleh asal bilang bisa


def test_boleh_menyetujui_tawaran_sebelumnya(client):
    a = _chat(client, "gak ada santan, gantinya apa?")
    b = _chat(client, "boleh", a["session_id"])
    assert b["picks"] and "belum yakin" not in b["reply"].lower()
    c = _chat(client, "resep masakan italia")
    d = _chat(client, "mau", c["session_id"])
    assert d["intent"] == "tanya_bahan" and d["picks"][0]["id"] == c["picks"][0]["id"]


def test_ya_dengan_preferensi_tidak_dianggap_persetujuan(client):
    r = _chat(client, "ya pedas dong")
    assert r["picks"] and "pedas" in r["entities"]["preferensi"]
    r = _chat(client, "boleh")
    assert r["intent"] == "ok_tanpa_konteks" and not r["picks"]
