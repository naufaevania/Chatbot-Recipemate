"""Orkestrasi chatbot: NLU kontekstual (Gemini + SVM + aturan) -> memori sesi -> retrieval & pengetahuan kuliner -> jawaban."""
from __future__ import annotations
import random
import re
from .config import DATA_DIR, GENERATE_PANTRY_RECIPES, MEMORY_TURNS, TOP_K
from .culinary_knowledge import lookup_knowledge
from .dietary import (
    all_active_forbidden,
    apply_dietary_update,
    check_ingredient_against_term,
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
    r"\b(?:lebih\s+(?:(?:tidak|kurang)\s+)?(?:manis|pedas|gurih|asin|ringan|sehat|mudah|cepat|creamy|berkrim)|"
    r"kurangi\s+(?:pedas|gula|garam|minyak|manis|asin)|"
    r"kurang\s+(?:pedas|manis|asin|gurih|berminyak)|"
    r"(?:tidak|nggak|gak|ga|jangan)\s+terlalu\s+(?:pedas|manis|asin|berminyak|berlemak)|"
    r"biar\s+(?:tidak|nggak|gak|ga)\s+(?:pedas|manis|asin)|"
    r"(?:buat|bikin)\s+(?:lebih\s+)?(?:sehat|gurih|creamy|berkrim)|"
    r"untuk\s+\d+\s*(?:porsi|orang)|jadi\s+\d+\s*(?:porsi|orang)|"
    r"versi\s+(?:vegetarian|vegan|halal)|"
    r"kalau\s+(?:mau|ingin|pengen|pengin)\s+lebih)\b"
)
SERVINGS_PATTERN = re.compile(r"\b(?:untuk|jadi|buat|skala)\s+(\d{1,2})\s*(?:porsi|orang|servings?|people)\b")
SUB_CUE_PATTERN = re.compile(
    r"\b(ganti|gantinya|pengganti|diganti|digantikan|substitusi|tukar|ditukar|"
    r"(?:nggak|gak|ga|tidak)\s+(?:punya|ada)|habis|tanpa)\b"
)
FOLLOWUP_MEASURE_PATTERN = re.compile(
    r"\b(?:takaran(?:nya)?|perbandingan(?:nya)?|rasio(?:nya)?|jumlah(?:nya)?|ukurannya|porsinya)\b"
)
NEW_TOPIC_PATTERN = re.compile(r"\b(ganti topik|topik baru|ganti menu|cari yang lain aja|mulai baru|lupakan yang tadi)\b")
CLEAR_ALLERGY_PATTERN = re.compile(r"\b(abaikan alergi|tidak alergi lagi|hapus pantangan|boleh pakai semua)\b")
CULINARY_QUESTION_PATTERN = re.compile(
    r"\b(?:apa\s+(?:bedanya|perbedaan|itu|fungsi)|beda(?:nya)?|perbedaan|fungsi|"
    r"kenapa|mengapa|bagaimana\s+cara\s+(?:membuat|memasak)|cara\s+(?:membuat|memasak)|"
    r"tips|meal\s+prep|troubleshoot)\b"
)
# Pernyataan stok bahan yang dikonfirmasi pengguna ("aku punya ...", "bahan yang ada di kulkas ...")
PANTRY_REQUEST_PATTERN = re.compile(
    r"\b(?:(?:aku|saya|kami|gue)\s+(?:cuma\s+|hanya\s+)?(?:punya|memiliki|ada)|"
    r"bahan(?:-bahan)?\s+(?:yang\s+)?(?:aku\s+|saya\s+)?(?:punya|tersedia|ada)|"
    r"tersedia|stok(?:ku)?|yang aku punya|yang saya punya|"
    r"ada di (?:rumah|kulkas|dapur)|di (?:rumah|kulkas|dapur) ada|i have|i only have)\b"
)


class OnlineGeminiUnavailable(RuntimeError):
    """Kegagalan yang aman ditampilkan ke pengguna pada deployment yang mewajibkan respons Gemini langsung."""


class ChatService:
    def __init__(
        self,
        gemini: GeminiService | None = None,
        memory: Memory | None = None,
        require_online: bool = False,
        generate_pantry_recipes: bool | None = None,
    ):
        self.rec = get_recommender()
        self.store = RecipeStore(self.rec)
        self.retriever = Retriever(self.rec, self.store, DATA_DIR)
        self.intent = get_intent_classifier()
        self.rules = RuleExtractor(self.rec)
        self.gemini = gemini or GeminiService()
        self.memory = memory or Memory()
        self.require_online = require_online
        self.generate_pantry_recipes = GENERATE_PANTRY_RECIPES if generate_pantry_recipes is None else generate_pantry_recipes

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
        if state.get("generated_recipes"):
            lines.append(
                "- Resep Gemini yang terakhir dibuat: "
                + ", ".join(recipe.get("name", "") for recipe in state["generated_recipes"][:3])
            )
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

    # ------------------------------------------------------------------ resep yang disusun Gemini (opsional)
    def _generated_recipe_allowed(self, recipe, forbidden: list[str], diets: list[str]) -> bool:
        """Saring resep hasil Gemini dengan mesin pantangan yang sama dengan resep database."""
        names = [item.name.lower().strip() for item in recipe.ingredients]
        normalized = [self.rec.normalize(name) or name for name in names]
        for term in forbidden:
            for raw, name in zip(names, normalized):
                status, _ = check_ingredient_against_term(name, raw, term, self.rec)
                if status == "forbidden":
                    return False

        forbidden_vegetarian = ("kaldu ayam", "kaldu sapi", "kaldu daging", "saus tiram", "kecap ikan", "terasi", "ebi", "ikan teri", "gelatin")
        cat = self.rec.category
        for diet in diets:
            has_meat = any(cat.get(name) in {"MEA", "POU", "SEA"} for name in normalized)
            has_dairy = any(cat.get(name) == "DAI" for name in normalized)
            has_forbidden = any(term in raw for term in forbidden_vegetarian for raw in names)
            if diet == "vegetarian" and (has_meat or has_forbidden):
                return False
            if diet == "vegan" and (has_meat or has_dairy or has_forbidden or any("madu" in name for name in names)):
                return False
            if diet == "pescatarian" and any(cat.get(name) in {"MEA", "POU"} for name in normalized):
                return False
            if diet == "halal" and any(
                term in name for name in names for term in self.rec._pork + self.rec._alcohol
            ):
                return False
        return True

    def _generated_recipe_context(self, state: dict, u: dict) -> str:
        recipes = state.get("generated_recipes") or []
        if not recipes:
            return ""
        ent: EntityExtraction = u["ent"]
        key = ent.nomor_resep
        if ent.referensi == "resep_ke_n" and key and 1 <= key <= len(recipes):
            recipes = [recipes[key - 1]]
        elif ent.nama_resep:
            wanted = ent.nama_resep.lower()
            matching = [recipe for recipe in recipes if wanted in recipe["name"].lower()]
            if matching:
                recipes = matching
        blocks = []
        for recipe in recipes:
            ingredients = ", ".join(
                " ".join(x for x in (item["quantity"], item["unit"], item["name"]) if x)
                for item in recipe["ingredients"]
            )
            steps = "\n".join(f"{n}. {step}" for n, step in enumerate(recipe["steps"], 1))
            blocks.append(
                f"RESEP GEMINI YANG SEDANG DIBAHAS: {recipe['name']}\n"
                f"Deskripsi: {recipe['description']}\n"
                f"Estimasi: {recipe['time_minutes']} menit; porsi: {recipe['servings']}\n"
                f"Bahan: {ingredients}\nLangkah:\n{steps}"
            )
        return "\n\n".join(blocks)

    def _raise_if_online_required(self, default: str = "Gemini gagal menjawab. Coba lagi beberapa saat.") -> None:
        if self.require_online:
            raise OnlineGeminiUnavailable(self.gemini.last_error_reason or default)

    # ------------------------------------------------------------------ ekstraksi & pemahaman
    @staticmethod
    def _should_use_gemini_nlu(text: str, pred: dict, rule: EntityExtraction, state: dict) -> bool:
        """Hemat token & latensi: lewati panggilan NLU Gemini kedua bila SVM + aturan lokal sudah pasti."""
        low = text.lower()
        has_entities = bool(
            rule.bahan or rule.bahan_dikecualikan or rule.nama_resep or rule.negara or rule.diet or rule.preferensi
        )
        if pred["intent"] in {"sapaan", "terima_kasih", "pamit", "bantuan"} and not has_entities:
            return False
        has_context_cue = bool(
            re.search(r"\b(itu|tadi|ini|tersebut|sebelumnya|tetap|pertama|kedua|ketiga|terakhir|mirip|lain)\b", low)
            or SUB_CUE_PATTERN.search(low)
            or MOD_PATTERN.search(low)
            or FOLLOWUP_MEASURE_PATTERN.search(low)
        )
        if PANTRY_REQUEST_PATTERN.search(low) and rule.bahan and not has_context_cue:
            return False
        if pred["intent"] in SEARCH_INTENTS and pred["score"] > 0.15 and has_entities and not has_context_cue:
            return False
        return True

    def _understand_turn(
        self,
        text: str,
        history: list[dict],
        state: dict,
        pred: dict,
    ) -> dict:
        rule = self.rules.extract(text)
        low = text.lower()
        tu: TurnUnderstanding | None = None
        used_gemini = False

        if self.gemini.enabled and self._should_use_gemini_nlu(text, pred, rule, state):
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
            if not ent.bahan and rule.bahan and (
                tu.intent in SEARCH_INTENTS | {"cari_pengganti_bahan", "tanya_takaran"}
                or PANTRY_REQUEST_PATTERN.search(low)
            ):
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
            if intent not in {"cek_kandungan_bahan", "atur_pantangan"}:
                if (
                    state.get("current_key") is not None
                    and MOD_PATTERN.search(low)
                    and not ent.negara
                    and not re.search(r"\b(?:cari|rekomendasi|ada resep|resep lain)\b", low)
                ):
                    intent = "modifikasi_resep"
                elif (
                    state.get("current_key") is not None
                    and FOLLOWUP_MEASURE_PATTERN.search(low)
                    and not ent.negara
                    and not re.search(r"\b(?:cari|rekomendasi|resep lain)\b", low)
                    and intent not in {"cari_pengganti_bahan", "modifikasi_resep", "tanya_takaran"}
                ):
                    intent = "tanya_takaran"
                elif (
                    CULINARY_QUESTION_PATTERN.search(low)
                    and not re.search(r"\b(?:cari|rekomendasi)\s+resep\b", low)
                    and (lookup_knowledge(text) or ent.bahan or ent.nama_resep)
                ):
                    intent = "tanya_kuliner"
            if intent in {"di_luar_topik", "sapaan", "terima_kasih", "bantuan"} and (
                len(ent.bahan) >= 2
                or ent.preferensi
                or ((ent.negara or ent.diet) and re.search(r"\b(resep|masak|masakan|makanan|hidangan|menu|kuliner)\b", low))
            ):
                intent = "cari_resep"
            if PANTRY_REQUEST_PATTERN.search(low) and ent.bahan and intent not in {"cek_kandungan_bahan", "atur_pantangan"}:
                intent = "cari_resep"
            stay_on_focus = (
                state.get("current_key") is not None
                and intent in DETAIL_INTENTS | {"cari_pengganti_bahan", "modifikasi_resep"}
                and not NEW_TOPIC_PATTERN.search(low)
                and not ent.negara
            )
            return {
                "ent": ent,
                "intent": intent,
                "used_extract": used_gemini,
                "is_new_topic": False if stay_on_focus else (tu.is_new_topic or bool(NEW_TOPIC_PATTERN.search(low))),
                "mod_desc": tu.modifikasi or (text if intent == "modifikasi_resep" else None),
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
        if PANTRY_REQUEST_PATTERN.search(low) and ent.bahan and intent not in {"cek_kandungan_bahan", "atur_pantangan"}:
            intent = "cari_resep"
        m_serv = SERVINGS_PATTERN.search(low)
        servings = int(m_serv.group(1)) if m_serv else None
        is_new = bool(NEW_TOPIC_PATTERN.search(low))
        has_prev_ref = bool(re.search(r"\b(resepnya|tadi|sebelumnya|tetap|yang|dan|juga|aja|saja)\b", low))
        if ent.negara and not has_prev_ref:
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
        if (
            state.get("current_key") is not None
            and MOD_PATTERN.search(low)
            and not ent.negara
            and not re.search(r"\b(?:cari|rekomendasi|ada resep|resep lain)\b", low)
        ):
            return "modifikasi_resep"

        # 1a. Pertanyaan lanjutan takaran/perbandingan pada resep aktif ("Kalau takarannya sama?", "Berapa takarannya?")
        if (
            state.get("current_key") is not None
            and FOLLOWUP_MEASURE_PATTERN.search(low)
            and not ent.negara
            and not re.search(r"\b(?:cari|rekomendasi|resep lain)\b", low)
        ):
            return "tanya_takaran"

        # 1b. Permintaan resep lain / resep mirip ("ada resep lain yang mirip?", "resep yang serupa")
        if re.search(r"\b(resep|masakan|makanan|hidangan|menu)\b", low) and re.search(
            r"\b(mirip|serupa|sejenis|similar|lain|lainnya|berbeda|variasi)\b", low
        ) and not re.search(r"\b(ganti|gantinya|pengganti|diganti|substitusi)\b", NEW_TOPIC_PATTERN.sub(" ", low)):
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
        explicit_recipe_search = bool(re.search(r"\b(?:cari|rekomendasi)\s+resep\b", low))
        if (
            CULINARY_QUESTION_PATTERN.search(low)
            and not explicit_recipe_search
            and (k_hits or ent.bahan or ent.nama_resep)
        ):
            return "tanya_kuliner"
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
        """Untuk sapaan/terima_kasih/pamit/bantuan/di_luar_topik/klarifikasi: pakai Gemini bila aktif agar tidak robotik."""
        if self.gemini.enabled:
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

    def _explicit_focus_card(self, state: dict) -> dict | None:
        ek = state.get("explicit_focus_key")
        if ek is not None and int(ek) in self.rec.recipes.index:
            return self.store.card(int(ek))
        return None

    # ------------------------------------------------------------------ alur utama
    def handle(
        self,
        message: str,
        session_id: str | None = None,
        focus_recipe_id: int | None = None,
        owner_token: str | None = None,
        clear_focus: bool = False,
    ) -> dict:
        message = message.strip()
        if self.require_online and not self.gemini.enabled:
            raise OnlineGeminiUnavailable(
                self.gemini.last_error_reason or "Gemini belum aktif. Konfigurasikan GEMINI_API_KEY di server."
            )
        if session_id and owner_token is None:
            owner_token = self.memory.owner_token(session_id)
        sid = self.memory.ensure_session(session_id, message, owner_token)
        owner_token = self.memory.owner_token(sid)
        if not owner_token:
            owner_token = random.SystemRandom().getrandbits(128).to_bytes(16, "big").hex()
            self.memory.ensure_session(sid, message, owner_token)
        result = self._handle(message, sid, focus_recipe_id, clear_focus=clear_focus)
        result["owner_token"] = owner_token
        result.setdefault("generated_recipes", [])
        return result

    def _handle(self, message: str, sid: str, focus_recipe_id: int | None = None, clear_focus: bool = False) -> dict:
        state = self.memory.state(sid)
        history = self.memory.history(sid, MEMORY_TURNS)
        user_meta: dict = {}

        if focus_recipe_id is not None and int(focus_recipe_id) in self.rec.recipes.index:
            fid = int(focus_recipe_id)
            is_new_explicit_focus = state.get("explicit_focus_key") != fid
            state["current_key"] = fid
            state["explicit_focus_key"] = fid
            state["last_keys"] = [fid] + [k for k in state["last_keys"] if k != fid]
            card_info = self.store.card(fid)
            if card_info:
                state.setdefault("last_names", {})[str(fid)] = card_info["name"]
                if is_new_explicit_focus:
                    user_meta["context_recipe"] = {
                        "id": card_info["id"],
                        "name": card_info["name"],
                        "emoji": card_info.get("emoji"),
                        "hue": card_info.get("hue"),
                        "image_url": card_info.get("image_url"),
                    }
        elif clear_focus:
            state["explicit_focus_key"] = None
            state["current_key"] = None
            state["pending"] = None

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
            if not used_g:
                self._raise_if_online_required()
            q_rep = START_CHIPS if canned_key != "tanya_langkah" else []
            meta = {"used_gemini": used_g, "answer_by": ans_by, "fallback_reason": None if used_g else self.gemini.last_error_reason, "quick_replies": q_rep}
            self.memory.add(sid, "user", original, canned_key, meta=user_meta)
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
                self._raise_if_online_required()
                answer_by, reply, fallback_reason = "validasi_bahan", content_check_reply(r.filters, rng), self.gemini.last_error_reason
            q_rep = quick_replies("cek_kandungan_bahan", "content_check", [], r.filters)
            ent_dict = EntityExtraction(nama_resep=cq.get("dish_query")).model_dump()
            meta = {"used_gemini": used_gemini, "answer_by": answer_by, "fallback_reason": fallback_reason, "quick_replies": q_rep}
            self.memory.add(sid, "user", original, "cek_kandungan_bahan", meta=user_meta)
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
            used_gemini = bool(gem_reply)
            if gem_reply:
                answer_by, reply, fallback_reason = "gemini", gem_reply, None
            else:
                self._raise_if_online_required()
                answer_by, reply, fallback_reason = "profil_pantangan", restriction_reply(r.filters, rng), self.gemini.last_error_reason
            q_rep = quick_replies("atur_pantangan", "restriction", [], r.filters)
            ent_dict = ent.model_dump()
            meta = {"used_gemini": used_gemini, "answer_by": answer_by, "fallback_reason": fallback_reason, "quick_replies": q_rep}
            self.memory.add(sid, "user", original, "atur_pantangan", meta=user_meta)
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

        PREV_ING_REF = re.compile(
            r"\b(?:tetap\s+(?:dengan|pakai)|pakai\s+lagi|bahan(?:-bahan)?\s+(?:sebelumnya|tadi|yang\s+tadi)|(?:ketiga|kedua|semua)\s+bahan)\b",
            re.IGNORECASE,
        )
        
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
        # Stok bahan hanya diperbarui dari pernyataan yang dikonfirmasi ("aku punya ...") atau isyarat tambah/ganti bahan,
        # bukan dari sekadar menyebut bahan dalam pertanyaan ("apa fungsi susu dalam kue?").
        low_msg = message.lower()
        if REPLACE_ING_CUE.search(low_msg) and ent.bahan:
            state["pantry_ingredients"] = [b.nama for b in ent.bahan if b.nama not in active_forb]
        elif PANTRY_REQUEST_PATTERN.search(low_msg) or ADD_ING_CUE.search(low_msg):
            for b in ent.bahan:
                if b.nama not in state["pantry_ingredients"] and b.nama not in active_forb:
                    state["pantry_ingredients"].append(b.nama)
        # Diet permanen hanya dari pernyataan pribadi ("aku vegetarian"), sudah disimpan oleh apply_dietary_update;
        # "cari resep vegetarian" hanyalah filter untuk permintaan ini.
        for c in ent.negara:
            if c not in state["preferred_cuisines"]:
                state["preferred_cuisines"].append(c)
        for p in ent.preferensi:
            if p not in state["cooking_prefs"]:
                state["cooking_prefs"].append(p)

        if is_new_topic and intent in SEARCH_INTENTS:
            state["last_entities"] = {}
            state["generated_recipes"] = []

        # Flag ini menggambarkan sumber jawaban (Gemini atau bukan), bukan apakah Gemini dipakai untuk NLU.
        used_gemini = False
        picks: list[dict] = []
        reply: str
        ctx = ""
        mode, filt = "canned", {}
        answer_by = "baku"
        fallback_reason: str | None = None
        generated_recipes: list[dict] = []

        # Opsional (RECIPEMATE_GENERATE_PANTRY_RECIPES=true): resep disusun Gemini dari bahan yang dikonfirmasi pengguna.
        pantry_request = self.generate_pantry_recipes and intent in SEARCH_INTENTS and (
            (bool(ent.bahan) and bool(PANTRY_REQUEST_PATTERN.search(original.lower())))
            or (bool(state.get("generated_recipes")) and not is_new_topic)
        )
        if pantry_request and self.gemini.enabled:
            avoid_names = []
            if re.search(r"\b(lain|lagi|alternatif|mirip|serupa|sejenis|berbeda)\b", original.lower()):
                avoid_names = [recipe.get("name", "") for recipe in state.get("generated_recipes", [])]
            state["generated_recipes"] = []
            pantry = list(dict.fromkeys(state["pantry_ingredients"]))
            active_forbidden = all_active_forbidden(state, ent.bahan_dikecualikan)
            active_diets = list(dict.fromkeys(list(state["diet_profile"]) + list(ent.diet)))
            generated = self.gemini.generate_recipes(
                original,
                history,
                pantry,
                active_forbidden,
                active_diets,
                list(dict.fromkeys(state["cooking_prefs"] + ent.preferensi)),
                avoid_names,
            )
            if generated:
                safe_recipes = [
                    recipe for recipe in generated.recipes
                    if self._generated_recipe_allowed(recipe, active_forbidden, active_diets)
                ]
                if avoid_names:
                    prior = {name.lower().strip() for name in avoid_names}
                    safe_recipes = [recipe for recipe in safe_recipes if recipe.name.lower().strip() not in prior]
                pantry_norm = {self.rec.normalize(item) or item.lower().strip() for item in pantry}
                for recipe in safe_recipes:
                    recipe_data = recipe.model_dump()
                    for ingredient in recipe_data["ingredients"]:
                        normalized = self.rec.normalize(ingredient["name"]) or ingredient["name"].lower().strip()
                        ingredient["available"] = normalized in pantry_norm
                    generated_recipes.append(recipe_data)
                generated_recipes.sort(
                    key=lambda recipe: (
                        -sum(ingredient["available"] for ingredient in recipe["ingredients"]),
                        sum(not ingredient["available"] for ingredient in recipe["ingredients"]),
                    )
                )
            if generated_recipes:
                state["generated_recipes"] = generated_recipes
                used_gemini = True
                answer_by = "gemini"
                mode = "generated"
                reply = "Gemini menyusun rekomendasi ini dari bahan yang kamu konfirmasi punya:\n\n" + "\n\n".join(
                    f"**{recipe['name']}** — {recipe['description']} (±{recipe['time_minutes']} menit)"
                    for recipe in generated_recipes
                )
            elif self.require_online:
                raise OnlineGeminiUnavailable(
                    self.gemini.last_error_reason
                    or "Gemini tidak menghasilkan resep yang lolos pemeriksaan alergi dan diet. Coba ubah bahan atau batasannya."
                )

        generated_context = self._generated_recipe_context(state, u)
        if generated_recipes:
            pass
        elif generated_context and intent in DETAIL_INTENTS | {"modifikasi_resep", "cari_pengganti_bahan"}:
            ctx = (
                "KONTEKS RESEP YANG DIHASILKAN GEMINI PADA GILIRAN SEBELUMNYA:\n"
                + generated_context
                + "\nIkuti bahan/urutan resep tersebut. Hormati alergi dan diet di memori. Jangan mengklaim resep ini berasal dari database."
            )
            reply = self.gemini.answer(original, history, ctx, self._state_summary(state)) or ""
            if reply:
                used_gemini = True
                answer_by = "gemini"
            elif self.require_online:
                raise OnlineGeminiUnavailable(
                    self.gemini.last_error_reason or "Gemini gagal menjawab pertanyaan lanjutan."
                )
            else:
                reply = self._fallback_reply(intent, self.retriever.detail(message, ent, state, intent), ent, rng, message)
                answer_by = "templat"
                fallback_reason = self.gemini.last_error_reason
        elif intent in CANNED:
            reply, g_ans, answer_by = self._canned_or_gemini(intent, original, history, state, rng)
            used_gemini = g_ans
            if not g_ans:
                self._raise_if_online_required()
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
                explicit_fk = state.get("explicit_focus_key")
                # Cegah duplikasi kartu resep saat pengguna sedang fokus membahas satu resep dari halaman detail
                # atau saat menanyakan modifikasi lanjutan dari resep yang sudah pernah ditampilkan.
                if r.mode in {"detail", "modify"} and r.focus_key is not None:
                    if explicit_fk is not None and int(r.focus_key) == int(explicit_fk):
                        picks = []
                    elif r.mode == "modify" and int(r.focus_key) in (state.get("shown_keys") or []):
                        picks = []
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
                used_gemini = g_ans
                if not g_ans:
                    self._raise_if_online_required()
                    fallback_reason = self.gemini.last_error_reason
            else:
                offer, offer_kind = self._offer(intent, r, picks)
                # Saat sedang membahas satu resep fokus, jangan mendorong tawaran pencarian resep baru pada pertanyaan substitusi
                if state.get("explicit_focus_key") is not None and offer_kind == "sub":
                    offer, offer_kind = None, None
                state["pending"] = offer
                ctx_g = r.context + (f"\nTAWARAN PENUTUP: {OFFER_TEXT[offer_kind]}" if offer_kind else "")
                gem_reply = self.gemini.answer(original, history, ctx_g, self._state_summary(state)) if self.gemini.enabled else None
                used_gemini = bool(gem_reply)
                if gem_reply:
                    answer_by = "gemini"
                    reply = gem_reply
                    fallback_reason = None
                else:
                    self._raise_if_online_required()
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
                    card_info = self.store.card(int(r.focus_key))
                    state["last_names"][str(r.focus_key)] = card_info["name"] if card_info else ""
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

        q_rep = quick_replies(intent, mode, picks, filt, focused_recipe=state.get("explicit_focus_key") is not None)
        ent_dict = ent.model_dump()
        meta = {
            "used_gemini": used_gemini,
            "answer_by": answer_by,
            "fallback_reason": fallback_reason,
            "quick_replies": q_rep,
            "generated_recipes": generated_recipes,
        }
        self.memory.add(sid, "user", original, intent, meta=user_meta)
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
            "generated_recipes": generated_recipes,
            "intent_score": round(pred["score"], 3),
        }

    def regenerate(self, session_id: str) -> dict | None:
        last_msg = self.memory.pop_last_turn_for_regen(session_id)
        if not last_msg:
            return None
        return self.handle(last_msg, session_id=session_id)
