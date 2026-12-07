"""Pengujian integrasi Gemini API: mode mock (retry, rate-limit, fallback, anti-halusinasi) & mode live opsional."""
import os
import tempfile
import types

os.environ.setdefault("RECIPEMATE_DB", tempfile.mktemp(suffix=".db"))

import pytest
from app.chat_service import ChatService
from app.gemini_client import GeminiService
from app.memory import Memory
from app.schemas import Bahan, TurnUnderstanding


class _FakeModels:
    def __init__(self, handler):
        self._handler = handler

    def generate_content(self, model, contents, config):
        return self._handler(model, contents, config)


class _FakeClient:
    def __init__(self, handler):
        self.models = _FakeModels(handler)


def test_gemini_retry_recovers_from_429_rate_limit():
    calls = {"n": 0}

    def handler(model, contents, config):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("429 RESOURCE_EXHAUSTED: rate limit exceeded")
        return types.SimpleNamespace(text="Ini jawaban dari Gemini setelah retry!", candidates=[])

    gem = GeminiService(client=_FakeClient(handler))
    out = gem.answer("halo", [], "KONTEKS: tes")
    assert calls["n"] == 2
    assert out == "Ini jawaban dari Gemini setelah retry!"
    assert gem.last_error is None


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
    assert "AIza" not in r["reply"]


def test_gemini_multi_turn_mock_with_allergy_guardrail():
    """Gemini mock memproses multi-turn & rule extractor tetap menjaga keamanan alergi."""
    seen_prompts = []

    def handler(model, contents, config):
        # Cek apakah ini panggilan structured NLU (understand) atau jawaban (answer)
        schema = getattr(config, "response_schema", None)
        prompt_text = contents[-1].parts[0].text
        if schema is TurnUnderstanding:
            user_msg = prompt_text.split("PESAN TERBARU PENGGUNA:")[-1].lower()
            if "alergi" in user_msg or "telur" in user_msg:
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


@pytest.mark.skipif(not os.getenv("GEMINI_API_KEY"), reason="GEMINI_API_KEY tidak tersedia untuk pengujian live")
def test_live_gemini_multi_turn_connectivity():
    """Pengujian langsung ke Gemini API jika GEMINI_API_KEY tersedia."""
    svc = ChatService(memory=Memory(tempfile.mktemp(suffix=".db")))
    assert svc.gemini.enabled
    r1 = svc.handle("Aku punya telur, tepung, sama susu.")
    assert r1["used_gemini"] is True
    assert r1["answer_by"] == "gemini"
    assert r1["picks"]

    r2 = svc.handle("Yang kedua cara bikinnya gimana?", r1["session_id"])
    assert r2["used_gemini"] is True
    assert r2["picks"] and r2["picks"][0]["id"] == r1["picks"][1]["id"]
