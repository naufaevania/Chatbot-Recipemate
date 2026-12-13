"""Pengujian menyeluruh kecerdasan percakapan, memori multi-turn, rekomendasi multi-kendala, pengetahuan kuliner, dan endpoint API."""
import os
import tempfile
from types import SimpleNamespace

os.environ.setdefault("RECIPEMATE_DB", tempfile.mktemp(suffix=".db"))

import pytest
from fastapi.testclient import TestClient
from app.main import app

_OWNER_TOKENS = {}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        from app.main import svc

        svc.require_online = False
        svc.gemini = SimpleNamespace(
            enabled=False,
            verified=False,
            last_error=None,
            last_error_reason="Gemini dinonaktifkan dalam fixture offline.",
        )
        yield c


def _chat(client, msg, sid=None, focus=None):
    payload = {"message": msg, "session_id": sid}
    if focus is not None:
        payload["focus_recipe_id"] = focus
    headers = {"X-RecipeMate-Owner": _OWNER_TOKENS[sid]} if sid and sid in _OWNER_TOKENS else {}
    res = client.post("/api/chat", json=payload, headers=headers)
    assert res.status_code == 200, res.text
    result = res.json()
    if result.get("owner_token"):
        _OWNER_TOKENS[result["session_id"]] = result["owner_token"]
    return result


def _headers(sid):
    token = _OWNER_TOKENS.get(sid)
    return {"X-RecipeMate-Owner": token} if token else {}


def test_multi_turn_7_step_cooking_conversation(client):
    """Skenario utama 7 giliran berturut-turut tanpa kehilangan konteks resep."""
    # 1. Bahan awal
    t1 = _chat(client, "Aku punya telur, tepung, sama susu.")
    sid = t1["session_id"]
    assert t1["picks"]
    assert {"telur", "tepung terigu", "susu"}.issubset({b["nama"] for b in t1["entities"]["bahan"]})

    # 2. Penyaringan preferensi ("Yang gampang aja.")
    t2 = _chat(client, "Yang gampang aja.", sid)
    assert t2["picks"]
    assert "mudah" in t2["entities"]["preferensi"]

    # 3. Pilih resep kedua & tanya cara bikinnya
    assert len(t2["picks"]) >= 2
    second_recipe = t2["picks"][1]
    t3 = _chat(client, "Yang kedua gimana cara bikinnya?", sid)
    assert t3["intent"] == "tanya_cara_masak"
    assert t3["picks"] and t3["picks"][0]["id"] == second_recipe["id"]

    # 4. Pengganti bahan merujuk susu di resep aktif
    t4 = _chat(client, "Susunya bisa diganti nggak?", sid)
    assert t4["intent"] == "cari_pengganti_bahan"
    assert "susu" in t4["reply"].lower()
    assert second_recipe["name"].lower() in t4["reply"].lower()
    assert t4["focus_recipe"] and t4["focus_recipe"]["id"] == second_recipe["id"]

    # 5. Pengganti bahan lain sambil menjaga konteks resep
    t5 = _chat(client, "Kalau nggak punya mentega?", sid)
    assert t5["intent"] == "cari_pengganti_bahan"
    assert "mentega" in t5["reply"].lower() or "margarin" in t5["reply"].lower()
    assert t5["focus_recipe"] and t5["focus_recipe"]["id"] == second_recipe["id"]

    # 6. Modifikasi rasa pada resep yang sama (bukan cari resep acak!)
    t6 = _chat(client, "Terus kalau mau lebih manis?", sid)
    assert t6["intent"] == "modifikasi_resep"
    assert second_recipe["name"].lower() in t6["reply"].lower()
    assert t6["focus_recipe"] and t6["focus_recipe"]["id"] == second_recipe["id"]

    # 7. Cari resep lain yang mirip
    t7 = _chat(client, "Ada resep lain yang mirip?", sid)
    assert t7["picks"]
    assert all(p["id"] != second_recipe["id"] for p in t7["picks"])

    assert client.delete(f"/api/sessions/{sid}", headers=_headers(sid)).status_code == 200


def test_persistent_allergy_across_topic_switch(client):
    """Alergi harus tetap diingat meski pengguna berpindah topik masakan dalam sesi yang sama."""
    from app.recommender import get_recommender
    rec = get_recommender()
    almond = next(key for key, name in rec.names.items() if "horchata almond" in name)
    assert not rec.avoid_ok(almond, ["kacang"])

    t1 = _chat(client, "Aku alergi kacang, punya ayam dan kentang.")
    sid = t1["session_id"]
    assert t1["picks"] and all(rec.avoid_ok(p["id"], ["kacang"]) for p in t1["picks"])
    from app.main import svc
    assert "kacang" in svc.memory.state(sid)["allergies"]

    t2 = _chat(client, "Ganti topik, cari resep masakan Thailand dong", sid)
    assert t2["picks"]
    assert all(p["country"] == "Thailand" for p in t2["picks"])
    assert all(rec.avoid_ok(p["id"], ["kacang"]) for p in t2["picks"])

    client.delete(f"/api/sessions/{sid}", headers=_headers(sid))


def test_exclusion_is_a_prohibition_not_an_allergy(client):
    """"Tanpa susu" dicatat sebagai pantangan sesi (kategori 'pantangan'), bukan alergi medis."""
    from app.main import svc

    first = _chat(client, "Buat resep tanpa susu.")
    sid = first["session_id"]
    assert "susu" in first["entities"]["bahan_dikecualikan"]
    state = svc.memory.state(sid)
    assert state["allergies"] == []
    assert "susu" in state["prohibitions"]
    assert all(svc.rec.avoid_ok(p["id"], ["susu"]) for p in first["picks"])
    client.delete(f"/api/sessions/{sid}", headers=_headers(sid))

    mixed = _chat(client, "Aku alergi kacang, tapi buat resep tanpa susu.")
    mixed_state = svc.memory.state(mixed["session_id"])
    assert mixed_state["allergies"] == ["kacang"]
    assert "susu" in mixed_state["prohibitions"]
    client.delete(f"/api/sessions/{mixed['session_id']}", headers=_headers(mixed["session_id"]))


def test_pantry_tracks_confirmed_inventory_not_ingredient_mentions(client):
    from app.main import svc

    question = _chat(client, "Apa fungsi susu dalam kue?")
    assert svc.memory.state(question["session_id"])["pantry_ingredients"] == []

    inventory = _chat(client, "Saya cuma punya nasi dan kecap manis.")
    sid = inventory["session_id"]
    pantry_before = svc.memory.state(sid)["pantry_ingredients"]
    assert "nasi" in pantry_before and "kecap manis" in pantry_before

    _chat(client, "Cari resep tanpa susu.", sid)
    assert svc.memory.state(sid)["pantry_ingredients"] == pantry_before


def test_diet_profile_only_persists_explicit_personal_restrictions(client):
    from app.main import svc

    temporary = _chat(client, "Cari resep vegetarian.")
    temp_sid = temporary["session_id"]
    assert "vegetarian" in temporary["entities"]["diet"]
    assert svc.memory.state(temp_sid)["diet_profile"] == []

    declared = _chat(client, "Aku vegetarian, cari masakan Thailand.")
    declared_sid = declared["session_id"]
    assert "vegetarian" in svc.memory.state(declared_sid)["diet_profile"]
    following = _chat(client, "Ganti topik, cari resep Thailand yang lain.", declared_sid)
    assert following["picks"]
    assert all(svc.rec.diet_ok(p["id"], "vegetarian") for p in following["picks"])
    client.delete(f"/api/sessions/{temp_sid}", headers=_headers(temp_sid))
    client.delete(f"/api/sessions/{declared_sid}", headers=_headers(declared_sid))


def test_recipe_modification_phrasings_preserve_active_recipe(client):
    first = _chat(client, "resep rendang daging sapi")
    sid = first["session_id"]
    assert first["picks"]
    recipe_id = first["picks"][0]["id"]

    for text in (
        "Bagaimana cara membuat resep ini lebih tidak pedas?",
        "Bisa kurang pedas?",
        "Jangan terlalu manis.",
        "Buat lebih gurih.",
        "Kurangi garam.",
        "Bikin lebih creamy.",
        "Tidak terlalu berminyak.",
        "Buat lebih sehat.",
    ):
        response = _chat(client, text, sid)
        assert response["intent"] == "modifikasi_resep", (text, response)
        assert response["focus_recipe"] and response["focus_recipe"]["id"] == recipe_id

    client.delete(f"/api/sessions/{sid}", headers=_headers(sid))


def test_multi_constraint_english_and_indonesian(client):
    """Dukungan kendala gabungan (bahan + negara + diet + mudah) dalam bahasa Inggris maupun Indonesia."""
    from app.recommender import get_recommender
    from app.prefs import PrefFilter
    rec = get_recommender()
    pf = PrefFilter(rec)

    r1 = _chat(client, "I have eggs and potatoes, want something Japanese, vegetarian, and easy to make")
    # Periksa entitas terekstrak lengkap
    assert {"telur", "kentang"}.issubset({b["nama"] for b in r1["entities"]["bahan"]})
    assert "Jepang" in r1["entities"]["negara"]
    assert "vegetarian" in r1["entities"]["diet"]
    assert "mudah" in r1["entities"]["preferensi"]
    for p in r1["picks"]:
        assert p["country"] == "Jepang"
        assert rec.diet_ok(p["id"], "vegetarian")
        assert pf.ok(p["id"], ["mudah"])

    r2 = _chat(client, "aku punya telur dan tahu, mau yang vegetarian dan tidak pedas")
    assert r2["picks"]
    for p in r2["picks"]:
        assert rec.diet_ok(p["id"], "vegetarian")
        assert pf.ok(p["id"], ["tidak_pedas"])

    client.delete(f"/api/sessions/{r1['session_id']}", headers=_headers(r1["session_id"]))
    client.delete(f"/api/sessions/{r2['session_id']}", headers=_headers(r2["session_id"]))


def test_culinary_knowledge_questions(client):
    """Pertanyaan teknik masak, fungsi bahan, penyimpanan, meal prep, dan troubleshooting."""
    cases = [
        ("Kenapa kue saya bantat?", ("overmixing", "pengembang", "bantat")),
        ("Apa bedanya baking powder dan baking soda?", ("asam", "baking soda", "baking powder")),
        ("Bagaimana cara membuat nasi goreng lebih enak?", ("nasi", "wajan", "api")),
        ("Bisakah membuat pancake tanpa susu?", ("pancake", "susu", "air")),
        ("Apa yang bisa dimasak dari nasi sisa?", ("nasi", "goreng")),
        ("Bahan apa yang bisa disiapkan sebelumnya untuk meal prep?", ("bumbu", "simpan", "freezer")),
        ("Bagaimana cara membuat carbonara yang autentik?", ("carbonara", "telur", "keju")),
    ]
    for q, keywords in cases:
        r = _chat(client, q)
        assert r["intent"] in {"tanya_kuliner", "cari_resep", "cari_pengganti_bahan"}, (q, r)
        if q == "Apa bedanya baking powder dan baking soda?":
            assert r["intent"] == "tanya_kuliner"
        low = r["reply"].lower()
        assert any(k in low for k in keywords), (q, r["reply"])
        client.delete(f"/api/sessions/{r['session_id']}", headers=_headers(r["session_id"]))


def test_recipe_scaling_and_modifications(client):
    """Modifikasi porsi, kepedasan, dan versi vegetarian dari resep aktif."""
    r1 = _chat(client, "resep rendang daging sapi")
    sid = r1["session_id"]
    assert r1["picks"]

    r2 = _chat(client, "Bisakah resep ini diubah untuk 2 porsi?", sid)
    assert r2["intent"] == "modifikasi_resep"
    assert "2 porsi" in r2["reply"].lower() or "proporsional" in r2["reply"].lower()

    r3 = _chat(client, "Bagaimana cara membuat resep ini lebih tidak pedas?", sid)
    assert r3["intent"] == "modifikasi_resep"
    assert "cabai" in r3["reply"].lower() or "pedas" in r3["reply"].lower()

    r4 = _chat(client, "Bagaimana cara bikin versi vegetarian?", sid)
    assert r4["intent"] == "modifikasi_resep"
    assert "tahu" in r4["reply"].lower() or "jamur" in r4["reply"].lower()

    client.delete(f"/api/sessions/{sid}", headers=_headers(sid))


def test_regenerate_and_session_restore(client):
    """Endpoint regenerate tidak menduplikasi pesan user dan sesi menyimpan metadata lengkap."""
    r1 = _chat(client, "aku punya ayam dan wortel")
    sid = r1["session_id"]
    r2 = client.post(
        "/api/chat/regenerate",
        json={"session_id": sid},
        headers=_headers(sid),
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["picks"]

    sess = client.get(f"/api/sessions/{sid}", headers=_headers(sid)).json()
    assert len(sess["messages"]) == 2
    assert sess["messages"][0]["role"] == "user"
    assert sess["messages"][1]["role"] == "ai"
    assert "quick_replies" in sess["messages"][1]
    assert "answer_by" in sess["messages"][1]

    client.delete(f"/api/sessions/{sid}", headers=_headers(sid))


def test_focus_recipe_from_detail_page(client):
    """Pertanyaan dari halaman detail resep memakai focus_recipe_id dengan tepat."""
    lst = client.get("/api/recipes", params={"q": "pancake", "size": 1}).json()
    rid = lst["items"][0]["id"]
    r = _chat(client, "kalau tidak pakai susu gantinya apa?", focus=rid)
    assert r["focus_recipe"] and r["focus_recipe"]["id"] == rid
    assert "reply_to" not in r
    assert r["picks"] == []
    assert lst["items"][0]["name"].lower() in r["reply"].lower()

    # Pertanyaan lanjutan takaran tetap pada resep yang sama tanpa memunculkan kartu resep duplikat
    r2 = _chat(client, "Kalau takarannya sama?", r["session_id"], focus=rid)
    assert r2["intent"] == "tanya_takaran"
    assert r2["focus_recipe"] and r2["focus_recipe"]["id"] == rid
    assert r2["picks"] == []

    # Riwayat sesi menyimpan context_recipe HANYA pada pesan pertama, tidak berulang pada pesan lanjutan
    sess = client.get(f"/api/sessions/{r['session_id']}", headers=_headers(r["session_id"])).json()
    assert sess["explicit_focus_recipe"] and sess["explicit_focus_recipe"]["id"] == rid
    user_msgs = [m for m in sess["messages"] if m["role"] == "user"]
    assert len(user_msgs) == 2
    assert user_msgs[0]["context_recipe"] and user_msgs[0]["context_recipe"]["id"] == rid
    assert user_msgs[1]["context_recipe"] is None

    # Chat biasa tanpa focus_recipe_id tidak menyimpan context_recipe
    normal = _chat(client, "aku punya telur dan tahu")
    normal_sess = client.get(f"/api/sessions/{normal['session_id']}", headers=_headers(normal["session_id"])).json()
    assert normal_sess["explicit_focus_recipe"] is None
    assert normal_sess["messages"][0]["context_recipe"] is None
    client.delete(f"/api/sessions/{normal['session_id']}", headers=_headers(normal["session_id"]))

    # Menghapus fokus resep secara eksplisit membersihkan konteks di backend
    res_clear = client.post(
        "/api/chat",
        json={"message": "halo", "session_id": r["session_id"], "clear_focus": True},
        headers=_headers(r["session_id"]),
    )
    assert res_clear.status_code == 200
    assert res_clear.json()["focus_recipe"] is None
    sess_after = client.get(f"/api/sessions/{r['session_id']}", headers=_headers(r["session_id"])).json()
    assert sess_after["explicit_focus_recipe"] is None

    client.delete(f"/api/sessions/{r['session_id']}", headers=_headers(r["session_id"]))


def test_health_exposes_safe_gemini_status(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok"
    assert "gemini_enabled" in h
    assert "gemini_reason" in h
    assert "AIza" not in str(h)
