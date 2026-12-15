"""Pengujian integrasi Gemini API: mode mock (retry, rate-limit, fallback, anti-halusinasi) & mode live opsional."""
import os
import tempfile
import types

os.environ.setdefault("RECIPEMATE_DB", tempfile.mktemp(suffix=".db"))

import pytest
from app.chat_service import ChatService, OnlineGeminiUnavailable
from app.gemini_client import GeminiService
from app.memory import Memory
from app.schemas import Bahan, GeneratedIngredient, GeneratedRecipe, GeneratedRecipeResponse, TurnUnderstanding
from app.config import GEMINI_API_KEY, GEMINI_MODEL

RUN_LIVE_GEMINI = bool(GEMINI_API_KEY and os.getenv("RECIPEMATE_RUN_LIVE_GEMINI") == "1")


class _FakeModels:
    def __init__(self, handler):
        self._handler = handler

    def generate_content(self, model, contents, config):
        return self._handler(model, contents, config)


class _FakeClient:
    def __init__(self, handler):
        self.models = _FakeModels(handler)


def test_gemini_35_flash_config_omits_deprecated_temperature_and_disables_afc():
    """Gemini 3.5 Flash memakai thinking_level (bukan thinking_budget=0), tanpa temperature, dan AFC nonaktif."""
    seen = {}

    def handler(model, contents, config):
        seen["model"] = model
        seen["config"] = config
        return types.SimpleNamespace(text="siap", candidates=[])

    gem = GeminiService(client=_FakeClient(handler))
    out = gem.answer("halo", [], "KONTEKS: tes")
    assert out == "siap"
    assert seen["model"] == GEMINI_MODEL
    assert GEMINI_MODEL == "gemini-3.5-flash-lite"
    cfg = seen["config"]
    assert getattr(cfg, "temperature", None) is None
    afc = getattr(cfg, "automatic_function_calling", None)
    assert afc is not None and getattr(afc, "disable", False) is True
    th = getattr(cfg, "thinking_config", None)
    assert th is not None and getattr(th, "thinking_budget", None) is None
    assert getattr(th, "thinking_level", None) is not None


def test_gemini_error_logging_redacts_secrets_and_includes_http_status(caplog):
    class _FakeHttpError(RuntimeError):
        code = 400
        status = "INVALID_ARGUMENT"
        message = "Invalid argument for key AQ.Ab8RN6FakeSecretToken1234567890abcdef"

    def handler(model, contents, config):
        raise _FakeHttpError("400 INVALID_ARGUMENT")

    gem = GeminiService(client=_FakeClient(handler))
    with caplog.at_level("WARNING", logger="recipemate.gemini"):
        assert gem.answer("halo", [], "KONTEKS: tes") is None

    assert gem.last_error == "answer (invalid_request): _FakeHttpError [HTTP 400]"
    assert "HTTP 400" in (gem.last_error_reason or "")
    joined = "\n".join(r.message for r in caplog.records)
    assert "http=400" in joined
    assert "INVALID_ARGUMENT" in joined
    assert "AQ.Ab8RN6FakeSecretToken" not in joined
    assert "[REDACTED]" in joined


def test_gemini_retry_recovers_from_transient_error():
    calls = {"n": 0}

    def handler(model, contents, config):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("503 Service Unavailable")
        return types.SimpleNamespace(text="Ini jawaban dari Gemini setelah retry!", candidates=[])

    gem = GeminiService(client=_FakeClient(handler))
    out = gem.answer("halo", [], "KONTEKS: tes")
    assert calls["n"] == 2
    assert out == "Ini jawaban dari Gemini setelah retry!"
    assert gem.last_error is None


def test_gemini_rate_limit_is_not_retried_and_has_clear_reason():
    calls = {"n": 0}

    def handler(model, contents, config):
        calls["n"] += 1
        raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")

    gem = GeminiService(client=_FakeClient(handler))
    assert gem.answer("halo", [], "KONTEKS: tes") is None

    assert calls["n"] == 1
    assert gem.last_error.startswith("answer (rate_limit):")
    assert "batas penggunaan" in gem.last_error_reason.lower()


def test_online_mode_does_not_return_canned_answer_after_gemini_rate_limit():
    def handler(model, contents, config):
        raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")

    gem = GeminiService(client=_FakeClient(handler))
    svc = ChatService(gemini=gem, memory=Memory(tempfile.mktemp(suffix=".db")), require_online=True)

    with pytest.raises(OnlineGeminiUnavailable, match="batas penggunaan"):
        svc.handle("halo")


def test_gemini_failure_falls_back_transparently_without_exposing_secret():
    def handler(model, contents, config):
        raise RuntimeError("503 Service Unavailable for AIzaSyFakeKeyValue123")

    gem = GeminiService(client=_FakeClient(handler))
    svc = ChatService(gemini=gem, memory=Memory(tempfile.mktemp(suffix=".db")))
    r = svc.handle("aku punya telur dan tahu")

    assert r["picks"]
    assert r["used_gemini"] is False
    assert r["answer_by"] == "templat"
    assert r["fallback_reason"] is not None
    assert "AIza" not in (r["fallback_reason"] or "")
    assert "AIza" not in (gem.last_error or "")
    assert "AIza" not in r["reply"]


def test_gemini_nlu_success_does_not_mark_a_template_answer_as_gemini():
    def handler(model, contents, config):
        if getattr(config, "response_schema", None) is TurnUnderstanding:
            parsed = TurnUnderstanding(intent="rekomendasi_resep")
            return types.SimpleNamespace(parsed=parsed, text=parsed.model_dump_json(), candidates=[])
        raise RuntimeError("503 Service Unavailable for AIzaSyFakeKeyValue123")

    gem = GeminiService(client=_FakeClient(handler))
    svc = ChatService(gemini=gem, memory=Memory(tempfile.mktemp(suffix=".db")))
    result = svc.handle("rekomendasikan resep yang mudah")

    assert result["answer_by"] == "templat"
    assert result["used_gemini"] is False
    assert "AIza" not in result["fallback_reason"]
    assert "AIza" not in (gem.last_error or "")


def test_gemini_multi_turn_mock_with_allergy_guardrail():
    """Gemini mock memproses multi-turn & rule extractor tetap menjaga keamanan alergi."""
    seen_prompts = []

    def handler(model, contents, config):
        # Cek apakah ini panggilan structured NLU (understand) atau jawaban (answer)
        schema = getattr(config, "response_schema", None)
        prompt_text = contents[-1].parts[0].text
        if schema is TurnUnderstanding:
            latest_message = prompt_text.split("PESAN TERBARU PENGGUNA:")[-1].lower()
            if "alergi" in latest_message or "telur" in latest_message:
                # Sengaja kosongkan bahan_dikecualikan dari Gemini untuk menguji pengaman RuleExtractor
                parsed = TurnUnderstanding(
                    intent="rekomendasi_resep",
                    bahan=[Bahan(nama="ayam"), Bahan(nama="kentang")],
                    bahan_dikecualikan=[],
                )
            else:
                parsed = TurnUnderstanding(
                    intent="tanya_cara_masak",
                    referensi="resep_ke_n",
                    nomor_resep=2,
                )
            return types.SimpleNamespace(parsed=parsed, text=parsed.model_dump_json(), candidates=[])
        seen_prompts.append(prompt_text)
        return types.SimpleNamespace(
            text="Berdasarkan data resep di RecipeMate, **langkah** memasaknya dimulai dari menyiapkan bahan terlebih dahulu.",
            candidates=[],
        )

    gem = GeminiService(client=_FakeClient(handler))
    svc = ChatService(gemini=gem, memory=Memory(tempfile.mktemp(suffix=".db")))

    r1 = svc.handle("aku punya ayam dan kentang tapi alergi susu")
    assert r1["used_gemini"] is True
    assert r1["answer_by"] == "gemini"
    assert "susu" in r1["entities"]["bahan_dikecualikan"]
    assert all(svc.rec.avoid_ok(p["id"], ["susu"]) for p in r1["picks"])

    r2 = svc.handle("yang kedua cara bikinnya gimana?", r1["session_id"])
    assert r2["used_gemini"] is True
    assert r2["picks"] and len(r1["picks"]) > 1
    assert r2["picks"][0]["id"] == r1["picks"][1]["id"]
    # Pastikan konteks sesi aktif terkirim ke Gemini
    assert any("MEMORI & PREFERENSI PENGGUNA" in p and "susu" in p.lower() for p in seen_prompts)


def test_gemini_generates_structured_pantry_recipes_with_server_checked_availability():
    def handler(model, contents, config):
        schema = getattr(config, "response_schema", None)
        if schema is TurnUnderstanding:
            parsed = TurnUnderstanding(
                intent="cari_resep",
                bahan=[Bahan(nama="tahu"), Bahan(nama="telur")],
                bahan_dikecualikan=["kacang"],
            )
        elif schema is GeneratedRecipeResponse:
            parsed = GeneratedRecipeResponse(
                recipes=[
                    GeneratedRecipe(
                        name="Tumis Tahu Telur",
                        description="Tumis sederhana yang memanfaatkan tahu dan telur.",
                        time_minutes=15,
                        servings=2,
                        ingredients=[
                            GeneratedIngredient(name="tahu", quantity="200", unit="g"),
                            GeneratedIngredient(name="telur", quantity="2", unit="butir"),
                            GeneratedIngredient(name="bawang putih", quantity="2", unit="siung"),
                        ],
                        steps=["Potong tahu dan siapkan telur.", "Tumis bawang, masukkan tahu dan telur, lalu masak hingga matang."],
                    ),
                    GeneratedRecipe(
                        name="Tumis bawang",
                        description="Tumis bawang putih sederhana.",
                        time_minutes=8,
                        servings=1,
                        ingredients=[GeneratedIngredient(name="bawang putih", quantity="2", unit="siung")],
                        steps=["Iris bawang putih.", "Tumis sampai harum."],
                    ),
                    GeneratedRecipe(
                        name="Tahu saus kacang",
                        description="Tahu dengan saus kacang.",
                        time_minutes=15,
                        servings=2,
                        ingredients=[
                            GeneratedIngredient(name="tahu", quantity="200", unit="g"),
                            GeneratedIngredient(name="kacang tanah", quantity="2", unit="sdm"),
                        ],
                        steps=["Siapkan tahu dan kacang.", "Masak hingga matang."],
                    ),
                ]
            )
        else:
            return types.SimpleNamespace(text="Jawaban Gemini", candidates=[])
        return types.SimpleNamespace(parsed=parsed, text=parsed.model_dump_json(), candidates=[])

    memory = Memory(tempfile.mktemp(suffix=".db"))
    svc = ChatService(
        gemini=GeminiService(client=_FakeClient(handler)), memory=memory, require_online=True, generate_pantry_recipes=True
    )
    result = svc.handle("Saya punya tahu dan telur, saya alergi kacang")

    assert result["used_gemini"] is True
    assert result["answer_by"] == "gemini"
    assert result["picks"] == []
    recipe = result["generated_recipes"][0]
    assert len(result["generated_recipes"]) == 2
    assert result["generated_recipes"][1]["name"] == "Tumis bawang"
    assert "kacang" in memory.state(result["session_id"])["allergies"]
    assert [item["available"] for item in recipe["ingredients"]] == [True, True, False]
    saved_ai = memory.messages(result["session_id"])[-1]
    assert saved_ai["generated_recipes"][0]["name"] == "Tumis Tahu Telur"


@pytest.mark.skipif(not RUN_LIVE_GEMINI, reason="Set GEMINI_API_KEY dan RECIPEMATE_RUN_LIVE_GEMINI=1 untuk tes live")
def test_live_gemini_multi_turn_connectivity():
    """Pengujian langsung ke Gemini API jika GEMINI_API_KEY tersedia."""
    svc = ChatService(memory=Memory(tempfile.mktemp(suffix=".db")))
    assert svc.gemini.enabled
    r1 = svc.handle("Aku punya telur, tepung, sama susu.")
    assert r1["used_gemini"] is True
    assert r1["answer_by"] == "gemini"
    assert r1["generated_recipes"]

    r2 = svc.handle("Yang kedua cara bikinnya gimana?", r1["session_id"])
    assert r2["used_gemini"] is True
    assert r2["reply"].strip()
    assert r1["generated_recipes"][1]["name"] in r2["context"]


@pytest.mark.skipif(not RUN_LIVE_GEMINI, reason="Set GEMINI_API_KEY dan RECIPEMATE_RUN_LIVE_GEMINI=1 untuk tes live")
def test_live_gemini_requested_conversation_sequences():
    """Run the three requested contextual conversations against the real Gemini service."""
    svc = ChatService(memory=Memory(tempfile.mktemp(suffix=".db")))
    assert svc.gemini.enabled

    sequences = [
        [
            "Aku punya telur, tepung, dan susu.",
            "Yang gampang aja.",
            "Yang kedua gimana cara bikinnya?",
            "Susunya bisa diganti nggak?",
            "Kalau nggak punya mentega?",
            "Terus kalau mau lebih manis?",
            "Ada resep lain yang mirip?",
        ],
        [
            "Aku alergi kacang.",
            "Cari resep masakan Thailand.",
            "Yang vegetarian ada?",
            "Ada yang tidak pedas?",
            "Cari alternatif lain.",
        ],
        [
            "Bagaimana cara membuat carbonara?",
            "Kenapa carbonara autentik tidak menggunakan krim?",
            "Kalau tidak punya Pecorino Romano bagaimana?",
            "Bisa dibuat versi halal?",
        ],
    ]

    for sequence in sequences:
        sid = None
        previous = None
        for index, text in enumerate(sequence):
            result = svc.handle(text, sid)
            sid = result["session_id"]
            assert result["answer_by"] == "gemini", (text, result["answer_by"], result["fallback_reason"])
            assert result["used_gemini"] is True
            if index == 0:
                assert result["reply"].strip()
            if sequence[0] == "Aku alergi kacang." and index > 0:
                assert all(svc.rec.avoid_ok(p["id"], ["kacang"]) for p in result["picks"])
            if sequence[0] == "Aku punya telur, tepung, dan susu." and text == "Yang kedua gimana cara bikinnya?":
                assert previous and result["used_gemini"] and previous["generated_recipes"][1]["name"] in result["context"]
            if sequence[0] == "Aku punya telur, tepung, dan susu." and text == "Ada resep lain yang mirip?":
                assert result["generated_recipes"]
                previous_names = {r["name"] for r in previous["generated_recipes"]}
                assert all(r["name"] not in previous_names for r in result["generated_recipes"])
            previous = result
