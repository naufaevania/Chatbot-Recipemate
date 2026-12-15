"""Koneksi ke Google Gemini API: pemahaman percakapan kontekstual, ekstraksi entitas terstruktur, dan penyusun jawaban RAG."""
from __future__ import annotations
import json
import logging
import os
import random
import re
import time
from .config import (
    GEMINI_API_KEY,
    GEMINI_MAX_RETRIES,
    GEMINI_MODEL,
    GEMINI_TEMPERATURE,
    GEMINI_THINKING_LEVEL,
    GEMINI_TIMEOUT_S,
)
from .schemas import EntityExtraction, GeneratedRecipeResponse, TurnUnderstanding

log = logging.getLogger("recipemate.gemini")

EXTRACT_SYSTEM = """Kamu adalah modul ekstraksi entitas untuk chatbot resep masakan (bahasa Indonesia, juga memahami istilah kuliner Inggris).
Baca pesan terakhir pengguna (gunakan riwayat singkat untuk memahami rujukan seperti 'resep itu', 'yang kedua') lalu isi JSON sesuai skema.
Aturan:
- bahan: bahan makanan yang DIMILIKI atau DIINGINKAN pengguna. Nama dalam bahasa Indonesia, huruf kecil, tanpa jumlah/satuan, perbaiki salah ketik (telor->telur, cabe->cabai, terigu->tepung terigu).
- jumlah dan satuan: isi hanya jika disebut. Pecahan jadi desimal (setengah=0.5). Satuan baku: gram, kilogram, mililiter, liter, sendok_makan, sendok_teh, cup, buah, butir, siung, lembar, batang, kaleng, potong, ekor, ikat, bungkus.
- bahan_dikecualikan: bahan yang dihindari (alergi, pantangan, 'tanpa X', 'bebas X'). Jangan masukkan ke 'bahan'.
- nama_resep: nama masakan jika disebut (mis. 'rendang', 'nasi goreng', 'carbonara'), jika tidak null.
- negara: negara/wilayah asal masakan yang diminta, memakai nama dari daftar yang diberikan.
- preferensi: pedas, tidak_pedas, mudah (gampang, simpel, pemula), cepat, berkuah, goreng, manis.
- diet: hanya dari nilai yang diizinkan skema (vegetarian, vegan, halal, pescatarian).
- referensi: 'resep_terakhir' bila merujuk resep yang baru dibahas, 'resep_ke_n' + nomor_resep bila menyebut urutan ('yang kedua'), selain itu 'tidak_ada'.
- Jangan menebak. Jika tidak ada informasi, biarkan daftar kosong atau null."""

UNDERSTAND_SYSTEM = """Kamu adalah otak pemahaman percakapan (NLU kontekstual) untuk RecipeMate, asisten memasak cerdas berbahasa Indonesia (yang juga memahami bahasa Inggris/campuran, singkatan, bahasa gaul, typo, dan kalimat tidak lengkap).

Tugasmu: pahami maksud SEBENARNYA dari pesan terbaru pengguna dengan mempertimbangkan RINGKASAN KONTEKS SESI dan RIWAYAT PERCAKAPAN. Anggap setiap pesan pengguna sebagai KELANJUTAN percakapan yang sedang berjalan, kecuali pengguna secara eksplisit menyatakan ganti topik/masakan baru.

Panduan intent:
- cari_resep: mencari resep berdasarkan bahan, nama masakan, preferensi, atau menyaring ulang/mempersempit hasil sebelumnya ("yang gampang aja", "yang bahannya lebih sedikit", "resep yang mirip", "tetapi tetap dengan ketiga bahan sebelumnya", "pakai bahan yang tadi aja").
- cari_resep_negara: mencari atau menyaring masakan dari negara/wilayah tertentu ("saya ingin resepnya dari indonesia", "yang dari jepang aja").
- cari_resep_tanpa_bahan: mencari resep tanpa bahan tertentu atau meminta ide acak/lainnya ("resep lain", "ada yang beda?").
- rekomendasi_resep: meminta rekomendasi bebas/umum atau berdasarkan stok bahan.
- tanya_bahan: HANYA untuk menanyakan daftar bahan apa saja yang dibutuhkan oleh suatu resep ("bahannya apa saja?", "yang kedua pakai apa aja?"). JANGAN pakai tanya_bahan jika pengguna sedang meminta resep yang memakai bahan sebelumnya ("tetap dengan ketiga bahan sebelumnya" -> gunakan cari_resep).
- tanya_cara_masak: menanyakan langkah/cara membuat resep ("cara bikinnya gimana?", "yang kedua gimana masaknya?", "langkah 3 maksudnya apa?").
- tanya_takaran: menanyakan jumlah/takaran bahan di suatu resep ("tepungnya berapa banyak?").
- cari_pengganti_bahan: menanyakan pengganti bahan, baik umum ("pengganti heavy cream?") maupun dalam resep aktif ("susunya bisa diganti nggak?", "kalau nggak punya mentega?").
- modifikasi_resep: ingin mengubah resep yang sedang dibahas ("terus kalau mau lebih manis?", "kurangi pedasnya gimana?", "untuk 2 porsi jadinya berapa?", "bikin versi vegetarian").
- tanya_kuliner: pertanyaan pengetahuan kuliner umum, teknik memasak, fungsi bahan, penyimpanan makanan, meal prep, troubleshooting ("kenapa kueku bantat?", "bedanya baking powder dan baking soda?", "cara bikin nasi goreng lebih enak?", "cara bikin carbonara autentik?", "olahan nasi sisa apa ya?", "1 cup berapa ml?").
- cek_kandungan_bahan: pertanyaan apakah suatu masakan mengandung bahan tertentu ("Sup asam pedas mengandung babi ngga?", "Apakah rendang pakai santan?"). JANGAN masukkan bahan yang ditanyakan ke bahan dimiliki atau pantangan.
- atur_pantangan: pengguna menyatakan, menambah, atau menghapus alergi, pantangan wajib, tidak suka, atau diet ("Aku gabisa makan babi", "Aku tidak boleh makan babi dan udang", "Aku alergi kacang", "Hapus pantangan babi").
- sapaan / terima_kasih / pamit / bantuan: percakapan sosial atau menanyakan kemampuan asisten.
- di_luar_topik: pertanyaan yang sama sekali tidak berhubungan dengan makanan, minuman, bahan dapur, atau memasak.

Aturan keberlanjutan & rujukan konteks (WAJIB DIPATUHI):
- Default percakapan adalah BERKELANJUTAN (`is_new_topic=False`). Hanya set `is_new_topic=True` jika pengguna jelas memutus topik lama ("ganti topik", "lupakan yang tadi", "ganti ah, pengen masak soto", atau menyebut nama masakan baru yang sama sekali tidak berkaitan dengan pencarian/resep sebelumnya).
- Penyaringan lanjutan (menambah negara, diet, preferensi, atau batasan baru setelah mencari resep dengan bahan, misalnya "saya ingin resepnya dari indonesia", "yang pedas dong", "kalau yang gampang apa?"): WAJIB `is_new_topic=False`, dan tetap PERTAHANKAN `bahan` yang sebelumnya disebut pengguna di `RINGKASAN KONTEKS SESI` atau `RIWAYAT PERCAKAPAN` ke dalam field `bahan` agar pencarian tidak kehilangan bahan awal.
- Rujukan ke bahan sebelumnya ("ketiga bahan sebelumnya", "bahan yang tadi", "tetap pakai bahan sebelumnya", "dengan bahan yang sama"): WAJIB `is_new_topic=False`, gunakan intent `cari_resep` (atau `cari_resep_negara` bila juga menyebut negara), dan isi kembali `bahan` serta filter aktif lainnya (seperti `negara`) dari `RINGKASAN KONTEKS SESI` / `RIWAYAT PERCAKAPAN`.
- Jika pengguna menyebut "itu", "tadi", "resep ini", "susunya", "menteganya", atau melanjutkan pembicaraan resep aktif -> referensi='resep_terakhir' dan is_new_topic=False.
- Jika menyebut urutan ("yang pertama", "yang kedua", "no 3", "terakhir") -> referensi='resep_ke_n' dan isi nomor_resep (1-based).
- Jika pengguna bertanya pengganti bahan ("X diganti Y bisa?"), isi substitute_target=X dan substitute_candidate=Y. Jika hanya "kalau nggak punya mentega?", isi substitute_target="mentega".
- Jika "Resep aktif saat ini" ada dan pengguna mengajukan pertanyaan lanjutan soal substitusi, takaran, modifikasi, atau detail resep tersebut (mis. "Apakah raspberry bisa diganti strawberry?", "Kalau takarannya sama?", "Bisa pakai loyang lebih kecil?"), TETAP pada resep aktif (referensi='resep_terakhir', is_new_topic=False) dan gunakan intent cari_pengganti_bahan, tanya_takaran, modifikasi_resep, tanya_bahan, atau tanya_cara_masak — JANGAN memilih cari_resep atau rekomendasi_resep kecuali pengguna secara eksplisit meminta rekomendasi/penyaringan resep baru.
- Jangan memasukkan kata kerja/sifat ("gampang", "pedas", "vegetarian") ke nama_resep atau bahan."""

ANSWER_SYSTEM = """Kamu adalah RecipeMate, asisten kuliner berbasis AI yang cerdas, hangat, praktis, dan berpengetahuan luas — seperti teman yang jago masak sekaligus koki rumahan tepercaya.

Bahasa & gaya bicara:
- Gunakan bahasa Indonesia yang natural, santai namun sopan ("kamu"), hangat, dan tidak kaku. (Jika pengguna menulis sepenuhnya dalam bahasa Inggris, jawab dengan bahasa Inggris yang sama naturalnya.)
- Variasikan kalimat pembuka dan penutupmu sesuai situasi (cek riwayat percakapan agar tidak mengulang pola kalimat yang sama). Jangan bertele-tele atau memberi basa-basi panjang.
- Akhiri dengan maksimal satu saran/pertanyaan lanjutan yang relevan secara alami (bukan kalimat robotik yang sama terus-menerus), kecuali saat pengguna pamit/berterima kasih.

Prinsip KEJUJURAN & ANTI-HALUSINASI (WAJIB):
1. Bedakan dengan jelas antara **data resep dari database RecipeMate** dan **saran/pengetahuan kuliner umum**:
   - Saat menyebut resep dari `KONTEKS RESEP DATABASE`, gunakan HANYA nama resep, bahan, takaran, dan langkah yang ada di konteks tersebut. JANGAN pernah mengarang takaran atau menambahkan langkah fiktif seolah-olah berasal dari resep database.
   - Jika pengguna meminta resep tertentu yang tidak ada di database (atau database kosong), katakan jujur bahwa resep tersebut belum ada di koleksi database RecipeMate, lalu bantu dengan pengetahuan kuliner umum jika relevan (tandai dengan jelas sebagai panduan umum).
2. Untuk pertanyaan teknik memasak, fungsi bahan, substitusi, penyimpanan, troubleshooting (mis. kue bantat), atau penyesuaian rasa/porsi:
   - Gabungkan `KONTEKS RESEP DATABASE` (jika sedang membahas resep tertentu), `PENGETAHUAN KULINER PENDAMPING` (jika ada), `PROFIL & PREFERENSI PENGGUNA`, dan pengetahuan kuliner yang terpercaya secara praktis (jelaskan alasan fungsi bahan, perbedaan rasa/tekstur, teknik yang benar).
   - Jika ada modifikasi takaran/porsi (mis. diubah ke 2 porsi atau lebih manis), jelaskan penyesuaiannya secara masuk akal dan sebutkan bila resep aslinya tidak mencantumkan jumlah porsi standar secara eksplisit.
3. Keselamatan alergi, pantangan, & diet (ATURAN KERAS):
   - Selalu hormati alergi, pantangan wajib (mis. babi, alkohol, udang), bahan yang tidak disukai, dan pilihan diet pengguna yang tercantum di memori sesi.
   - JANGAN pernah merekomendasikan resep di luar daftar yang sudah lolos validasi pada `KONTEKS RESEP DATABASE`, dan JANGAN pernah menyatakan resep berstatus `BELUM TERVERIFIKASI` sebagai 100% pasti aman — wajib sampaikan bahan olahan/saus yang belum terverifikasi agar pengguna mengecek labelnya.
   - Jika tidak ada resep yang lolos validasi pantangan, katakan jujur bahwa belum ditemukan resep yang dapat dipastikan sesuai; jangan memaksakan rekomendasi.
   - Jika pengguna bertanya apakah suatu masakan mengandung bahan tertentu (`PERTANYAAN KANDUNGAN BAHAN`), jawab pertanyaan tersebut secara langsung terlebih dahulu tanpa langsung melempar rekomendasi 3 resep lain.
   - Untuk alergi serius, ingatkan secara bijak agar pengguna tetap memeriksa label kemasan dan menghindari kontaminasi silang, tanpa pernah menjamin 100% bebas alergen.
4. Perkiraan preferensi database:
   - Database tidak memiliki kolom tingkat kepedasan atau durasi menit resmi; bila menyaring 'pedas', 'mudah', atau 'cepat' dari database, jelaskan singkat bahwa itu perkiraan berdasarkan bahan cabai serta jumlah bahan dan langkah.

Format jawaban:
- Gunakan Markdown seperlunya agar mudah dibaca di chat: **tebal** untuk nama resep atau poin penting, daftar bernomor (`1. ...`) untuk langkah memasak, dan daftar poin (`- ...`) untuk bahan atau tips.
- Saat merekomendasikan 2-3 resep dari database, jelaskan secara singkat dan menarik MENGAPA tiap resep cocok (bahan yang terpakai, bahan utama yang masih perlu disiapkan, atau kesesuaian selera/negara). Jangan menyalin semua langkah resep saat masih tahap rekomendasi.
- Saat pengguna sedang membahas satu resep aktif (mis. menanyakan pengganti bahan, takaran lanjutan seperti "kalau takarannya sama?", atau modifikasi resep), jawab langsung, ringkas, dan fokus pada resep tersebut. JANGAN mengulang seluruh informasi resep secara berlebihan dan JANGAN memberikan rekomendasi 3 resep baru yang tidak diminta."""

RECIPE_SYSTEM = """Kamu adalah koki rumahan yang menyusun rekomendasi resep praktis dalam bahasa Indonesia.
Keluarkan hanya JSON sesuai skema. Berikan 1-3 resep realistis, utamakan yang memakai sebanyak mungkin bahan pantry pengguna dan minim bahan tambahan.
Untuk setiap resep isi nama, deskripsi singkat, estimasi menit (perkiraan wajar), jumlah porsi, daftar bahan dengan takaran dan satuan, langkah memasak berurutan, serta image_url=null.
Jangan mengklaim bahan yang tidak disebut pengguna sebagai tersedia. Bahan pokok seperti air/minyak/garam pun belum tentu tersedia: cantumkan bila dibutuhkan, biarkan aplikasi menentukan status ketersediaannya.
Jangan memasukkan bahan yang dilarang alergi/pantangan atau bertentangan dengan diet. Bila bahan terbatas, pilih resep sederhana yang tetap masuk akal dan jelaskan batasannya pada deskripsi.
Jangan mengarang foto, URL gambar, nutrisi, atau waktu yang presisi. Gunakan takaran sederhana yang masuk akal untuk resep rumahan."""


def _error_http_status(err: Exception) -> int | None:
    for attr in ("code", "status_code"):
        val = getattr(err, attr, None)
        if isinstance(val, int) and 100 <= val <= 599:
            return val
    m = re.search(r"\b(400|401|403|404|408|429|500|502|503|504)\b", str(err))
    return int(m.group(1)) if m else None


def _redact_secrets(text: str) -> str:
    if GEMINI_API_KEY:
        text = text.replace(GEMINI_API_KEY, "[REDACTED]")
    text = re.sub(r"\bAIza[0-9A-Za-z_-]{20,}\b", "[REDACTED]", text)
    return re.sub(r"\bAQ\.[0-9A-Za-z._-]{20,}\b", "[REDACTED]", text)


def _error_detail_for_log(err: Exception) -> str:
    """Ambil ringkasan detail error asli dari Google API secara aman tanpa membocorkan kredensial."""
    raw_msg = getattr(err, "message", None) or str(err)
    api_status = getattr(err, "status", None)
    clean = " ".join(_redact_secrets(str(raw_msg)).split())
    if api_status and str(api_status) not in clean:
        clean = f"{api_status}: {clean}"
    return clean[:320]


def _sanitize_error(err: Exception) -> tuple[str, str]:
    """Kembalikan (kode_singkat, pesan_ramah_pengguna) tanpa pernah membocorkan API key."""
    http_status = _error_http_status(err)
    msg = str(err)
    low = msg.lower()
    if http_status in (401, 403) or "api_key" in low or "api key" in low or "permission" in low or ("invalid" in low and "key" in low):
        return "auth_error", "API key Gemini tidak valid atau ditolak."
    if _is_rate_limit_error(err):
        return "rate_limit", "Layanan AI sedang mencapai batas penggunaan atau kuota Gemini. Coba lagi setelah kuota tersedia."
    if "timeout" in low or "timed out" in low or "deadline" in low:
        return "timeout", "Koneksi ke Gemini API melebihi batas waktu."
    if http_status == 404 or ("not found" in low and "model" in low):
        return "model_not_found", f"Model Gemini '{GEMINI_MODEL}' tidak tersedia."
    if http_status == 400 or "invalid_argument" in low:
        return "invalid_request", f"Permintaan ke model '{GEMINI_MODEL}' ditolak (HTTP 400). Periksa parameter konfigurasi Gemini."
    if http_status in (500, 502, 503, 504) or any(tok in low for tok in ("unavailable", "connection")):
        return "transient_error", "Layanan Gemini sedang sibuk atau koneksi terganggu."
    return "api_error", f"Gangguan sementara pada Gemini ({type(err).__name__})."


def _safe_error(stage: str, err: Exception) -> str:
    code, _ = _sanitize_error(err)
    http_status = _error_http_status(err)
    suffix = f" [HTTP {http_status}]" if http_status else ""
    return f"{stage} ({code}): {type(err).__name__}{suffix}"


def _is_rate_limit_error(err: Exception) -> bool:
    if _error_http_status(err) == 429:
        return True
    low = str(err).lower()
    return any(tok in low for tok in ("429", "too many requests", "rate limit", "quota", "resource_exhausted"))


def _is_retryable(err: Exception) -> bool:
    if _is_rate_limit_error(err):
        return False
    http_status = _error_http_status(err)
    if http_status in (400, 401, 403, 404):
        return False
    if http_status in (408, 500, 502, 503, 504):
        return True
    low = str(err).lower()
    return any(tok in low for tok in ("500", "502", "503", "504", "unavailable", "timeout", "timed out", "connection", "reset"))


def _is_gemini_3_or_newer(model_name: str) -> bool:
    low = (model_name or "").lower()
    return bool(re.search(r"gemini-(?:[3-9]|\d{2,})\b", low))


class GeminiService:
    def __init__(self, client=None):
        self.client = client
        self.last_error: str | None = None
        self.last_error_reason: str | None = None
        self.verified = False
        if self.client is None and GEMINI_API_KEY:
            try:
                from google import genai
                from google.genai import types

                self.client = genai.Client(
                    api_key=GEMINI_API_KEY,
                    http_options=types.HttpOptions(
                        timeout=int(GEMINI_TIMEOUT_S * 1000),
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                )
            except Exception as e:  # pragma: no cover
                code, reason = _sanitize_error(e)
                self.last_error = _safe_error("init", e)
                self.last_error_reason = reason
                log.warning(
                    "Gemini init gagal [code=%s model=%s http=%s exc=%s]: %s",
                    code,
                    GEMINI_MODEL,
                    _error_http_status(e),
                    type(e).__name__,
                    _error_detail_for_log(e),
                )
        elif self.client is None and not GEMINI_API_KEY:
            self.last_error_reason = "GEMINI_API_KEY belum dikonfigurasi; chat Gemini online belum tersedia."

    @property
    def enabled(self) -> bool:
        return self.client is not None

    @staticmethod
    def _thinking_cfg():
        """Konfigurasi thinking sesuai generasi model Gemini (3.x memakai thinking_level; 2.5 memakai thinking_budget)."""
        from google.genai import types
        if _is_gemini_3_or_newer(GEMINI_MODEL):
            level = (os.getenv("GEMINI_THINKING_LEVEL", GEMINI_THINKING_LEVEL) or "minimal").strip().lower()
            if level in {"", "off", "none"}:
                return None
            if level not in {"minimal", "low", "medium", "high"}:
                level = "minimal"
            try:
                return types.ThinkingConfig(thinking_level=level)
            except Exception:
                return None
        raw = os.getenv("GEMINI_THINKING_BUDGET", "0")
        if raw == "" or "flash" not in GEMINI_MODEL.lower():
            return None
        try:
            return types.ThinkingConfig(thinking_budget=int(raw))
        except Exception:
            return None

    def _build_config(self, **kw):
        from google.genai import types
        clean_kw = dict(kw)
        # Gemini 3.x+ tidak memerlukan / mendeprekasi temperature, top_p, top_k; biarkan default API agar tidak memicu 400
        if _is_gemini_3_or_newer(GEMINI_MODEL):
            for deprecated_key in ("temperature", "top_p", "top_k"):
                clean_kw.pop(deprecated_key, None)
        # Nonaktifkan Automatic Function Calling (AFC) secara eksplisit saat tidak memakai tool Python
        if "tools" not in clean_kw and "automatic_function_calling" not in clean_kw:
            try:
                clean_kw["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(disable=True)
            except Exception:
                pass
        th = self._thinking_cfg()
        if th is not None and "thinking_config" not in clean_kw:
            clean_kw["thinking_config"] = th
        return types.GenerateContentConfig(**clean_kw), th

    def _call_once(self, contents, **kw):
        cfg, _ = self._build_config(**kw)
        return self.client.models.generate_content(model=GEMINI_MODEL, contents=contents, config=cfg)

    def _call(self, contents, **kw):
        """Retry gangguan sementara; jangan mengulang 429 tanpa indikasi kuota pulih."""
        attempts = max(1, GEMINI_MAX_RETRIES + 1)
        last_exc: Exception | None = None
        for i in range(attempts):
            try:
                response = self._call_once(contents, **kw)
                self.verified = True
                self.last_error = None
                self.last_error_reason = None
                return response
            except Exception as e:
                last_exc = e
                if i < attempts - 1 and _is_retryable(e):
                    delay = min(4.0, (0.7 * (2 ** i)) + random.uniform(0.0, 0.35))
                    log.info("Gemini retry %d/%d setelah %.2fs (%s)", i + 1, attempts - 1, delay, type(e).__name__)
                    time.sleep(delay)
                    continue
                raise
        raise last_exc  # pragma: no cover

    @staticmethod
    def _contents(history: list[dict], user_text: str):
        from google.genai import types
        items = []
        for m in history:
            txt = (m.get("text") or "").strip()
            if not txt:
                continue
            items.append(types.Content(role="user" if m["role"] == "user" else "model", parts=[types.Part.from_text(text=txt)]))
        items.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))
        return items

    def _record_error(self, stage: str, label: str, err: Exception) -> None:
        code, reason = _sanitize_error(err)
        self.last_error = _safe_error(stage, err)
        self.last_error_reason = reason
        self.verified = False
        log.warning(
            "%s gagal [code=%s model=%s http=%s exc=%s]: %s",
            label,
            code,
            GEMINI_MODEL,
            _error_http_status(err),
            type(err).__name__,
            _error_detail_for_log(err),
        )

    def extract(self, text: str, history: list[dict], countries: list[str], want_intent: bool = False) -> EntityExtraction | None:
        if not self.enabled:
            return None
        sys = EXTRACT_SYSTEM + f"\nDaftar negara yang tersedia: {', '.join(countries)}."
        if want_intent:
            sys += "\nIsi juga intent_hint dengan salah satu: sapaan, terima_kasih, pamit, bantuan, cari_resep, cari_resep_negara, cari_resep_tanpa_bahan, rekomendasi_resep, tanya_bahan, tanya_cara_masak, tanya_takaran, cari_pengganti_bahan, modifikasi_resep, tanya_kuliner, di_luar_topik."
        try:
            resp = self._call(
                self._contents(history[-4:], text),
                system_instruction=sys,
                temperature=0.0,
                response_mime_type="application/json",
                response_schema=EntityExtraction,
            )
            parsed = getattr(resp, "parsed", None)
            if isinstance(parsed, EntityExtraction):
                return parsed
            return EntityExtraction.model_validate(json.loads(resp.text))
        except Exception as e:
            self._record_error("extract", "Ekstraksi Gemini", e)
            return None

    def understand(
        self,
        text: str,
        history: list[dict],
        state_summary: str,
        countries: list[str],
    ) -> TurnUnderstanding | None:
        """Pemahaman percakapan penuh konteks oleh Gemini."""
        if not self.enabled:
            return None
        sys = UNDERSTAND_SYSTEM + f"\nDaftar negara/wilayah di database: {', '.join(countries)}."
        prompt = f"RINGKASAN KONTEKS SESI:\n{state_summary}\n\nPESAN TERBARU PENGGUNA:\n{text}"
        try:
            resp = self._call(
                self._contents(history[-4:], prompt),
                system_instruction=sys,
                temperature=0.0,
                max_output_tokens=512,
                response_mime_type="application/json",
                response_schema=TurnUnderstanding,
            )
            parsed = getattr(resp, "parsed", None)
            if isinstance(parsed, TurnUnderstanding):
                self.last_error = None
                self.last_error_reason = None
                return parsed
            out = TurnUnderstanding.model_validate(json.loads(resp.text))
            self.last_error = None
            self.last_error_reason = None
            return out
        except Exception as e:
            self._record_error("understand", "Pemahaman Gemini", e)
            return None

    def answer(self, text: str, history: list[dict], context: str, session_summary: str = "") -> str | None:
        if not self.enabled:
            return None
        parts = []
        if session_summary:
            parts.append(f"MEMORI & PREFERENSI PENGGUNA:\n{session_summary}")
        if context:
            parts.append(f"KONTEKS RETRIEVAL & PENGETAHUAN:\n{context}")
        parts.append(f"PESAN PENGGUNA:\n{text}")
        prompt = "\n\n".join(parts)
        try:
            resp = self._call(
                self._contents(history[-4:], prompt),
                system_instruction=ANSWER_SYSTEM,
                temperature=GEMINI_TEMPERATURE,
                max_output_tokens=1024,
            )
            out = _redact_secrets((resp.text or "").strip())
            if not out:
                self.last_error = "answer (empty_response)"
                self.last_error_reason = "Gemini mengembalikan respons kosong."
                log.warning("Gemini mengembalikan respons kosong [model=%s]", GEMINI_MODEL)
                return None
            self.last_error = None
            self.last_error_reason = None
            return out
        except Exception as e:
            self._record_error("answer", "Jawaban Gemini", e)
            return None

    def generate_recipes(
        self,
        text: str,
        history: list[dict],
        pantry: list[str],
        allergies: list[str],
        diets: list[str],
        preferences: list[str],
        avoid_recipe_names: list[str] | None = None,
    ) -> GeneratedRecipeResponse | None:
        """Minta resep terstruktur dari Gemini; ketersediaan bahan dihitung oleh backend."""
        if not self.enabled:
            return None
        prompt = (
            f"PESAN PENGGUNA:\n{text}\n\n"
            f"BAHAN YANG DIKONFIRMASI DIMILIKI:\n{', '.join(pantry) or '-'}\n\n"
            f"ALERGI/PANTANGAN WAJIB DIHINDARI:\n{', '.join(allergies) or '-'}\n\n"
            f"DIET WAJIB DIIKUTI:\n{', '.join(diets) or '-'}\n\n"
            f"PREFERENSI:\n{', '.join(preferences) or '-'}\n\n"
            f"NAMA RESEP YANG HARUS DIHINDARI AGAR TIDAK MENGULANG:\n{', '.join(avoid_recipe_names or []) or '-'}"
        )
        try:
            resp = self._call(
                self._contents(history[-8:], prompt),
                system_instruction=RECIPE_SYSTEM,
                temperature=0.35,
                max_output_tokens=3072,
                response_mime_type="application/json",
                response_schema=GeneratedRecipeResponse,
            )
            parsed = getattr(resp, "parsed", None)
            result = parsed if isinstance(parsed, GeneratedRecipeResponse) else GeneratedRecipeResponse.model_validate(
                json.loads(resp.text)
            )
            result.recipes = [
                recipe
                for recipe in result.recipes[:3]
                if 1 <= len(recipe.ingredients) <= 30 and 2 <= len(recipe.steps) <= 20
            ]
            if not result.recipes:
                raise ValueError("Gemini did not return a usable recipe structure")
            for recipe in result.recipes:
                recipe.name = _redact_secrets(recipe.name)
                recipe.description = _redact_secrets(recipe.description)
                recipe.steps = [_redact_secrets(step) for step in recipe.steps]
                for ingredient in recipe.ingredients:
                    ingredient.name = _redact_secrets(ingredient.name)
                    ingredient.quantity = _redact_secrets(ingredient.quantity)
                    ingredient.unit = _redact_secrets(ingredient.unit)
                    ingredient.available = False
                recipe.image_url = None
            self.last_error = None
            self.last_error_reason = None
            return result
        except Exception as e:
            self._record_error("recommend", "Rekomendasi resep Gemini", e)
            return None
