"""Tahap 7: Backend API RecipeMate (FastAPI)."""
from __future__ import annotations
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from .config import CORS_ORIGINS, GEMINI_MODEL, GEMINI_NLU_MODE
from .schemas import ChatIn, ChatOut, RegenerateIn
from .chat_service import ChatService

logging.basicConfig(level=logging.INFO)
svc: ChatService | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global svc
    svc = ChatService()
    yield


app = FastAPI(title="RecipeMate API", version="1.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "gemini_enabled": svc.gemini.enabled,
        "gemini_model": svc.gemini.model if svc.gemini.enabled else None,
        "gemini_nlu_mode": GEMINI_NLU_MODE if svc.gemini.enabled else "offline",
        "gemini_last_error": svc.gemini.last_error,
        "gemini_reason": svc.gemini.last_error_reason,
        "n_recipes": len(svc.rec.recipes),
        "intents": svc.intent.labels,
    }


@app.get("/api/gemini-test")
def gemini_test():
    """Diagnosis: panggil Gemini sekali dengan prompt sangat singkat dan tampilkan hasil/galatnya apa adanya."""
    if not svc.gemini.enabled:
        return {"ok": False, "error": "GEMINI_API_KEY belum terbaca oleh server (isi di backend/.env, lalu jalankan ulang uvicorn)."}
    try:
        r = svc.gemini._call(svc.gemini._contents([], "Balas hanya dengan satu kata: siap"), max_output_tokens=32)
        cands = getattr(r, "candidates", None) or []
        return {"ok": bool((r.text or "").strip()), "model": svc.gemini.model, "teks": r.text, "finish_reason": str(getattr(cands[0], "finish_reason", None)) if cands else None}
    except Exception as e:
        return {"ok": False, "model": svc.gemini.model, "error": f"{type(e).__name__}: {e}"}


@app.post("/api/chat", response_model=ChatOut)
def chat(body: ChatIn):
    return svc.handle(body.message, body.session_id, body.focus_recipe_id)


@app.post("/api/chat/regenerate", response_model=ChatOut)
def regenerate(body: RegenerateIn):
    res = svc.regenerate(body.session_id)
    if res is None:
        raise HTTPException(404, "Tidak ada pesan sebelumnya untuk dibuat ulang")
    return res


@app.get("/api/recipes")
def recipes(q: str = "", country: str = "", page: int = Query(1, ge=1), size: int = Query(24, ge=1, le=60)):
    return svc.store.list_page(q, country, page, size)


@app.get("/api/recipes/{key}")
def recipe_detail(key: int):
    d = svc.store.detail(key)
    if d is None:
        raise HTTPException(404, "Resep tidak ditemukan")
    return d


@app.get("/api/countries")
def countries():
    return svc.rec.countries


@app.get("/api/sessions")
def sessions():
    return svc.memory.sessions()


@app.get("/api/sessions/{sid}")
def session_messages(sid: str):
    msgs = svc.memory.messages(sid)
    if not msgs:
        raise HTTPException(404, "Sesi tidak ditemukan")
    state = svc.memory.state(sid)
    return {"session_id": sid, "messages": msgs, "focus_recipe": svc._focus_card(state)}


@app.delete("/api/sessions/{sid}")
def delete_session(sid: str):
    if not svc.memory.delete(sid):
        raise HTTPException(404, "Sesi tidak ditemukan")
    return {"deleted": sid}
