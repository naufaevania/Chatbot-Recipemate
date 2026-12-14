import os, tempfile, types
os.environ["RECIPEMATE_DB"] = tempfile.mktemp(suffix=".db")
import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        from app.main import svc

        svc.require_online = False
        svc.gemini = types.SimpleNamespace(
            enabled=False,
            verified=False,
            last_error=None,
            last_error_reason="Gemini dinonaktifkan dalam fixture offline.",
        )
        yield c


def test_health(client):
    d = client.get("/api/health").json()
    assert d["status"] == "ok" and d["n_recipes"] == 1000
    assert isinstance(d["gemini_enabled"], bool)
    assert isinstance(d["gemini_verified"], bool)


def test_chat_memory_flow(client):
    a = client.post("/api/chat", json={"message": "aku punya telur, tahu, bawang putih"}).json()
    assert a["picks"] and a["session_id"]
    owner = a["owner_token"]
    b = client.post(
        "/api/chat",
        json={"message": "bahan-bahannya apa saja?", "session_id": a["session_id"]},
        headers={"X-RecipeMate-Owner": owner},
    ).json()
    assert b["intent"] == "tanya_bahan" and b["picks"][0]["id"] == a["picks"][0]["id"]
    msgs = client.get(
        f"/api/sessions/{a['session_id']}",
        headers={"X-RecipeMate-Owner": owner},
    ).json()["messages"]
    assert len(msgs) == 4
    assert client.delete(
        f"/api/sessions/{a['session_id']}",
        headers={"X-RecipeMate-Owner": owner},
    ).status_code == 200


def test_recipes_endpoints(client):
    lst = client.get("/api/recipes", params={"q": "rendang", "size": 3}).json()
    assert lst["total"] > 0
    d = client.get(f"/api/recipes/{lst['items'][0]['id']}").json()
    assert d["ingredients"] and d["steps"]
    assert client.get("/api/recipes/999999").status_code == 404


def test_empty_message_rejected(client):
    assert client.post("/api/chat", json={"message": "   "}).status_code == 422


def test_session_id_length_is_validated(client):
    assert client.post("/api/chat", json={"message": "halo", "session_id": "x" * 129}).status_code == 422


def test_allergy_is_respected(client):
    r = client.post("/api/chat", json={"message": "aku punya ayam, kentang, wortel tapi alergi susu"}).json()
    from app.recommender import get_recommender
    rec = get_recommender()
    assert r["picks"] and all(rec.avoid_ok(p["id"], ["susu"]) for p in r["picks"])


def _chat(client, msg, sid=None):
    owner = getattr(client, "_test_owner", None)
    headers = {"X-RecipeMate-Owner": owner} if owner else {}
    result = client.post("/api/chat", json={"message": msg, "session_id": sid}, headers=headers).json()
    if result.get("owner_token"):
        client._test_owner = result["owner_token"]
    return result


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


def test_gemini_test_sanitizes_provider_exceptions(client, monkeypatch):
    from app import main as main_module

    class BrokenGemini:
        enabled = True

        @staticmethod
        def _contents(history, text):
            return []

        @staticmethod
        def _call(contents, **kwargs):
            raise RuntimeError("request failed for AIzaSyFakeKeyValue123")

    monkeypatch.setattr(main_module.svc, "gemini", BrokenGemini())
    response = client.get("/api/gemini-test")
    assert response.status_code == 200
    assert "AIza" not in response.text
    assert "request failed" not in response.text
    assert response.json()["error"]


def test_gemini_test_success_marks_provider_verified(client, monkeypatch):
    from app import main as main_module

    class WorkingGemini:
        enabled = True
        verified = False
        last_error = None
        last_error_reason = None

        @staticmethod
        def _contents(history, text):
            return []

        @staticmethod
        def _call(contents, **kwargs):
            return types.SimpleNamespace(text="siap", candidates=[])

    monkeypatch.setattr(main_module.svc, "gemini", WorkingGemini())
    response = client.get("/api/gemini-test")
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert "AIza" not in response.text


def test_unauthenticated_session_api_is_local_only():
    from app import main as main_module
    previous_svc = main_module.svc
    try:
        with TestClient(app, client=("203.0.113.10", 54000)) as remote_client:
            assert remote_client.get("/api/sessions").status_code == 403
            assert remote_client.post("/api/chat", json={"message": "halo"}).status_code == 403
    finally:
        main_module.svc = previous_svc


def test_session_owner_cannot_be_guessed_or_deleted(client):
    first = client.post("/api/chat", json={"message": "aku punya ayam"}).json()
    sid = first["session_id"]
    owner = first["owner_token"]
    wrong = "0" * 32

    assert client.get(
        f"/api/sessions/{sid}",
        headers={"X-RecipeMate-Owner": wrong},
    ).status_code == 403
    assert client.post(
        "/api/chat",
        json={"message": "bahan-bahannya apa?", "session_id": sid},
        headers={"X-RecipeMate-Owner": wrong},
    ).status_code == 403
    assert client.delete(
        f"/api/sessions/{sid}",
        headers={"X-RecipeMate-Owner": wrong},
    ).status_code == 403
    assert client.delete(
        f"/api/sessions/{sid}",
        headers={"X-RecipeMate-Owner": owner},
    ).status_code == 200


def test_online_chat_fails_clearly_when_gemini_is_not_configured(client, monkeypatch):
    from app.main import svc

    class DisabledGemini:
        enabled = False
        last_error_reason = "GEMINI_API_KEY belum dikonfigurasi; chat Gemini online belum tersedia."

    monkeypatch.setattr(svc, "gemini", DisabledGemini())
    monkeypatch.setattr(svc, "require_online", True)
    response = client.post("/api/chat", json={"message": "Saya punya tahu dan telur"})
    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["detail"]
    assert "AIza" not in response.text
