"""Tahap 7: Backend API RecipeMate (FastAPI)."""
from __future__ import annotations
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from .config import CORS_ORIGINS, GEMINI_MODEL, IMAGES_DIR, IMAGES_URL_PREFIX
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


class _CachedStatic(StaticFiles):
    """Gambar resep jarang berubah: izinkan cache browser 1 hari."""

    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        if resp.status_code == 200:
            resp.headers["Cache-Control"] = "public, max-age=86400"
        return resp


if IMAGES_DIR.is_dir():
    app.mount(IMAGES_URL_PREFIX, _CachedStatic(directory=str(IMAGES_DIR)), name="recipe-images")


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "gemini_enabled": svc.gemini.enabled,
        "gemini_model": GEMINI_MODEL if svc.gemini.enabled else None,
        "gemini_last_error": svc.gemini.last_error,
        "gemini_reason": svc.gemini.last_error_reason,
        "n_recipes": len(svc.rec.recipes),
        "n_images": len(svc.store.images),
        "intents": svc.intent.labels,
    }


@app.get("/api/gemini-test")
def gemini_test():
    """Diagnosis: panggil Gemini sekali dengan prompt sangat singkat dan tampilkan hasil/galatnya apa adanya."""
    if not svc.gemini.enabled:
        return {"ok": False, "error": "GEMINI_API_KEY belum terbaca oleh server (isi di backend/.env, lalu jalankan ulang uvicorn)."}
    try:
        r = svc.gemini._call(svc.gemini._contents([], "Balas hanya dengan satu kata: siap"), temperature=0.0, max_output_tokens=64)
        cands = getattr(r, "candidates", None) or []
        return {"ok": bool((r.text or "").strip()), "model": GEMINI_MODEL, "teks": r.text, "finish_reason": str(getattr(cands[0], "finish_reason", None)) if cands else None}
    except Exception as e:
        return {"ok": False, "model": GEMINI_MODEL, "error": f"{type(e).__name__}: {e}"}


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
