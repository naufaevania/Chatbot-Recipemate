"""Helper tes: klien API yang otomatis membawa token pemilik sesi dan berjalan offline (Gemini dinonaktifkan)."""
from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

OWNER_HEADER = "X-RecipeMate-Owner"


class OfflineOwnerClient(TestClient):
    """TestClient yang (1) mengingat owner_token tiap sesi dan menyertakannya pada permintaan berikutnya,
    (2) menonaktifkan Gemini & mode online-wajib agar tes deterministik meski .env berisi API key."""

    def __enter__(self):
        super().__enter__()
        from app.main import svc

        svc.require_online = False
        svc.generate_pantry_recipes = False
        svc.gemini = SimpleNamespace(
            enabled=False,
            verified=False,
            last_error=None,
            last_error_reason="Gemini dinonaktifkan dalam fixture offline.",
        )
        return self

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._owner_by_session: dict[str, str] = {}
        self._last_owner: str | None = None

    @staticmethod
    def _session_id_from(url: str, json) -> str | None:
        parts = str(url).split("?")[0].strip("/").split("/")
        if len(parts) >= 3 and parts[:2] == ["api", "sessions"]:
            return parts[2]
        if isinstance(json, dict):
            return json.get("session_id")
        return None

    def request(self, method, url, **kwargs):
        headers = dict(kwargs.pop("headers", None) or {})
        if OWNER_HEADER not in headers:
            sid = self._session_id_from(url, kwargs.get("json"))
            token = self._owner_by_session.get(sid) if sid else self._last_owner
            if token and (sid or str(url).split("?")[0].rstrip("/") == "/api/sessions"):
                headers[OWNER_HEADER] = token
        response = super().request(method, url, headers=headers, **kwargs)
        try:
            data = response.json()
        except Exception:
            data = None
        if isinstance(data, dict) and data.get("owner_token") and data.get("session_id"):
            self._owner_by_session[data["session_id"]] = data["owner_token"]
            self._last_owner = data["owner_token"]
        return response
