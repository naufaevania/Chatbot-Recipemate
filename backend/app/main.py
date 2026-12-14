"""Tahap 7: Backend API RecipeMate (FastAPI)."""
from __future__ import annotations
import ipaddress
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from .config import (
    ALLOW_REMOTE_SESSIONS,
    CORS_ORIGINS,
    GEMINI_MODEL,
    GENERATE_PANTRY_RECIPES,
    IMAGES_DIR,
    IMAGES_URL_PREFIX,
    ONLINE_MODE_REQUIRED,
)
from .gemini_client import _error_detail_for_log, _error_http_status, _redact_secrets, _safe_error, _sanitize_error
from .schemas import ChatIn, ChatOut, RegenerateIn
from .chat_service import ChatService, OnlineGeminiUnavailable

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("recipemate.api")
svc: ChatService | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global svc
    svc = ChatService(require_online=ONLINE_MODE_REQUIRED, generate_pantry_recipes=GENERATE_PANTRY_RECIPES)
    yield


app = FastAPI(title="RecipeMate API", version="1.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)


@app.exception_handler(Exception)
async def sanitized_exception_handler(request: Request, exc: Exception):
    logging.getLogger("recipemate.api").exception("Unhandled API error")
    return JSONResponse(
        status_code=500,
        content={"detail": "Terjadi gangguan internal pada server."},
    )

SESSION_PATHS = ("/api/chat", "/api/chat/regenerate", "/api/sessions")


@app.middleware("http")
async def restrict_session_api_to_localhost(request: Request, call_next):
    """Session APIs are unauthenticated and therefore only supported for local/demo use."""
    path = request.url.path
    if ALLOW_REMOTE_SESSIONS:
        return await call_next(request)
    if any(path == prefix or path.startswith(prefix + "/") for prefix in SESSION_PATHS):
        host = request.client.host if request.client else ""
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = host == "testclient"
        if not local:
            return JSONResponse(
                status_code=403,
                content={"detail": "Sesi RecipeMate hanya tersedia untuk penggunaan lokal/demo."},
            )
    return await call_next(request)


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
        "gemini_verified": svc.gemini.verified,
        "gemini_model": GEMINI_MODEL if svc.gemini.enabled else None,
        "online_mode_required": svc.require_online,
        "gemini_last_error": svc.gemini.last_error,
        "gemini_reason": svc.gemini.last_error_reason,
        "n_recipes": len(svc.rec.recipes),
        "n_images": len(svc.store.images),
        "intents": svc.intent.labels,
    }


@app.get("/api/gemini-test")
def gemini_test():
    """Diagnosis Gemini tanpa mengembalikan isi exception atau kredensial."""
    if not svc.gemini.enabled:
        return {"ok": False, "error": "GEMINI_API_KEY belum terbaca oleh server (isi di backend/.env, lalu jalankan ulang uvicorn)."}
    try:
        r = svc.gemini._call(svc.gemini._contents([], "Balas hanya dengan satu kata: siap"), max_output_tokens=256)
        cands = getattr(r, "candidates", None) or []
        text = _redact_secrets(r.text or "")
        if not text.strip():
            svc.gemini.last_error = "test (empty_response)"
            svc.gemini.last_error_reason = "Gemini mengembalikan respons kosong."
            return {"ok": False, "model": GEMINI_MODEL, "error": "empty_response"}
        svc.gemini.verified = True
        svc.gemini.last_error = None
        svc.gemini.last_error_reason = None
        return {"ok": True, "model": GEMINI_MODEL, "finish_reason": str(getattr(cands[0], "finish_reason", None)) if cands else None}
    except Exception as e:
        code, reason = _sanitize_error(e)
        http_status = _error_http_status(e)
        svc.gemini.last_error = _safe_error("test", e)
        svc.gemini.last_error_reason = reason
        log.warning(
            "Gemini test gagal [code=%s model=%s http=%s exc=%s]: %s",
            code,
            GEMINI_MODEL,
            http_status,
            type(e).__name__,
            _error_detail_for_log(e),
        )
        return {"ok": False, "model": GEMINI_MODEL, "error": code, "http_status": http_status, "reason": reason}


@app.post("/api/chat", response_model=ChatOut)
def chat(body: ChatIn, x_recipemate_owner: str | None = Header(default=None, alias="X-RecipeMate-Owner")):
    if body.session_id and not svc.memory.authorize(body.session_id, x_recipemate_owner):
        if svc.memory.messages(body.session_id):
            raise HTTPException(403, "Sesi tidak dimiliki oleh klien ini.")
        body.session_id = None  # sesi sudah hilang, buat baru
    try:
        return svc.handle(
            body.message,
            body.session_id,
            body.focus_recipe_id,
            x_recipemate_owner,
            clear_focus=body.clear_focus,
        )
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except OnlineGeminiUnavailable as e:
        raise HTTPException(503, str(e)) from e


@app.post("/api/chat/regenerate", response_model=ChatOut)
def regenerate(body: RegenerateIn, x_recipemate_owner: str | None = Header(default=None, alias="X-RecipeMate-Owner")):
    if not svc.memory.authorize(body.session_id, x_recipemate_owner):
        raise HTTPException(403, "Sesi tidak dimiliki oleh klien ini.")
    try:
        res = svc.regenerate(body.session_id)
    except OnlineGeminiUnavailable as e:
        raise HTTPException(503, str(e)) from e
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
def sessions(x_recipemate_owner: str | None = Header(default=None, alias="X-RecipeMate-Owner")):
    if not x_recipemate_owner:
        raise HTTPException(403, "Token kepemilikan sesi diperlukan.")
    return svc.memory.sessions(x_recipemate_owner)


@app.get("/api/sessions/{sid}")
def session_messages(sid: str, x_recipemate_owner: str | None = Header(default=None, alias="X-RecipeMate-Owner")):
    if not svc.memory.authorize(sid, x_recipemate_owner):
        raise HTTPException(403, "Sesi tidak dimiliki oleh klien ini.")
    msgs = svc.memory.messages(sid)
    if not msgs:
        raise HTTPException(404, "Sesi tidak ditemukan")
    state = svc.memory.state(sid)
    return {
        "session_id": sid,
        "messages": msgs,
        "focus_recipe": svc._focus_card(state),
        "explicit_focus_recipe": svc._explicit_focus_card(state),
    }


@app.delete("/api/sessions/{sid}")
def delete_session(sid: str, x_recipemate_owner: str | None = Header(default=None, alias="X-RecipeMate-Owner")):
    if not svc.memory.authorize(sid, x_recipemate_owner):
        raise HTTPException(403, "Sesi tidak dimiliki oleh klien ini.")
    if not svc.memory.delete(sid, x_recipemate_owner):
        raise HTTPException(404, "Sesi tidak ditemukan")
    return {"deleted": sid}
