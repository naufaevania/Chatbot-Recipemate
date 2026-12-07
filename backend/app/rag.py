"""Tahap 6 (ditingkatkan): retrieval dari database resep, resolusi konteks, modifikasi resep, & pengetahuan kuliner."""
from __future__ import annotations
import json
import random
import re
from dataclasses import dataclass, field
import pandas as pd
from .culinary_knowledge import format_knowledge_context, lookup_knowledge
from .prefs import PrefFilter
from .recipes import RecipeStore
from .recommender import Recommender
from .schemas import EntityExtraction

SEARCH_INTENTS = {"cari_resep", "cari_resep_negara", "cari_resep_tanpa_bahan", "rekomendasi_resep"}
DETAIL_INTENTS = {"tanya_bahan", "tanya_cara_masak", "tanya_takaran"}
MORE_WORDS = re.compile(r"\b(lain|lagi|selain|berbeda|variasi|yang lain|lainnya|different|another|more)\b")
SIMILAR_WORDS = re.compile(r"\b(mirip|serupa|sejenis|kayak gini|seperti ini|similar)\b")
FEWER_WORDS = re.compile(r"\b(lebih sedikit|sedikit bahan|paling sedikit|bahan minimal|simpel|fewer ingredients)\b")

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
        is_refine_cue = bool(
            MORE_WORDS.search(low)
            or SIMILAR_WORDS.search(low)
            or FEWER_WORDS.search(low)
            or re.match(r"^(yang|yg|tapi|dan|terus|trus|ganti|jadi|kalau|kalo|lebih|coba yang|gimana kalau|bagaimana kalau)\b", low)
            or re.search(r"\b(lagi|juga|saja|aja|lebih|sekarang)\b", low)
            or len(low.split()) <= 4
        )
        refinement = (
            not is_new_topic
            and not ent.nama_resep
            and not f["negara"]
            and (not f["bahan"] or bool(re.search(r"\b(tambah|tambahkan|sama|juga|pakai juga)\b", low)))
            and (f["diet"] or f["excluded"] or f["prefs"] or MORE_WORDS.search(low) or SIMILAR_WORDS.search(low) or FEWER_WORDS.search(low) or f["bahan"])
            and is_refine_cue
        )
        if refinement and prev:
            for k in self.KEYS:
                f[k] = list(dict.fromkeys(f[k] + prev.get(k, [])))
            if "pedas" in f["prefs"] and "tidak_pedas" in f["prefs"]:
                f["prefs"].remove("pedas" if "tidak_pedas" in ent.preferensi else "tidak_pedas")
            f["carried"] = True

        # Selalu bawa alergi / diet persisten sesi bila tidak bertentangan dengan permintaan baru
        for a in state.get("allergies", []):
            if a not in f["excluded"] and a not in f["bahan"]:
                f["excluded"].append(a)
        if not f["diet"] and state.get("diet_profile") and not is_new_topic:
            for d in state["diet_profile"]:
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
        avoid_n = [a if a in self.rec.DAIRY_TERMS else (self.rec.normalize(a) or a) for a in f["excluded"]]
        has_filter = any(f[x] for x in self.KEYS)

        def allowed(key: int, excl: set[int]) -> bool:
            row = self.rec.recipes.loc[key]
            return (
                key not in excl
                and (not countries or row.country in countries or row.region in countries)
                and (not avoid_n or self.rec.avoid_ok(key, avoid_n))
                and (not diets or all(self.rec.diet_ok(key, d) for d in diets))
                and (not prefs or self.prefs.ok(key, prefs))
            )

        results: list[dict] = []
        mode_note = ""
        # 0) resep mirip dengan resep aktif
        if similar and state.get("current_key") is not None and not ent.nama_resep:
            cand = self.rec.similar_recipes(
                int(state["current_key"]),
                avoid=f["excluded"],
                countries=countries,
                diets=diets,
                top_k=60 if prefs else k,
                exclude=exclude,
            )
            if prefs:
                cand = [c for c in cand if self.prefs.ok(c["recipe_key"], prefs)]
            results = cand[:k]
            if results:
                cur_name = self.store.card(int(state["current_key"]))["name"]
                mode_note = f"resep mirip dengan {cur_name}"

        # 1) nama masakan
        q = ent.nama_resep
        if q is None and not has_filter and not similar and re.search(r"\b(resep|cara (?:membuat|bikin|masak))\b", low):
            hits = self.rec.find_by_name(text, top_k=3)
            if hits and hits[0][1] >= 0.9:
                q = text
        if not results and q:
            hits = [(key, sc) for key, sc in self.rec.find_by_name(q, top_k=20, countries=countries) if allowed(key, exclude)]
            results = [{"recipe_key": key, "skor": None, "bahan_cocok": [], "kurang_utama": []} for key, sc in hits[:k] if sc >= 0.45]
            mode_note = "pencarian nama masakan"

        # 2) bahan yang dimiliki pengguna
        if not results and f["bahan"]:
            pool_k = 200 if (prefs or fewer) else k
            cand = self.rec.recommend(
                f["bahan"],
                avoid=f["excluded"],
                countries=countries,
                diets=diets,
                top_k=pool_k,
                exclude=exclude,
                diversify=not (prefs or fewer),
            )
            if prefs:
                cand = [c for c in cand if self.prefs.ok(c["recipe_key"], prefs)]
            if fewer:
                cand.sort(key=lambda c: (self.prefs.info[c["recipe_key"]]["size"], -c["skor"]))
            results = cand[:k]
            if not results and exclude:
                # bila semua sudah pernah ditampilkan, longgarkan exclude ke hanya daftar terakhir agar tidak buntu
                last_only = set(state.get("last_keys", []))
                cand = self.rec.recommend(
                    f["bahan"], avoid=f["excluded"], countries=countries, diets=diets, top_k=pool_k, exclude=last_only
                )
                if prefs:
                    cand = [c for c in cand if self.prefs.ok(c["recipe_key"], prefs)]
                results = cand[:k]
                if results:
                    mode_note = "kecocokan bahan (mengulang variasi terdekat karena semua pilihan lain sudah ditampilkan)"
            if not mode_note:
                mode_note = "kecocokan bahan + TF-IDF cosine" + (f" + preferensi {', '.join(prefs)}" if prefs else "")

        # 3) hanya filter (negara / diet / preferensi / pantangan) atau permintaan acak / lebih sedikit bahan
        elif not results and (has_filter or allow_random or more or fewer):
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
            return Retrieval("search", [], "TIDAK ADA RESEP YANG COCOK dengan kriteria tersebut di database.", None, f, mode_note)

        picks, blocks = [], []
        for i, r in enumerate(results, 1):
            key = r["recipe_key"]
            card = self.store.card(
                key,
                {
                    "matched": r.get("bahan_cocok", [])[:5],
                    "missing_main": r.get("kurang_utama", [])[:4],
                    "score": None if r.get("skor") is None else round(float(r["skor"]), 3),
                },
            )
            picks.append(card)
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
            if r.get("skor") is not None:
                blk.append(f"    skor kecocokan: {r['skor']:.2f} dari 1.00")
            blocks.append("\n".join(blk))
        head = (
            f"KONTEKS RESEP DATABASE:\n"
            f"Kriteria pencarian: bahan={f['bahan'] or '-'}, negara={f['negara'] or '-'}, diet={f['diet'] or '-'}, "
            f"dihindari={f['excluded'] or '-'}, preferensi={prefs or '-'}. Metode: {mode_note}."
        )
        if prefs:
            head += "\nCATATAN: data resep tidak memuat tingkat kepedasan atau waktu masak resmi. 'pedas' diperkirakan dari bahan cabai/sambal, 'mudah' dan 'cepat' dari jumlah bahan dan langkah yang sedikit."
        return Retrieval("search", picks, head + "\n" + "\n".join(blocks), results[0]["recipe_key"], f, mode_note)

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
        if r.credit(src, rep).credit > 0:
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
