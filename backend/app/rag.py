"""Tahap 6 (ditingkatkan): retrieval dari database resep, resolusi konteks, modifikasi resep, & pengetahuan kuliner."""
from __future__ import annotations
import json
import random
import re
from dataclasses import dataclass, field
import pandas as pd
from .culinary_knowledge import format_knowledge_context, lookup_knowledge
from .dietary import (
    all_active_forbidden,
    audit_recipe_dietary,
    canonicalize_restriction_term,
    get_active_restrictions,
    inspect_dish_content,
    validate_picks_final,
)
from .prefs import PrefFilter
from .recipes import RecipeStore
from .recommender import Recommender
from .schemas import EntityExtraction

SEARCH_INTENTS = {"cari_resep", "cari_resep_negara", "cari_resep_tanpa_bahan", "rekomendasi_resep"}
DETAIL_INTENTS = {"tanya_bahan", "tanya_cara_masak", "tanya_takaran"}
MORE_WORDS = re.compile(r"\b(lain|lagi|selain|berbeda|variasi|yang lain|lainnya|different|another|more)\b")
SIMILAR_WORDS = re.compile(r"\b(mirip|serupa|sejenis|kayak gini|seperti ini|similar)\b")
FEWER_WORDS = re.compile(r"\b(lebih sedikit|sedikit bahan|paling sedikit|bahan minimal|simpel|fewer ingredients)\b")
ADD_ING_CUE = re.compile(
    r"\b(?:tambah|tambahkan|tambahin|masukkan|masukin|campur|campurkan|gabung|gabungkan|plus|"
    r"ada\s+juga|punya\s+juga|sama\s+ada|pakai\s+juga|ke\s+bahan|bahan\s+(?:yang\s+)?tadi|bahan\s+sebelumnya)\b",
    re.IGNORECASE,
)
REPLACE_ING_CUE = re.compile(
    r"\b(?:ganti\s+bahan|ubah\s+bahan|reset\s+bahan|lupakan\s+bahan|bahan\s+baru|"
    r"sekarang\s+(?:cuma|hanya)\s+punya|(?:cuma|hanya)\s+punya\s+bahan\s+baru)\b",
    re.IGNORECASE,
)

EXTRA_CURATED_SUBS: dict[str, list[dict[str, str]]] = {
    "krim kental": [
        {"pengganti": "susu + mentega", "catatan": "campur 3/4 bagian susu cair + 1/4 bagian mentega leleh untuk saus/sup (bukan untuk dikocok)"},
        {"pengganti": "santan kental", "catatan": "alternatif bebas susu sapi yang gurih untuk kari, sup, atau saus"},
        {"pengganti": "susu evaporasi", "catatan": "lebih ringan lemaknya namun tetap creamy untuk masakan"},
    ],
    "baking powder": [
        {"pengganti": "soda kue + air lemon", "catatan": "1/4 sdt soda kue + 1/2 sdt air lemon atau cuka untuk setiap 1 sdt baking powder"},
    ],
    "soda kue": [
        {"pengganti": "baking powder", "catatan": "gunakan sekitar 3x lipat takaran soda kue; rasa sedikit berbeda"},
    ],
    "kaldu sapi": [
        {"pengganti": "kaldu ayam", "catatan": "rasa lebih ringan"},
        {"pengganti": "kaldu jamur", "catatan": "cocok untuk versi vegetarian dengan rasa gurih umami"},
    ],
    "saus tiram": [
        {"pengganti": "kecap asin + sedikit gula", "catatan": "atau gunakan saus tiram jamur untuk versi vegetarian"},
    ],
    "daging ayam": [
        {"pengganti": "tahu", "catatan": "untuk opsi nabati/vegetarian, tekan dulu airnya lalu tumis/panggang agar bertekstur"},
        {"pengganti": "tempe", "catatan": "sumber protein nabati yang padat dan menyerap bumbu dengan baik"},
    ],
}


@dataclass
class Retrieval:
    mode: str  # search | detail | substitute | modify | culinary | none
    picks: list[dict] = field(default_factory=list)
    context: str = ""
    focus_key: int | None = None
    filters: dict = field(default_factory=dict)
    note: str = ""


class Retriever:
    def __init__(self, rec: Recommender, store: RecipeStore, data_dir):
        self.rec, self.store = rec, store
        self.prefs = PrefFilter(rec)
        norm = pd.read_csv(data_dir / "ingredient_normalization.csv", encoding="utf-8-sig")
        self.subcat = dict(zip(norm.ingredient_name, norm.subcategory_code))
        self.subcat_name = dict(zip(norm.subcategory_code, norm.subcategory_name))
        self.by_sub: dict[str, list[str]] = {}
        nrec = dict(zip(rec.vocab.ingredient, rec.vocab.n_recipes))
        for name, sc in self.subcat.items():
            if name in nrec:
                self.by_sub.setdefault(sc, []).append(name)
        for sc in self.by_sub:
            self.by_sub[sc].sort(key=lambda x: -nrec[x])
        self.curated = {
            k: v
            for k, v in json.load(open(data_dir / "substitusi_umum.json", encoding="utf-8")).items()
            if not k.startswith("_")
        }
        for k, items in EXTRA_CURATED_SUBS.items():
            self.curated.setdefault(k, items)
        self.alt = []
        for r in rec.recipes.itertuples():
            if isinstance(r.alternative_groups, str):
                for g in r.alternative_groups.split("|"):
                    self.alt.append(g.strip().lower())

    # -------------------------------------------------------------- filter gabungan dengan memori
    KEYS = ("bahan", "negara", "diet", "excluded", "prefs")

    def merge_filters(
        self,
        ent: EntityExtraction,
        state: dict,
        text: str,
        is_new_topic: bool = False,
    ) -> dict:
        prev = {} if is_new_topic else (state.get("last_entities", {}) or {})
        f = {
            "bahan": [b.nama for b in ent.bahan],
            "negara": list(ent.negara),
            "diet": list(ent.diet),
            "excluded": list(ent.bahan_dikecualikan),
            "prefs": list(ent.preferensi),
        }
        low = text.lower().strip()
        is_add_ing = bool(ADD_ING_CUE.search(low)) and bool(f["bahan"]) and not REPLACE_ING_CUE.search(low)
        is_replace_ing = bool(REPLACE_ING_CUE.search(low))
        is_refine_cue = bool(
            MORE_WORDS.search(low)
            or SIMILAR_WORDS.search(low)
            or FEWER_WORDS.search(low)
            or is_add_ing
            or re.match(r"^(yang|yg|tapi|dan|terus|trus|ganti|jadi|kalau|kalo|lebih|coba yang|gimana kalau|bagaimana kalau)\b", low)
            or re.search(r"\b(lagi|juga|saja|aja|lebih|sekarang)\b", low)
            or len(low.split()) <= 4
        )
        refinement = (
            not is_new_topic
            and not is_replace_ing
            and not ent.nama_resep
            and not f["negara"]
            and (not f["bahan"] or is_add_ing or bool(re.search(r"\b(tambah|tambahkan|sama|juga|pakai juga)\b", low)))
            and (f["diet"] or f["excluded"] or f["prefs"] or MORE_WORDS.search(low) or SIMILAR_WORDS.search(low) or FEWER_WORDS.search(low) or f["bahan"])
            and is_refine_cue
        )
        if is_add_ing and not is_new_topic:
            prev_bahan = list(prev.get("bahan", [])) or list(state.get("pantry_ingredients", []))
            f["bahan"] = list(dict.fromkeys(prev_bahan + f["bahan"]))
            # Jika bahan yang ditambahkan sebelumnya sempat dikecualikan karena belum punya, hapus dari excluded lokal
            f["excluded"] = [x for x in f["excluded"] if x not in f["bahan"]]
            for k in ("negara", "diet", "prefs"):
                f[k] = list(dict.fromkeys(f[k] + prev.get(k, [])))
            f["carried"] = True
        elif refinement and prev:
            for k in self.KEYS:
                if k == "excluded":
                    f[k] = list(dict.fromkeys(f[k] + [x for x in prev.get(k, []) if x not in f["bahan"]]))
                else:
                    f[k] = list(dict.fromkeys(f[k] + prev.get(k, [])))
            if "pedas" in f["prefs"] and "tidak_pedas" in f["prefs"]:
                f["prefs"].remove("pedas" if "tidak_pedas" in ent.preferensi else "tidak_pedas")
            f["carried"] = True

        # Selalu bawa seluruh pantangan persisten (alergi, pantangan wajib, tidak disukai) & diet sesi
        for a in all_active_forbidden(state):
            if a not in f["excluded"] and a not in f["bahan"]:
                f["excluded"].append(a)
        for d in state.get("diet_profile", []):
            if d not in f["diet"]:
                f["diet"].append(d)
        return f

    # -------------------------------------------------------------- pencarian resep
    def search(
        self,
        text: str,
        ent: EntityExtraction,
        state: dict,
        k: int,
        rng: random.Random,
        allow_random: bool = False,
        is_new_topic: bool = False,
        want_similar: bool = False,
        want_fewer: bool = False,
    ) -> Retrieval:
        f = self.merge_filters(ent, state, text, is_new_topic=is_new_topic)
        low = text.lower()
        more = bool(MORE_WORDS.search(low))
        similar = want_similar or bool(SIMILAR_WORDS.search(low))
        fewer = want_fewer or bool(FEWER_WORDS.search(low))
        exclude = set(state.get("shown_keys", [])) if (more or similar) else set()
        countries, diets, prefs = f["negara"] or None, f["diet"] or None, f["prefs"]
        avoid_n = list(
            dict.fromkeys(
                canonicalize_restriction_term(a, self.rec) or (a if a in self.rec.DAIRY_TERMS else (self.rec.normalize(a) or a))
                for a in f["excluded"]
                if a
            )
        )
        has_filter = any(f[x] for x in self.KEYS)
        has_restrictions = bool(avoid_n or diets)

        def allowed(key: int, excl: set[int]) -> bool:
            row = self.rec.recipes.loc[key]
            if key in excl:
                return False
            if countries and row.country not in countries and row.region not in countries:
                return False
            if prefs and not self.prefs.ok(key, prefs):
                return False
            if has_restrictions:
                audit = audit_recipe_dietary(self.rec, self.store, key, avoid_n, diets or [])
                if not audit.allowed:
                    return False
            return True

        results: list[dict] = []
        mode_note = ""
        blocked_dish_query: str | None = None
        blocked_dish_rejected = 0

        # 0) resep mirip dengan resep aktif
        if similar and state.get("current_key") is not None and not ent.nama_resep:
            cur_id = int(state["current_key"])
            cand = self.rec.similar_recipes(
                cur_id,
                avoid=avoid_n,
                countries=countries,
                diets=diets,
                top_k=100 if (prefs or has_restrictions) else k,
                exclude=exclude,
            )
            cand = [c for c in cand if allowed(c["recipe_key"], exclude)]
            if not cand and prefs and not ent.preferensi:
                cand = self.rec.similar_recipes(
                    cur_id,
                    avoid=avoid_n,
                    countries=countries,
                    diets=diets,
                    top_k=100 if has_restrictions else k,
                    exclude=exclude,
                )
                cand = [
                    c for c in cand
                    if (not has_restrictions or audit_recipe_dietary(self.rec, self.store, c["recipe_key"], avoid_n, diets or []).allowed)
                ]
            if not cand and exclude:
                cand = self.rec.similar_recipes(
                    cur_id,
                    avoid=avoid_n,
                    countries=countries,
                    diets=diets,
                    top_k=100 if has_restrictions else k,
                    exclude={cur_id},
                )
                cand = [
                    c for c in cand
                    if (not has_restrictions or audit_recipe_dietary(self.rec, self.store, c["recipe_key"], avoid_n, diets or []).allowed)
                ]
            results = cand[:k]
            if results:
                cur_name = self.store.card(cur_id)["name"]
                mode_note = f"resep mirip dengan {cur_name}"

        # 1) nama masakan
        q = ent.nama_resep
        if q is None and not has_filter and not similar and re.search(r"\b(resep|cara (?:membuat|bikin|masak))\b", low):
            hits = self.rec.find_by_name(text, top_k=3)
            if hits and hits[0][1] >= 0.9:
                q = text
        if not results and q:
            raw_hits = self.rec.find_by_name(q, top_k=25, countries=countries)
            strong_hits = [(key, sc) for key, sc in raw_hits if sc >= 0.45]
            hits = [(key, sc) for key, sc in strong_hits if allowed(key, exclude)]
            results = [{"recipe_key": key, "skor": None, "bahan_cocok": [], "kurang_utama": []} for key, sc in hits[:k]]
            mode_note = "pencarian nama masakan"
            if not results and strong_hits and has_restrictions:
                blocked_dish_query = q
                blocked_dish_rejected = len(strong_hits)

        # 2) bahan yang dimiliki pengguna (lewati jika permintaan nama masakan khusus seluruhnya ditolak pantangan)
        if not results and not blocked_dish_query and f["bahan"]:
            pool_k = 200 if (prefs or fewer or has_restrictions) else k
            cand = self.rec.recommend(
                f["bahan"],
                avoid=avoid_n,
                countries=countries,
                diets=diets,
                top_k=pool_k,
                exclude=exclude,
                diversify=not (prefs or fewer or has_restrictions),
            )
            cand = [c for c in cand if allowed(c["recipe_key"], exclude)]
            if fewer:
                cand.sort(key=lambda c: (self.prefs.info[c["recipe_key"]]["size"], -c["skor"]))
            results = cand[:k]
            if not results and exclude:
                # bila semua sudah pernah ditampilkan, longgarkan exclude ke hanya daftar terakhir agar tidak buntu (pantangan TETAP ketat!)
                last_only = set(state.get("last_keys", []))
                cand = self.rec.recommend(
                    f["bahan"], avoid=avoid_n, countries=countries, diets=diets, top_k=pool_k, exclude=last_only
                )
                cand = [c for c in cand if allowed(c["recipe_key"], last_only)]
                results = cand[:k]
                if results:
                    mode_note = "kecocokan bahan (mengulang variasi terdekat karena semua pilihan lain sudah ditampilkan)"
            if not mode_note:
                mode_note = "kecocokan bahan + TF-IDF cosine" + (f" + preferensi {', '.join(prefs)}" if prefs else "")

        # 3) hanya filter (negara / diet / preferensi / pantangan) atau permintaan acak / lebih sedikit bahan
        elif not results and not blocked_dish_query and (has_filter or allow_random or more or fewer):
            keys = [int(x) for x in self.rec.keys if allowed(int(x), exclude) and not self.prefs.info[int(x)]["condiment"]]
            if not keys and exclude:
                last_only = set(state.get("last_keys", []))
                keys = [int(x) for x in self.rec.keys if allowed(int(x), last_only) and not self.prefs.info[int(x)]["condiment"]]
            rng.shuffle(keys)
            if fewer:
                keys.sort(key=lambda x: self.prefs.info[x]["size"])
                keys = keys[:30]
            elif "pedas" in prefs:
                keys.sort(key=lambda x: -self.prefs.info[x]["chili_n"])
                keys = keys[:30]
                rng.shuffle(keys)
            elif set(prefs) & {"mudah", "cepat"}:
                keys.sort(key=lambda x: self.prefs.info[x]["size"])
                keys = keys[:40]
                rng.shuffle(keys)
            results = [{"recipe_key": x, "skor": None, "bahan_cocok": [], "kurang_utama": []} for x in keys[:k]]
            mode_note = "filter " + ", ".join(x for x in (f["negara"] + f["diet"] + prefs) if x) if has_filter else "rekomendasi acak"

        if not results:
            if blocked_dish_query:
                f["blocked_dish"] = blocked_dish_query
                f["rejected_count"] = blocked_dish_rejected
                ctx_empty = (
                    f"TIDAK ADA RESEP YANG LOLOS VALIDASI PANTANGAN untuk '{blocked_dish_query}'. "
                    f"Sebanyak {blocked_dish_rejected} variasi resep di database mengandung bahan yang dilarang "
                    f"(pantangan={avoid_n or '-'}, diet={diets or '-'}). "
                    "JANGAN memaksakan rekomendasi lain yang melanggar pantangan."
                )
            else:
                ctx_empty = (
                    "TIDAK ADA RESEP YANG COCOK dan lolos validasi pantangan dengan kriteria tersebut di database "
                    f"(pantangan={avoid_n or '-'}, diet={diets or '-'}). Jangan menghilangkan pantangan pengguna."
                )
            return Retrieval("search", [], ctx_empty, None, f, mode_note)

        # Validasi akhir wajib sebelum membentuk kartu & konteks RAG
        raw_cards = []
        for r in results:
            key = r["recipe_key"]
            raw_cards.append(
                self.store.card(
                    key,
                    {
                        "matched": r.get("bahan_cocok", [])[:6],
                        "missing_main": r.get("kurang_utama", [])[:5],
                        "optional_ingredients": r.get("opsional", [])[:4],
                        "score": None if r.get("skor") is None else round(float(r["skor"]), 3),
                    },
                )
            )
        picks, rejected_final = validate_picks_final(raw_cards, self.rec, self.store, avoid_n, diets or [])
        if not picks:
            f["rejected_count"] = len(rejected_final)
            return Retrieval(
                "search",
                [],
                "TIDAK ADA RESEP YANG LOLOS VALIDASI AKHIR PANTANGAN. Jelaskan jujur kepada pengguna tanpa memaksakan rekomendasi.",
                None,
                f,
                mode_note,
            )

        res_by_id = {r["recipe_key"]: r for r in results}
        blocks = []
        for i, card in enumerate(picks, 1):
            key = card["id"]
            r = res_by_id[key]
            row = self.rec.recipes.loc[key]
            blk = [
                f"[{i}] {card['name']} (asal: {row.country}, {card['n_ingredients']} bahan, {card['n_steps']} langkah)",
                f"    bahan utama: {row.main_ingredients}",
            ]
            if str(row.additional_ingredients) != "nan":
                blk.append(f"    bahan tambahan: {row.additional_ingredients}")
            if r.get("bahan_cocok"):
                blk.append(f"    bahan pengguna yang cocok: {', '.join(r['bahan_cocok'][:6])}")
            if r.get("kurang_utama"):
                blk.append(f"    bahan utama yang belum dimiliki: {', '.join(r['kurang_utama'][:5])}")
            if r.get("opsional"):
                blk.append(f"    bahan opsional/hiasan: {', '.join(r['opsional'][:4])}")
            if r.get("skor") is not None:
                blk.append(f"    skor kecocokan: {r['skor']:.2f} dari 1.00")
            if card.get("dietary_status"):
                st_lbl = "TERVERIFIKASI (seluruh bahan lolos pemeriksaan)" if card["dietary_status"] == "terverifikasi" else "BELUM TERVERIFIKASI (ada bahan olahan/saus yang perlu dicek labelnya)"
                blk.append(f"    validasi pantangan ({card.get('checked_ingredients', 0)} baris bahan diperiksa): {st_lbl}")
                for note in card.get("dietary_notes") or []:
                    blk.append(f"    catatan validasi: {note}")
            blocks.append("\n".join(blk))
        head = (
            f"KONTEKS RESEP DATABASE:\n"
            f"Kriteria pencarian: bahan={f['bahan'] or '-'}, negara={f['negara'] or '-'}, diet={f['diet'] or '-'}, "
            f"dihindari={avoid_n or '-'}, preferensi={prefs or '-'}. Metode: {mode_note}."
        )
        if has_restrictions:
            head += (
                "\nVALIDASI PANTANGAN WAJIB: Seluruh resep di bawah sudah melewati pemeriksaan bahan utama, tambahan, bumbu/saus, kaldu/olahan, dan opsional. "
                "Untuk resep berstatus BELUM TERVERIFIKASI, JANGAN menyatakan resep pasti 100% aman; sebutkan bahan olahan/saus yang perlu dicek komposisinya."
            )
        if prefs:
            head += "\nCATATAN: data resep tidak memuat tingkat kepedasan atau waktu masak resmi. 'pedas' diperkirakan dari bahan cabai/sambal, 'mudah' dan 'cepat' dari jumlah bahan dan langkah yang sedikit."
        return Retrieval("search", picks, head + "\n" + "\n".join(blocks), picks[0]["id"], f, mode_note)

    # -------------------------------------------------------------- detail resep (bahan / langkah / takaran)
    def resolve_target(self, text: str, ent: EntityExtraction, state: dict) -> int | None:
        last = state.get("last_keys", [])
        if ent.referensi == "resep_ke_n" and ent.nomor_resep and 1 <= ent.nomor_resep <= len(last):
            return int(last[ent.nomor_resep - 1])
        if re.search(r"\b(yang terakhir|resep terakhir)\b", text.lower()) and last:
            return int(last[-1])
        if ent.nama_resep:
            q_low = ent.nama_resep.lower()
            for k in last:
                nm = self.store.card(int(k))["name"].lower()
                if q_low in nm or nm in q_low:
                    return int(k)
            hits = self.rec.find_by_name(ent.nama_resep, top_k=1)
            if hits and hits[0][1] >= 0.45:
                return int(hits[0][0])
        if state.get("current_key") is not None:
            return int(state["current_key"])
        if last:
            return int(last[0])
        hits = self.rec.find_by_name(text, top_k=1)
        return int(hits[0][0]) if hits and hits[0][1] >= 0.9 else None

    def detail(self, text: str, ent: EntityExtraction, state: dict, intent: str) -> Retrieval:
        key = self.resolve_target(text, ent, state)
        if key is None:
            return Retrieval(
                "none",
                [],
                "TIDAK ADA RESEP YANG SEDANG DIBAHAS. Minta pengguna menyebut nama resep atau meminta rekomendasi dulu.",
                None,
                {},
            )
        ctx = "KONTEKS RESEP DATABASE:\n" + self.store.context_text(key)
        wanted = [b.nama for b in ent.bahan]
        if intent == "tanya_takaran":
            if wanted:
                lines = [
                    i["text"]
                    for i in self.store.ingredient_lines(key)
                    if any(w in i["ingredient"] or i["ingredient"] in w for w in wanted)
                ]
                ctx += f"\nBAHAN YANG DITANYAKAN: {', '.join(wanted)} -> baris cocok: {lines or 'tidak ditemukan di resep ini'}"
            else:
                ctx += "\nPENGGUNA MENANYAKAN TAKARAN SECARA UMUM dari resep di atas."
        return Retrieval("detail", [self.store.card(key)], ctx, key, {"wanted": wanted})

    # -------------------------------------------------------------- pengganti bahan
    def substitutes(self, ing: str, limit: int = 6) -> list[tuple[str, str]]:
        r = self.rec
        out: list[tuple[str, str]] = []
        seen = {ing}

        def add(n, why):
            if n and n not in seen and n in r.vocab_set and n not in r.pantry:
                seen.add(n)
                out.append((n, why))

        par = r.parent.get(ing)
        if par:
            add(par, f"bentuk dasar dari {ing}")
            for c, p in r.parent.items():
                if p == par:
                    add(c, f"masih satu keluarga ({par})")
        for c, p in r.parent.items():
            if p == ing:
                add(c, f"varian dari {ing}")
        for g in self.alt:
            if re.search(rf"\b{re.escape(ing)}\b", g):
                for part in re.split(r"\s+atau\s+", g):
                    n = r.normalize(part.strip())
                    if n and r.category.get(n) == r.category.get(ing):
                        add(n, "disebut sebagai alternatif di resep lain")
        sc = self.subcat.get(ing)
        if sc:
            for c in self.by_sub.get(sc, [])[:40]:
                if len(out) >= limit + 4:
                    break
                add(c, f"satu golongan: {self.subcat_name.get(sc, sc).lower()}")
        return out[:limit]

    def _positions(self, low: str, names: list[str]) -> list[tuple[int, str]]:
        from .recommender import ALIASES

        out = []
        for n in names:
            pos = [low.find(x) for x in [n] + [a for a, v in ALIASES.items() if v == n] if low.find(x) >= 0]
            out.append((min(pos) if pos else 10**6, n))
        return sorted(out)

    def check_pair(self, src: str, rep: str) -> tuple[str, str]:
        """Apakah `rep` bisa menggantikan `src`? Kembalikan (verdict, bukti)."""
        r = self.rec
        if r.credit(rep, src).credit > 0:
            return "bisa", f"{rep} masih satu keluarga dengan {src} di data bahan (varian atau satu induk)."
        subs = self.substitutes(src, 60)
        if rep in [x for x, _ in subs]:
            why = dict(subs)[rep]
            return "bisa", f"{rep} tercatat sebagai pengganti {src} di data ({why})."
        for item in self.curated.get(src, []):
            if r.normalize(item["pengganti"]) == rep or item["pengganti"] == rep:
                return "bisa", f"Pengetahuan memasak umum (bukan dari dataset): {rep} dapat menggantikan {src}, {item['catatan']}."
        return "belum_ada_data", f"Tidak ada bukti di data maupun daftar pengganti umum bahwa {rep} bisa menggantikan {src}."

    def _active_recipe_ing_note(self, state: dict, targets: list[str]) -> tuple[int | None, str]:
        cur = state.get("current_key")
        if cur is None:
            return None, ""
        key = int(cur)
        d = self.store.detail(key)
        if not d:
            return None, ""
        lines = d["ingredients"]
        matches = []
        for t in targets:
            tn = self.rec.normalize(t) or t
            hit_lines = [i["text"] for i in lines if tn in i["ingredient"] or i["ingredient"] in tn or t in i["text"].lower()]
            if hit_lines:
                matches.append(f"- {t}: terpakai di resep **{d['name']}** ({'; '.join(hit_lines)})")
            else:
                matches.append(f"- {t}: tidak tercantum eksplisit di daftar bahan **{d['name']}** (namun tetap kuberikan opsi penggantinya untuk kebutuhan memasakmu)")
        note = (
            f"KONTEKS RESEP AKTIF: {d['name']} (asal: {d['country']})\n"
            + "Status bahan di resep ini:\n"
            + "\n".join(matches)
            + "\nDaftar bahan resep ini: "
            + ", ".join(i["text"] for i in lines[:14])
        )
        return key, note

    def substitute(
        self,
        text: str,
        ent: EntityExtraction,
        state: dict,
        sub_target: str | None = None,
        sub_candidate: str | None = None,
    ) -> Retrieval:
        low = text.lower()
        names = [b.nama for b in ent.bahan]
        if sub_target:
            tn = self.rec.normalize(sub_target) or sub_target.strip().lower()
            if tn and tn not in names:
                names.insert(0, tn)
        if sub_candidate:
            cn = self.rec.normalize(sub_candidate) or sub_candidate.strip().lower()
            if cn and cn not in names:
                names.append(cn)

        # pola "kalau X diganti Y bisa?"
        if len(names) >= 2 and (
            sub_candidate or re.search(r"\b(diganti|digantikan|ditukar|ganti|pakai|pake)\b", low)
        ):
            if sub_target and sub_candidate:
                src = self.rec.normalize(sub_target) or sub_target.strip().lower()
                rep = self.rec.normalize(sub_candidate) or sub_candidate.strip().lower()
            else:
                (_, src), (_, rep) = self._positions(low, names)[:2]
            verdict, bukti = self.check_pair(src, rep)
            others = self.substitutes(src, 5)
            cur_key, recipe_note = self._active_recipe_ing_note(state, [src])
            ctx = (
                f"PERTANYAAN: apakah {src} bisa diganti {rep}?\nVERDICT: {verdict}\nBUKTI: {bukti}\n"
                + (
                    f"Pengganti lain untuk {src} yang tercatat:\n" + "\n".join(f"- {n} ({w})" for n, w in others)
                    if others
                    else ""
                )
            )
            if recipe_note:
                ctx = recipe_note + "\n\n" + ctx
            return Retrieval(
                "substitute",
                [],
                ctx,
                cur_key,
                {
                    "targets": [src],
                    "replacement": rep,
                    "verdict": verdict,
                    "bukti": bukti,
                    "recipe_name": self.store.card(cur_key)["name"] if cur_key is not None else None,
                    "offer_ing": rep if verdict == "bisa" else (others[0][0] if others else None),
                },
            )

        targets = names + [e for e in ent.bahan_dikecualikan if e not in names]
        if not targets and state.get("last_entities", {}).get("bahan"):
            targets = state["last_entities"]["bahan"][:1]
        if not targets:
            return Retrieval(
                "none",
                [],
                "BAHAN YANG INGIN DIGANTI TIDAK DISEBUT. Tanyakan bahan apa yang ingin diganti.",
                None,
                {},
            )

        cur_key, recipe_note = self._active_recipe_ing_note(state, targets[:2])
        blocks, first = [], None
        if recipe_note:
            blocks.append(recipe_note)
        for t in targets[:2]:
            n = self.rec.normalize(t) or t
            sub = self.substitutes(n)
            extra = [
                (it["pengganti"], f"umum: {it['catatan']}")
                for it in self.curated.get(n, [])
                if it["pengganti"] not in [x for x, _ in sub]
            ]
            sub = (sub + extra)[:7]
            if sub:
                first = first or sub[0][0]
                blocks.append(f"Pengganti untuk '{n}':\n" + "\n".join(f"- {s} ({why})" for s, why in sub))
            else:
                blocks.append(f"Tidak ada kandidat pengganti untuk '{n}' di database.")
        if any("umum:" in b for b in blocks):
            blocks.append("Catatan: item bertanda 'umum' berasal dari pengetahuan memasak umum, bukan dari dataset resep.")
        return Retrieval(
            "substitute",
            [],
            "\n\n".join(blocks),
            cur_key,
            {
                "targets": targets,
                "offer_ing": first,
                "recipe_name": self.store.card(cur_key)["name"] if cur_key is not None else None,
            },
        )

    # -------------------------------------------------------------- modifikasi resep aktif
    def modify(
        self,
        text: str,
        ent: EntityExtraction,
        state: dict,
        mod_desc: str | None = None,
        servings_target: int | None = None,
    ) -> Retrieval:
        key = self.resolve_target(text, ent, state)
        knowledge = lookup_knowledge(text)
        k_ctx = format_knowledge_context(knowledge)
        if key is None:
            if k_ctx:
                return Retrieval("culinary", [], k_ctx, None, {"knowledge": knowledge})
            return Retrieval(
                "none",
                [],
                "TIDAK ADA RESEP AKTIF UNTUK DIMODIFIKASI. Minta pengguna memilih atau menyebut resep dulu.",
                None,
                {},
            )
        d = self.store.detail(key)
        ctx = "KONTEKS RESEP DATABASE YANG SEDANG DIMODIFIKASI:\n" + self.store.context_text(key)
        if mod_desc:
            ctx += f"\nPERMINTAAN MODIFIKASI PENGGUNA: {mod_desc}"
        if servings_target:
            ctx += (
                f"\nTARGET PORSI: {servings_target} porsi/orang. "
                "Catatan: dataset resep tidak selalu mencantumkan jumlah porsi awal secara eksplisit; "
                "berikan panduan penyesuaian takaran secara proporsional dan transparan."
            )
        if k_ctx:
            ctx += "\n\n" + k_ctx
        return Retrieval(
            "modify",
            [self.store.card(key)],
            ctx,
            key,
            {
                "mod_desc": mod_desc or text,
                "servings_target": servings_target,
                "recipe": d,
                "knowledge": knowledge,
                "excluded": [e for e in ent.bahan_dikecualikan],
                "prefs": list(ent.preferensi),
                "diet": list(ent.diet),
            },
        )

    # -------------------------------------------------------------- pengetahuan kuliner umum
    def culinary(self, text: str, ent: EntityExtraction, state: dict) -> Retrieval:
        knowledge = lookup_knowledge(text)
        parts: list[str] = []
        picks: list[dict] = []

        if knowledge:
            parts.append(format_knowledge_context(knowledge))

        # Cek apakah ada resep relevan di database (mis. pancake, nasi goreng, carbonara)
        query_name = ent.nama_resep or next((k.search_hint for k in knowledge if k.search_hint), None)
        if query_name:
            avoid_n = [a if a in self.rec.DAIRY_TERMS else (self.rec.normalize(a) or a) for a in state.get("allergies", [])]
            hits = [
                (k, sc)
                for k, sc in self.rec.find_by_name(query_name, top_k=6)
                if sc >= 0.55 and (not avoid_n or self.rec.avoid_ok(k, avoid_n))
            ][:2]
            if hits:
                picks = [self.store.card(k) for k, _ in hits]
                db_lines = []
                for idx, (k, _) in enumerate(hits, 1):
                    row = self.rec.recipes.loc[k]
                    db_lines.append(f"[{idx}] {picks[idx-1]['name']} ({row.country}) - bahan utama: {row.main_ingredients}")
                parts.append("RESEP TERKAIT DI DATABASE RECIPEMATE:\n" + "\n".join(db_lines))
            else:
                parts.append(f"CATATAN DATABASE: resep spesifik untuk '{query_name}' belum ditemukan di koleksi 1.000 resep database RecipeMate.")

        if state.get("current_key") is not None and not query_name:
            cur_card = self.store.card(int(state["current_key"]))
            parts.append(f"RESEP YANG SEDANG DIBAHAS SEBELUMNYA: {cur_card['name']} ({cur_card['country']})")

        if not parts:
            parts.append(
                "CATATAN: Pertanyaan kuliner ini tidak merujuk langsung ke satu resep tertentu di database. "
                "Jawab menggunakan pengetahuan kuliner umum yang akurat dan praktis, tanpa mengarang data database."
            )

        return Retrieval(
            "culinary",
            picks,
            "\n\n".join(parts),
            None,
            {"knowledge": knowledge, "query_name": query_name},
        )

    # -------------------------------------------------------------- pemeriksaan kandungan bahan masakan
    def check_content(self, text: str, cq: dict, state: dict) -> Retrieval:
        info = inspect_dish_content(
            self.rec,
            self.store,
            dish_query=cq.get("dish_query"),
            queried_terms=cq.get("queried_terms") or [],
            active_key=state.get("current_key"),
        )
        terms_str = ", ".join(info["queried_terms"])
        if not info["found"]:
            dish_lbl = info["dish_query"] or "masakan tersebut"
            ctx = (
                f"PERTANYAAN KANDUNGAN BAHAN: apakah '{dish_lbl}' mengandung {terms_str}?\n"
                f"STATUS DATABASE: Resep '{dish_lbl}' tidak ditemukan di koleksi 1.000 resep database RecipeMate.\n"
                "ATURAN WAJIB: Jawab langsung pertanyaan pengguna tanpa langsung merekomendasikan resep lain. "
                "Jelaskan bahwa komposisi masakan bisa berbeda tergantung resep dan penjualnya, dan karena daftar bahannya "
                "tidak tersedia di database, kandungannya belum dapat dipastikan tanpa memeriksa daftar bahan sebenarnya."
            )
            return Retrieval("content_check", [], ctx, None, {"inspection": info})

        lines = [f"PERTANYAAN KANDUNGAN BAHAN: apakah '{info['dish_query']}' mengandung {terms_str}?"]
        for item in info["inspections"]:
            status_txt = "MENGANDUNG" if item["contains"] else ("BELUM TERVERIFIKASI" if item["status"] == "belum_terverifikasi" else "TIDAK TERDETEKSI")
            lines.append(
                f"- Resep di database: {item['name']} ({item['country']}, {item['checked_count']} baris bahan diperiksa) -> {status_txt}"
            )
            if item["matched_ingredients"]:
                found_desc = "; ".join(f"{m['ingredient']} [{m['section']}]" for m in item["matched_ingredients"])
                lines.append(f"  bahan ditemukan: {found_desc}")
            if item["unverified_ingredients"]:
                unc_desc = "; ".join(f"{u['ingredient']} [{u['section']}]" for u in item["unverified_ingredients"])
                lines.append(f"  bahan olahan/saus belum terverifikasi: {unc_desc}")
            bd = item["breakdown"]
            lines.append(f"  bahan utama: {', '.join(bd['utama']) or '-'}")
            if bd["kaldu_olahan"]:
                lines.append(f"  kaldu & bahan olahan: {', '.join(bd['kaldu_olahan'])}")
            if bd["bumbu_saus"]:
                lines.append(f"  bumbu & saus: {', '.join(bd['bumbu_saus'])}")
        lines.append(
            "ATURAN WAJIB: Jawab langsung pertanyaan kandungan bahan berdasarkan data di atas, sebutkan bahwa variasi resep "
            "di luar database/penjual lain bisa berbeda, dan JANGAN langsung melompat memberi rekomendasi 3 resep yang tidak diminta."
        )
        focus_key = info["inspections"][0]["id"] if len(info["inspections"]) == 1 else None
        return Retrieval("content_check", [], "\n".join(lines), focus_key, {"inspection": info})

    # -------------------------------------------------------------- pengelolaan profil pantangan sesi
    def manage_restrictions(self, upd_result: dict, state: dict) -> Retrieval:
        profile = get_active_restrictions(state)
        lines = [f"PEMBARUAN PANTANGAN PENGGUNA (aksi: {upd_result.get('action')}):"]
        if upd_result.get("added"):
            lines.append(
                "- Ditambahkan: "
                + ", ".join(f"{a['term']} (kategori: {a['category']})" for a in upd_result["added"])
            )
        if upd_result.get("removed"):
            lines.append("- Dihapus: " + ", ".join(upd_result["removed"]))
        lines.append(
            f"- Profil pantangan aktif sekarang: alergi={profile['alergi'] or '-'}, "
            f"pantangan={profile['pantangan'] or '-'}, tidak_suka={profile['tidak_suka'] or '-'}, "
            f"diet={profile['diet'] or '-'}."
        )
        lines.append(
            "ATURAN WAJIB: Konfirmasi singkat bahwa pantangan telah diperbarui dan akan diterapkan otomatis pada seluruh rekomendasi berikutnya. "
            "Jangan langsung membuang rekomendasi acak jika pengguna belum meminta resep."
        )
        return Retrieval(
            "restriction",
            [],
            "\n".join(lines),
            None,
            {"update": upd_result, "profile": profile},
        )
