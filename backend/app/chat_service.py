"""Orkestrasi chatbot: NLU kontekstual (Gemini + SVM + aturan) -> memori sesi -> retrieval & pengetahuan kuliner -> jawaban."""
from __future__ import annotations
import random
import re
from .config import DATA_DIR, GEMINI_NLU_MODE, MEMORY_TURNS, TOP_K
from .culinary_knowledge import lookup_knowledge
from .dietary import (
    all_active_forbidden,
    apply_dietary_update,
    detect_content_question,
    extract_dietary_update,
    get_active_restrictions,
    is_standalone_restriction_statement,
    validate_picks_final,
)
from .extractor import RuleExtractor, validate
from .gemini_client import GeminiService
from .intent import get_intent_classifier
from .memory import Memory
from .rag import ADD_ING_CUE, DETAIL_INTENTS, MORE_WORDS, REPLACE_ING_CUE, Retriever, SEARCH_INTENTS
from .recipes import RecipeStore
from .recommender import get_recommender
from .schemas import EntityExtraction, TurnUnderstanding
from .style import (
    CANNED,
    START_CHIPS,
    canned,
    content_check_reply,
    culinary_reply,
    detail_reply,
    modify_reply,
    quick_replies,
    restriction_reply,
    search_reply,
    substitute_reply,
)

INTENTS = {
    "sapaan",
    "terima_kasih",
    "pamit",
    "bantuan",
    "cari_resep",
    "cari_resep_negara",
    "cari_resep_tanpa_bahan",
    "rekomendasi_resep",
    "tanya_bahan",
    "tanya_cara_masak",
    "tanya_takaran",
    "cari_pengganti_bahan",
    "modifikasi_resep",
    "tanya_kuliner",
    "cek_kandungan_bahan",
    "atur_pantangan",
    "di_luar_topik",
}

AFFIRM = re.compile(
    r"^(boleh|bole|iya|iyaa|ya|yap|yup|oke|ok|okay|okey|mau|mauu|yuk|ayo|lanjut|lanjutkan|gas|siap|sip|silakan|tolong|baik|baiklah|boleh dong|mau dong|iya dong|ya dong|ya mau|iya mau|boleh banget|boleh deh|mau deh)\b"
)
DECLINE = re.compile(r"^(tidak|nggak|gak|enggak|engga|ga|jangan|nanti|cukup|skip|nggak usah|gak usah|tidak usah)\b")

OFFER_TEXT = {
    "search": "tanyakan apakah pengguna mau melihat bahan dan cara masak salah satu resep (minta mereka menyebut nomornya)",
    "bahan": "tawarkan untuk lanjut ke cara masak resep ini",
    "cara": "tanyakan apakah ada langkah yang ingin dijelaskan lebih detail atau dimodifikasi",
    "sub": "tawarkan untuk mencarikan resep yang memakai bahan pengganti itu",
}

MOD_PATTERN = re.compile(
    r"\b(?:lebih\s+(?:manis|pedas|gurih|asin|ringan|sehat|mudah|cepat|tidak\s+pedas)|"
    r"kurangi\s+(?:pedas|gula|garam|minyak|manis)|"
    r"kurang\s+(?:pedas|manis|asin)|"
    r"(?:tidak|nggak|gak|ga)\s+terlalu\s+(?:pedas|manis|asin)|"
    r"biar\s+(?:tidak|nggak|gak|ga)\s+(?:pedas|manis|asin)|"
    r"untuk\s+\d+\s*(?:porsi|orang)|jadi\s+\d+\s*(?:porsi|orang)|"
    r"versi\s+(?:vegetarian|vegan|halal)|"
    r"kalau\s+(?:mau|ingin|pengen|pengin)\s+lebih)\b"
)
SERVINGS_PATTERN = re.compile(r"\b(?:untuk|jadi|buat|skala)\s+(\d{1,2})\s*(?:porsi|orang|servings?|people)\b")
SUB_CUE_PATTERN = re.compile(
    r"\b(ganti|gantinya|pengganti|diganti|digantikan|substitusi|tukar|ditukar|"
    r"(?:nggak|gak|ga|tidak)\s+(?:punya|ada)|habis|tanpa)\b"
)
NEW_TOPIC_PATTERN = re.compile(r"\b(ganti topik|topik baru|ganti menu|cari yang lain aja|mulai baru|lupakan yang tadi)\b")
CLEAR_ALLERGY_PATTERN = re.compile(r"\b(abaikan alergi|tidak alergi lagi|hapus pantangan|boleh pakai semua)\b")


class ChatService:
    def __init__(self, gemini: GeminiService | None = None, memory: Memory | None = None):
        self.rec = get_recommender()
        self.store = RecipeStore(self.rec)
        self.retriever = Retriever(self.rec, self.store, DATA_DIR)
        self.intent = get_intent_classifier()
        self.rules = RuleExtractor(self.rec)
        self.gemini = gemini or GeminiService()
        self.memory = memory or Memory()

    # ------------------------------------------------------------------ ringkasan memori sesi
    def _state_summary(self, state: dict) -> str:
        lines: list[str] = []
        cur = state.get("current_key")
        if cur is not None and int(cur) in self.rec.recipes.index:
            d = self.store.detail(int(cur))
            if d:
                ing_preview = ", ".join(i["ingredient"] for i in d["ingredients"][:10])
                lines.append(f"- Resep aktif saat ini: {d['name']} ({d['country']}, {d['n_ingredients']} bahan, {d['n_steps']} langkah). Bahan utama/isi: {ing_preview}")
        last_keys = state.get("last_keys") or []
        if last_keys:
            items = []
            for idx, k in enumerate(last_keys[:5], 1):
                if int(k) in self.rec.recipes.index:
                    c = self.store.card(int(k))
                    items.append(f"{idx}. {c['name']} ({c['country']})")
            if items:
                lines.append("- Daftar rekomendasi terakhir: " + " | ".join(items))
        if state.get("pantry_ingredients"):
            lines.append("- Bahan yang disebut dimiliki pengguna: " + ", ".join(state["pantry_ingredients"][-10:]))
        if state.get("allergies"):
            lines.append("- Alergi (kategori medis, wajib dipatuhi): " + ", ".join(state["allergies"]))
        if state.get("prohibitions"):
            lines.append("- Pantangan wajib (tidak boleh/tidak bisa dimakan): " + ", ".join(state["prohibitions"]))
        if state.get("dislikes"):
            lines.append("- Bahan tidak disukai: " + ", ".join(state["dislikes"]))
        if state.get("diet_profile"):
            lines.append("- Pilihan diet sesi: " + ", ".join(state["diet_profile"]))
        if state.get("cooking_prefs"):
            lines.append("- Preferensi memasak: " + ", ".join(state["cooking_prefs"]))
        if state.get("discussed_subs"):
            subs = [f"{s.get('target')}->{s.get('replacement') or '?'}" for s in state["discussed_subs"][-4:]]
            lines.append("- Substitusi yang sudah dibahas: " + ", ".join(subs))
        if state.get("modifications"):
            lines.append("- Modifikasi resep aktif: " + "; ".join(state["modifications"][-3:]))
        return "\n".join(lines) if lines else "- Sesi baru (belum ada resep atau preferensi tersimpan)."

    # ------------------------------------------------------------------ ekstraksi & pemahaman
    def _understand_turn(
        self,
        text: str,
        history: list[dict],
        state: dict,
        pred: dict,
    ) -> dict:
        rule = self.rules.extract(text)
        low = text.lower()
        local_intent = self._resolve_intent_offline(text, pred, rule, state)
        tu: TurnUnderstanding | None = None
        used_gemini = False

        # Optimasi kuota Free Tier:
        # Mode default ("fallback") memakai SVM Tahap 4 + RuleExtractor Tahap 5 dulu (0 kuota API).
        # Gemini NLU (understand) hanya dipanggil bila lokal tidak yakin ("klarifikasi") atau bila GEMINI_NLU_MODE="always".
        need_gemini_nlu = self.gemini.enabled and (
            GEMINI_NLU_MODE == "always"
            or (GEMINI_NLU_MODE != "off" and local_intent == "klarifikasi")
        )
        if need_gemini_nlu:
            tu = self.gemini.understand(text, history, self._state_summary(state), self.rec.countries)
            if tu is not None:
                used_gemini = True

        if tu is not None:
            raw_ent = EntityExtraction(
                bahan=tu.bahan,
                bahan_dikecualikan=tu.bahan_dikecualikan,
                nama_resep=tu.target_recipe_name,
                negara=tu.negara,
                diet=tu.diet,
                preferensi=tu.preferensi,
                referensi=tu.referensi,
                nomor_resep=tu.nomor_resep,
                intent_hint=tu.intent,
            )
            ent = validate(raw_ent, self.rec)
            # Pengaman: pantangan/alergi & entitas tegas dari rule extractor selalu ikut
            for e in rule.bahan_dikecualikan:
                if e not in ent.bahan_dikecualikan:
                    ent.bahan_dikecualikan.append(e)
            ent.bahan = [b for b in ent.bahan if b.nama not in ent.bahan_dikecualikan]
            if not ent.bahan and rule.bahan and tu.intent in SEARCH_INTENTS | {"cari_pengganti_bahan", "tanya_takaran"}:
                ent.bahan = rule.bahan
            if not ent.negara and rule.negara:
                ent.negara = rule.negara
            if not ent.diet and rule.diet:
                ent.diet = rule.diet
            if not ent.preferensi and rule.preferensi:
                ent.preferensi = rule.preferensi
            if ent.referensi == "tidak_ada" and rule.referensi != "tidak_ada":
                ent.referensi, ent.nomor_resep = rule.referensi, rule.nomor_resep

            intent = tu.intent if tu.intent in INTENTS else self._resolve_intent_offline(text, pred, ent, state)
            if intent in {"di_luar_topik", "sapaan", "terima_kasih", "bantuan"} and (
                len(ent.bahan) >= 2
                or ent.preferensi
                or ((ent.negara or ent.diet) and re.search(r"\b(resep|masak|masakan|makanan|hidangan|menu|kuliner)\b", low))
            ):
                intent = "cari_resep"
            return {
                "ent": ent,
                "intent": intent,
                "used_extract": used_gemini,
                "is_new_topic": tu.is_new_topic or bool(NEW_TOPIC_PATTERN.search(low)),
                "mod_desc": tu.modifikasi,
                "servings_target": tu.servings_target,
                "want_similar": tu.want_similar,
                "want_fewer": tu.want_fewer_ingredients,
                "sub_target": tu.substitute_target,
                "sub_candidate": tu.substitute_candidate,
                "clarification": tu.clarification_needed,
            }

        # Mode offline / Gemini gagal -> aturan + SVM yang diperkaya konteks
        ent = rule
        intent = self._resolve_intent_offline(text, pred, ent, state)
        m_serv = SERVINGS_PATTERN.search(low)
        servings = int(m_serv.group(1)) if m_serv else None
        is_new = bool(NEW_TOPIC_PATTERN.search(low))
        if ent.negara and not any(w in low for w in ("yang", "dan", "juga", "aja", "saja")):
            is_new = True
        if ent.nama_resep and state.get("current_key") is not None:
            cur_name = self.store.card(int(state["current_key"]))["name"].lower()
            if ent.nama_resep.lower() not in cur_name and cur_name not in ent.nama_resep.lower():
                is_new = True
        return {
            "ent": ent,
            "intent": intent,
            "used_extract": False,
            "is_new_topic": is_new,
            "mod_desc": text if intent == "modifikasi_resep" else None,
            "servings_target": servings,
            "want_similar": bool(re.search(r"\b(mirip|serupa|sejenis|similar)\b", low)),
            "want_fewer": bool(re.search(r"\b(lebih sedikit|sedikit bahan|fewer ingredients)\b", low)),
            "sub_target": None,
            "sub_candidate": None,
            "clarification": intent == "klarifikasi",
        }

    def _resolve_intent_offline(self, text: str, pred: dict, ent: EntityExtraction, state: dict) -> str:
        low = text.lower()
        has_active = state.get("current_key") is not None or bool(state.get("last_keys"))

        # 1. Pertanyaan modifikasi pada resep yang sedang dibahas
        if state.get("current_key") is not None and MOD_PATTERN.search(low) and not ent.bahan and not ent.negara:
            return "modifikasi_resep"

        # 1b. Permintaan resep lain / resep mirip ("ada resep lain yang mirip?", "resep yang serupa")
        if re.search(r"\b(resep|masakan|makanan|hidangan|menu)\b", low) and re.search(
            r"\b(mirip|serupa|sejenis|similar|lain|lainnya|berbeda|variasi)\b", low
        ) and not re.search(r"\b(ganti|gantinya|pengganti|diganti|substitusi)\b", low):
            return "cari_resep"

        # 1c. Penambahan atau penggantian daftar bahan di sesi ("Tambahkan telur ke bahan yang tadi")
        if ent.bahan and (ADD_ING_CUE.search(low) or REPLACE_ING_CUE.search(low)):
            return "cari_resep"

        # 2. Pertanyaan substitusi kontekstual ("susunya bisa diganti nggak?", "kalau nggak punya mentega?")
        explicit_sub_word = bool(re.search(r"\b(ganti|gantinya|pengganti|diganti|substitusi|pakai apa|pake apa)\b", low))
        stock_absence_q = bool(
            not ent.bahan
            and re.search(r"\b(nggak punya|gak punya|tidak punya|tidak ada|gak ada|nggak ada)\b", low)
            and (has_active or "?" in text)
        )
        if SUB_CUE_PATTERN.search(low) and (ent.bahan or ent.bahan_dikecualikan) and (explicit_sub_word or stock_absence_q) and not re.search(
            r"\b(resep|masakan|makanan|cari|rekomendasi)\b", low
        ):
            return "cari_pengganti_bahan"

        # 3. Pengetahuan kuliner umum (jika tidak langsung meminta pencarian resep berbasis stok bahan/negara)
        k_hits = lookup_knowledge(text)
        explicit_knowledge = bool(
            re.search(r"\b(apa\s+beda|bedanya|perbedaan|kenapa|mengapa|fungsi|cara\s+simpan|menyimpan|meal\s+prep|konversi|berapa\s+(?:ml|gram))\b", low)
        ) and not re.search(r"\b(resep|rekomendasi|masak\s+apa)\b", low)
        if k_hits and (
            explicit_knowledge
            or not (len(ent.bahan) >= 2 or ent.negara or re.search(r"\b(resep.*(?:dari|pakai|dengan)|rekomendasi)\b", low))
        ):
            if any(w in low for w in ("kenapa", "mengapa", "beda", "perbedaan", "fungsi", "cara simpan", "menyimpan", "tahan", "tips", "meal prep", "siapkan", "takaran", "konversi", "berapa ml", "berapa gram", "tanpa susu", "nasi sisa", "leftover", "autentik", "authentic", "dense", "bantat", "heavy cream", "baking powder", "baking soda", "taste better", "lebih enak", "kurangi pedas", "less spicy", "vegetarian")):
                return "tanya_kuliner"

        intent = pred["intent"]
        if intent == "tidak_yakin":
            hint = ent.intent_hint if ent.intent_hint in INTENTS else None
            if hint:
                return hint
            if ent.referensi in ("resep_ke_n", "resep_terakhir") and has_active:
                if re.search(r"\b(cara|langkah|bikin|buat|masak|step)\b", low):
                    return "tanya_cara_masak"
                if re.search(r"\b(takaran|berapa|jumlah|porsi)\b", low):
                    return "tanya_takaran"
                return "tanya_bahan"
            if ent.bahan or ent.nama_resep or ent.negara or ent.diet or ent.preferensi or ent.bahan_dikecualikan:
                return "cari_resep"
            if k_hits:
                return "tanya_kuliner"
            return pred["raw_intent"] if pred["score"] > -0.5 else "klarifikasi"

        # Koreksi jika SVM mengira di_luar_topik/sapaan padahal kalimat berisi entitas resep/kuliner
        if intent in {"di_luar_topik", "sapaan", "terima_kasih", "bantuan"}:
            if k_hits:
                return "tanya_kuliner"
            if (
                len(ent.bahan) >= 2
                or ent.preferensi
                or ent.bahan_dikecualikan
                or ((ent.negara or ent.diet or ent.nama_resep) and re.search(r"\b(resep|masak|masakan|makanan|hidangan|menu|kuliner|cook|recipe|eat|make)\b", low))
            ):
                return "cari_resep"
            if ent.referensi in ("resep_ke_n", "resep_terakhir") and has_active:
                return "tanya_cara_masak" if re.search(r"\b(cara|bikin|masak|langkah)\b", low) else "tanya_bahan"
        return intent

    # ------------------------------------------------------------------ jawaban cadangan (tanpa Gemini)
    def _fallback_reply(self, intent: str, r, ent: EntityExtraction, rng: random.Random, message: str) -> str:
        if r.mode == "none":
            return (
                "Resep mana yang kamu maksud? Sebutkan nama resepnya, atau minta rekomendasi dulu supaya kita punya resep untuk dibahas."
                if intent in DETAIL_INTENTS | {"modifikasi_resep"}
                else "Bahan apa yang ingin diganti? Sebutkan nama bahannya ya."
            )
        if r.mode == "substitute":
            return substitute_reply(r.context, r.filters.get("targets", []), rng, r.filters)
        if r.mode == "detail":
            return detail_reply(intent, self.store.detail(r.focus_key), r.filters.get("wanted") or [], rng)
        if r.mode == "modify":
            return modify_reply(r.filters, rng)
        if r.mode == "culinary":
            return culinary_reply(r.picks, r.filters, rng)
        if r.mode == "content_check":
            return content_check_reply(r.filters, rng)
        if r.mode == "restriction":
            return restriction_reply(r.filters, rng)
        return search_reply(
            r.picks,
            r.filters,
            rng,
            more=bool(MORE_WORDS.search(message.lower())),
            rand=(r.note == "rekomendasi acak"),
        )

    def _offer(self, intent: str, r, picks: list[dict]):
        if r.mode == "search" and picks:
            return {"rewrite": "bahan-bahannya apa saja?", "key": picks[0]["id"]}, "search"
        if r.mode == "detail":
            if intent == "tanya_cara_masak":
                return {"canned": "tanya_langkah"}, "cara"
            return {"rewrite": "cara masaknya gimana?", "key": r.focus_key}, "bahan"
        if r.mode == "substitute" and r.filters.get("offer_ing"):
            return {"rewrite": f"resep dengan {r.filters['offer_ing']}", "key": None}, "sub"
        if r.mode == "restriction":
            return {"rewrite": "rekomendasikan resep yang sesuai pantanganku", "key": None}, None
        return None, None

    def _canned_or_gemini(self, intent: str, message: str, history: list[dict], state: dict, rng: random.Random) -> tuple[str, bool, str]:
        """Untuk sapaan/terima_kasih/pamit singkat hemat kuota pakai lokal; bantuan/klarifikasi/di_luar_topik pakai Gemini bila aktif."""
        local_save_quota = {"sapaan", "terima_kasih", "pamit", "ok_tanpa_konteks", "tolak_tawaran", "tanya_langkah"}
        if self.gemini.enabled and intent not in local_save_quota:
            hint_map = {
                "sapaan": "Sapa pengguna dengan ramah dan ajak bercerita soal bahan atau masakan yang diinginkan.",
                "terima_kasih": "Balas ucapan terima kasih dengan hangat dan tawarkan bantuan memasak lain bila perlu.",
                "pamit": "Ucapkan selamat tinggal dengan hangat dan doakan masakannya sukses.",
                "bantuan": "Jelaskan secara ringkas kemampuan RecipeMate (cari resep dari bahan/negara/diet/alergi, langkah & takaran, substitusi bahan, modifikasi porsi/rasa, tips kuliner).",
                "di_luar_topik": "Sampaikan dengan sopan dan santai bahwa topik itu di luar keahlian RecipeMate yang khusus seputar memasak, bahan dapur, dan resep, lalu arahkan kembali ke topik memasak.",
                "klarifikasi": "Minta klarifikasi dengan ramah karena maksud pengguna belum cukup jelas, beri 2 contoh singkat hal yang bisa ditanyakan.",
                "ok_tanpa_konteks": "Tanggapi persetujuan singkat pengguna dan tanya mau mencari resep dari bahan apa atau topik masak apa.",
                "tolak_tawaran": "Tanggapi penolakan tawaran dengan santai dan persilakan tanya kapan saja jika butuh ide masak lain.",
                "tanya_langkah": "Tanyakan langkah nomor berapa dari resep yang sedang dibahas yang ingin dijelaskan lebih rinci.",
            }
            ctx = f"INSTRUKSI KONTEKS PERCAKAPAN ({intent}):\n{hint_map.get(intent, '')}"
            ans = self.gemini.answer(message, history, ctx, self._state_summary(state))
            if ans:
                return ans, True, "gemini"
        return canned(intent, rng), False, "baku"

    def _focus_card(self, state: dict) -> dict | None:
        cur = state.get("current_key")
        if cur is not None and int(cur) in self.rec.recipes.index:
            return self.store.card(int(cur))
        return None

    # ------------------------------------------------------------------ alur utama
    def handle(self, message: str, session_id: str | None = None, focus_recipe_id: int | None = None) -> dict:
        message = message.strip()
        sid = self.memory.ensure_session(session_id, message)
        state = self.memory.state(sid)
        history = self.memory.history(sid, MEMORY_TURNS)

        if focus_recipe_id is not None and int(focus_recipe_id) in self.rec.recipes.index:
            fid = int(focus_recipe_id)
            state["current_key"] = fid
            state["last_keys"] = [fid] + [k for k in state["last_keys"] if k != fid]
            state.setdefault("last_names", {})[str(fid)] = self.store.card(fid)["name"]

        rng = random.Random(f"{sid}-{len(history)}")
        original, pend = message, state.get("pending")
        state["pending"] = None
        low = message.lower().strip(" .!?,")
        ex = self.rules.extract(message)
        short = len(low.split()) <= 4 and not (ex.bahan or ex.preferensi or ex.negara or ex.diet or ex.bahan_dikecualikan)
        bare_yes = low in {"ya", "iya", "yap", "yup", "oke", "ok", "okay", "boleh", "mau", "siap", "sip", "yuk", "ayo", "gas", "lanjut", "baik"}
        bare_no = low in {"tidak", "nggak", "gak", "enggak", "engga", "ga", "nggak usah", "gak usah", "tidak usah", "cukup", "nanti saja", "nanti aja", "skip"}

        canned_key = None
        if pend and short and AFFIRM.match(low):
            if pend.get("canned"):
                canned_key = pend["canned"]
            else:
                message = pend["rewrite"]
                if pend.get("key") is not None:
                    pk = int(pend["key"])
                    state["current_key"] = pk
                    state["last_keys"] = [pk] + [k for k in state["last_keys"] if k != pk]
        elif bare_no:
            canned_key = "tolak_tawaran"
        elif bare_yes:
            canned_key = "ok_tanpa_konteks"

        if canned_key:
            reply, used_g, ans_by = self._canned_or_gemini(canned_key, original, history, state, rng)
            q_rep = START_CHIPS if canned_key != "tanya_langkah" else []
            meta = {"used_gemini": used_g, "answer_by": ans_by, "fallback_reason": None if used_g else self.gemini.last_error_reason, "quick_replies": q_rep}
            self.memory.add(sid, "user", original, canned_key)
            self.memory.add(sid, "ai", reply, canned_key, [], {}, meta=meta)
            self.memory.save_state(sid, state)
            return {
                "session_id": sid,
                "intent": canned_key,
                "reply": reply,
                "picks": [],
                "entities": {},
                "used_gemini": used_g,
                "answer_by": ans_by,
                "fallback_reason": meta["fallback_reason"],
                "context": "",
                "quick_replies": q_rep,
                "focus_recipe": self._focus_card(state),
                "active_restrictions": get_active_restrictions(state),
                "intent_score": 0.0,
            }

        pred = self.intent.predict(message)

        # Prioritas 1: Pertanyaan kandungan bahan ("Sup asam pedas mengandung babi ngga?")
        # Jawab langsung dari pemeriksaan bahan resep, jangan simpan bahan ke pantangan / pantry, jangan lempar rekomendasi tak diminta.
        cq = detect_content_question(message, self.rec)
        if cq is not None:
            r = self.retriever.check_content(message, cq, state)
            gem_reply = self.gemini.answer(original, history, r.context, self._state_summary(state)) if self.gemini.enabled else None
            used_gemini = bool(gem_reply)
            if gem_reply:
                answer_by, reply, fallback_reason = "gemini", gem_reply, None
            else:
                answer_by, reply, fallback_reason = "validasi_bahan", content_check_reply(r.filters, rng), self.gemini.last_error_reason
            q_rep = quick_replies("cek_kandungan_bahan", "content_check", [], r.filters)
            ent_dict = EntityExtraction(nama_resep=cq.get("dish_query")).model_dump()
            meta = {"used_gemini": used_gemini, "answer_by": answer_by, "fallback_reason": fallback_reason, "quick_replies": q_rep}
            self.memory.add(sid, "user", original, "cek_kandungan_bahan")
            self.memory.add(sid, "ai", reply, "cek_kandungan_bahan", [], ent_dict, meta=meta)
            self.memory.save_state(sid, state)
            return {
                "session_id": sid,
                "intent": "cek_kandungan_bahan",
                "reply": reply,
                "picks": [],
                "entities": ent_dict,
                "used_gemini": used_gemini,
                "answer_by": answer_by,
                "fallback_reason": fallback_reason,
                "context": r.context,
                "quick_replies": q_rep,
                "focus_recipe": self._focus_card(state),
                "active_restrictions": get_active_restrictions(state),
                "intent_score": round(pred["score"], 3),
            }

        # Prioritas 2: Pembaruan pantangan terstruktur (alergi / pantangan wajib / tidak disukai / diet / penghapusan eksplisit)
        diet_upd = extract_dietary_update(message, self.rec)
        u = self._understand_turn(message, history, state, pred)
        ent: EntityExtraction = u["ent"]
        intent: str = u["intent"]
        is_new_topic: bool = u["is_new_topic"]

        # Pastikan penghapusan eksplisit atau penambahan pantangan tersimpan dengan kategori yang benar
        upd_result = apply_dietary_update(state, diet_upd) if diet_upd.is_explicit_update else None
        if diet_upd.is_explicit_update and is_standalone_restriction_statement(message, diet_upd, ent, state):
            r = self.retriever.manage_restrictions(upd_result, state)
            offer, _ = self._offer("atur_pantangan", r, [])
            state["pending"] = offer
            gem_reply = self.gemini.answer(original, history, r.context, self._state_summary(state)) if self.gemini.enabled else None
            used_gemini = u["used_extract"] or bool(gem_reply)
            if gem_reply:
                answer_by, reply, fallback_reason = "gemini", gem_reply, None
            else:
                answer_by, reply, fallback_reason = "profil_pantangan", restriction_reply(r.filters, rng), self.gemini.last_error_reason
            q_rep = quick_replies("atur_pantangan", "restriction", [], r.filters)
            ent_dict = ent.model_dump()
            meta = {"used_gemini": used_gemini, "answer_by": answer_by, "fallback_reason": fallback_reason, "quick_replies": q_rep}
            self.memory.add(sid, "user", original, "atur_pantangan")
            self.memory.add(sid, "ai", reply, "atur_pantangan", [], ent_dict, meta=meta)
            self.memory.save_state(sid, state)
            return {
                "session_id": sid,
                "intent": "atur_pantangan",
                "reply": reply,
                "picks": [],
                "entities": ent_dict,
                "used_gemini": used_gemini,
                "answer_by": answer_by,
                "fallback_reason": fallback_reason,
                "context": r.context,
                "quick_replies": q_rep,
                "focus_recipe": self._focus_card(state),
                "active_restrictions": get_active_restrictions(state),
                "intent_score": round(pred["score"], 3),
            }

        # Pertanyaan detail tanpa menanyakan bahan/langkah spesifik, namun membawa filter -> cari/saring resep
        if intent in DETAIL_INTENTS and not ent.nama_resep and (ent.bahan or ent.preferensi or ent.negara or ent.diet or ent.bahan_dikecualikan):
            asks_detail = re.search(
                r"\b(bahan|bahannya|takaran|berapa|cara|langkah|gimana|bagaimana|dimasak|membuat|bikin|resep (?:ini|itu)|ukuran|banyak)\b",
                message.lower(),
            )
            if state.get("current_key") is None or not asks_detail:
                intent = "cari_resep"

        # Perbarui profil sesi persisten dari entitas yang baru disebut.
        # Bedakan "tidak punya X" (stok sementara, hanya dikecualikan pada pencarian ini) vs pantangan/alergi persisten.
        is_stock_absence_only = bool(
            re.search(r"\b(?:tidak|nggak|ngga|gak|ga|enggak)\s+punya\b|\b(?:gapunya|gakpunya|nggakpunya)\b", message.lower())
            and not diet_upd.is_explicit_update
        )
        active_forb = set(all_active_forbidden(state))
        if not is_stock_absence_only:
            for ex_ing in ent.bahan_dikecualikan:
                if ex_ing not in active_forb:
                    state.setdefault("prohibitions", []).append(ex_ing)
                    active_forb.add(ex_ing)
                if ex_ing in state["pantry_ingredients"]:
                    state["pantry_ingredients"].remove(ex_ing)
        if REPLACE_ING_CUE.search(message.lower()) and ent.bahan:
            state["pantry_ingredients"] = [b.nama for b in ent.bahan if b.nama not in active_forb]
        else:
            for b in ent.bahan:
                if b.nama not in state["pantry_ingredients"] and b.nama not in active_forb:
                    state["pantry_ingredients"].append(b.nama)
        for d in ent.diet:
            if d not in state["diet_profile"]:
                state["diet_profile"].append(d)
        for c in ent.negara:
            if c not in state["preferred_cuisines"]:
                state["preferred_cuisines"].append(c)
        for p in ent.preferensi:
            if p not in state["cooking_prefs"]:
                state["cooking_prefs"].append(p)

        if is_new_topic and intent in SEARCH_INTENTS:
            state["last_entities"] = {}

        used_gemini = u["used_extract"]
        picks: list[dict] = []
        reply: str
        ctx = ""
        mode, filt = "canned", {}
        answer_by = "baku"
        fallback_reason: str | None = None

        if intent in CANNED:
            reply, g_ans, answer_by = self._canned_or_gemini(intent, original, history, state, rng)
            used_gemini = used_gemini or g_ans
            if not g_ans:
                fallback_reason = self.gemini.last_error_reason
        else:
            if intent in SEARCH_INTENTS:
                r = self.retriever.search(
                    message,
                    ent,
                    state,
                    TOP_K,
                    rng,
                    allow_random=(intent == "rekomendasi_resep"),
                    is_new_topic=is_new_topic,
                    want_similar=u["want_similar"],
                    want_fewer=u["want_fewer"],
                )
            elif intent in DETAIL_INTENTS:
                r = self.retriever.detail(message, ent, state, intent)
            elif intent == "cari_pengganti_bahan":
                r = self.retriever.substitute(
                    message, ent, state, sub_target=u["sub_target"], sub_candidate=u["sub_candidate"]
                )
            elif intent == "modifikasi_resep":
                r = self.retriever.modify(
                    message, ent, state, mod_desc=u["mod_desc"], servings_target=u["servings_target"]
                )
            elif intent == "tanya_kuliner":
                r = self.retriever.culinary(message, ent, state)
            else:
                r = None

            if r is not None:
                # Gerbang validasi akhir wajib sebelum dikirim ke Gemini atau frontend (LLM tidak dapat melewati aturan ini)
                final_forbidden = all_active_forbidden(state, ent.bahan_dikecualikan)
                final_diets = list(dict.fromkeys(list(state.get("diet_profile", [])) + list(ent.diet)))
                if r.mode in {"search", "culinary"} and r.picks and (final_forbidden or final_diets):
                    r.picks, rejected_gate = validate_picks_final(
                        r.picks, self.rec, self.store, final_forbidden, final_diets
                    )
                    if rejected_gate and not r.picks and r.mode == "search":
                        r.context = (
                            "TIDAK ADA RESEP YANG LOLOS VALIDASI AKHIR PANTANGAN. "
                            f"Pantangan aktif: {final_forbidden or '-'}, diet: {final_diets or '-'}. "
                            "Jelaskan jujur kepada pengguna bahwa belum ditemukan resep yang dapat dipastikan aman."
                        )
                picks = r.picks
                ctx = r.context
                no_filter = (
                    r.mode == "search"
                    and not picks
                    and not any(r.filters.get(k) for k in ("bahan", "negara", "diet", "excluded", "prefs"))
                    and not ent.nama_resep
                    and not u["want_similar"]
                    and not u["want_fewer"]
                )
                if no_filter:
                    r = None

            if r is None:
                reply, g_ans, answer_by = self._canned_or_gemini("klarifikasi", original, history, state, rng)
                used_gemini = used_gemini or g_ans
                if not g_ans:
                    fallback_reason = self.gemini.last_error_reason
            else:
                offer, offer_kind = self._offer(intent, r, picks)
                state["pending"] = offer
                ctx_g = r.context + (f"\nTAWARAN PENUTUP: {OFFER_TEXT[offer_kind]}" if offer_kind else "")
                gem_reply = self.gemini.answer(original, history, ctx_g, self._state_summary(state)) if self.gemini.enabled else None
                used_gemini = used_gemini or bool(gem_reply)
                if gem_reply:
                    answer_by = "gemini"
                    reply = gem_reply
                    fallback_reason = None
                else:
                    answer_by = "kuliner_lokal" if r.mode == "culinary" else "templat"
                    fallback_reason = self.gemini.last_error_reason
                    reply = self._fallback_reply(intent, r, ent, rng, message)
                mode, filt = r.mode, r.filters
                state["last_mode"] = mode

                # Perbarui memori konteks resep
                if r.mode == "search" and picks:
                    keys = [p["id"] for p in picks]
                    state["last_keys"] = keys
                    state["last_names"].update({str(p["id"]): p["name"] for p in picks})
                    state["current_key"] = keys[0]
                    state["shown_keys"] = list(dict.fromkeys(state.get("shown_keys", []) + keys))[-60:]
                    f = r.filters
                    state["last_entities"] = {k: f.get(k, []) for k in ("bahan", "negara", "diet", "excluded", "prefs")}
                elif r.mode == "detail" and r.focus_key is not None:
                    state["current_key"] = r.focus_key
                    state["last_names"][str(r.focus_key)] = picks[0]["name"] if picks else ""
                    if r.focus_key not in state["last_keys"]:
                        state["last_keys"] = [r.focus_key] + state["last_keys"]
                elif r.mode == "substitute":
                    for t in r.filters.get("targets", [])[:1]:
                        state["discussed_subs"] = (state.get("discussed_subs", []) + [{
                            "target": t,
                            "replacement": r.filters.get("replacement") or r.filters.get("offer_ing"),
                            "recipe_id": r.focus_key,
                        }])[-10:]
                elif r.mode == "modify" and r.focus_key is not None:
                    state["current_key"] = r.focus_key
                    state["modifications"] = (state.get("modifications", []) + [r.filters.get("mod_desc") or original])[-6:]
                elif r.mode == "culinary" and picks:
                    keys = [p["id"] for p in picks]
                    state["last_keys"] = keys
                    state["last_names"].update({str(p["id"]): p["name"] for p in picks})
                    if state.get("current_key") is None:
                        state["current_key"] = keys[0]

        q_rep = quick_replies(intent, mode, picks, filt)
        ent_dict = ent.model_dump()
        meta = {
            "used_gemini": used_gemini,
            "answer_by": answer_by,
            "fallback_reason": fallback_reason,
            "quick_replies": q_rep,
        }
        self.memory.add(sid, "user", original, intent)
        self.memory.add(sid, "ai", reply, intent, picks, ent_dict, meta=meta)
        self.memory.save_state(sid, state)
        return {
            "session_id": sid,
            "intent": intent,
            "reply": reply,
            "picks": picks,
            "entities": ent_dict,
            "used_gemini": used_gemini,
            "answer_by": answer_by,
            "fallback_reason": fallback_reason,
            "context": ctx,
            "quick_replies": q_rep,
            "focus_recipe": self._focus_card(state),
            "active_restrictions": get_active_restrictions(state),
            "intent_score": round(pred["score"], 3),
        }

    def regenerate(self, session_id: str) -> dict | None:
        last_msg = self.memory.pop_last_turn_for_regen(session_id)
        if not last_msg:
            return None
        return self.handle(last_msg, session_id=session_id)
