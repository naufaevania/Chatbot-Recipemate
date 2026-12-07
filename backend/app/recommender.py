"""Sistem rekomendasi tahap 3: Ingredient Matching + TF-IDF/Cosine, digabung dengan bobot alpha/beta.

skor      = alpha * kecocokan + (1 - alpha) * similarity
kecocokan = (1 - beta) * cakupan_bahan_pengguna + beta * cakupan_resep
"""
from __future__ import annotations
import json, re, difflib, warnings
from dataclasses import dataclass
from functools import lru_cache
import numpy as np, pandas as pd, joblib
from .config import DATA_DIR

warnings.filterwarnings("ignore", message=".*InconsistentVersionWarning.*")

# Alias umum (salah ketik / ejaan lain) -> nama baku di kosakata
ALIASES = {
    "telor": "telur", "telur ayam": "telur", "egg": "telur", "eggs": "telur",
    "cabe": "cabai", "cabe rawit": "cabai rawit", "cabe merah": "cabai merah",
    "cabe hijau": "cabai hijau", "lombok": "cabai", "chili": "cabai",
    "bwang putih": "bawang putih", "garlic": "bawang putih",
    "bawang bombai": "bawang bombay", "bombay": "bawang bombay", "onion": "bawang bombay", "onions": "bawang bombay",
    "kentang": "kentang", "potato": "kentang", "potatoes": "kentang",
    "tomat": "tomat", "tomato": "tomat", "tomatoes": "tomat",
    "wortel": "wortel", "carrot": "wortel", "carrots": "wortel",
    "ayam fillet": "dada ayam", "fillet ayam": "dada ayam", "chicken": "ayam", "chicken breast": "dada ayam",
    "daging sapi cincang": "daging sapi giling", "sapi giling": "daging sapi giling", "beef": "daging sapi", "ground beef": "daging sapi giling",
    "keju mozarella": "keju mozzarella", "mozarella": "mozzarella", "cheese": "keju",
    "terigu": "tepung terigu", "tepung": "tepung terigu", "flour": "tepung terigu", "maizena": "tepung maizena", "cornstarch": "tepung maizena",
    "kecap": "kecap manis", "soy sauce": "kecap asin",
    "sawi": "sawi hijau", "pisang": "pisang", "banana": "pisang",
    "gula pasir": "gula", "sugar": "gula", "brown sugar": "gula merah",
    "minyak": "minyak goreng", "oil": "minyak goreng", "olive oil": "minyak zaitun",
    "mentega": "mentega", "butter": "mentega", "margarine": "margarin",
    "susu cair": "susu", "milk": "susu", "heavy cream": "krim kental", "whipping cream": "krim kental", "cream": "krim kental",
    "nasi putih": "nasi", "nasi sisa": "nasi", "leftover rice": "nasi", "rice": "nasi", "beras": "beras",
    "jeruk nipis": "jeruk nipis", "limau": "jeruk nipis", "lime": "jeruk nipis",
    "bawang": "bawang merah", "shallot": "bawang merah",
    "tahu putih": "tahu", "tofu": "tahu", "ikan": "ikan", "fish": "ikan",
    "udang": "udang", "shrimp": "udang", "prawns": "udang",
    "santan instan": "santan", "coconut milk": "santan",
    "mie": "mi", "noodle": "mi", "noodles": "mi",
    "baking soda": "soda kue", "garam": "garam", "salt": "garam",
}


NOT_INGREDIENT = {"mau", "ingin", "yang", "dengan", "tanpa", "dong", "saja", "bisa", "masak", "resep", "pakai", "punya", "apa", "vegetarian", "vegan", "halal"}


@dataclass
class Match:
    credit: float
    kind: str  # exact | variant | sibling | none


class Recommender:
    def __init__(self, data_dir=DATA_DIR):
        d = data_dir
        self.recipes = pd.read_csv(d / "recipe_dataset.csv", encoding="utf-8-sig").set_index("recipe_key", drop=False)
        self.vocab = pd.read_csv(d / "ingredient_vocabulary.csv", encoding="utf-8-sig")
        self.rows = pd.read_csv(d / "recipe_ingredient_clean.csv", encoding="utf-8-sig")
        self.slots: dict[int, list[dict]] = {int(k): v for k, v in json.load(open(d / "recipe_slots.json", encoding="utf-8")).items()}
        cfg = json.load(open(d / "model_config.json", encoding="utf-8"))
        art = joblib.load(d / "tfidf_artifacts.joblib")
        self.alpha = float(cfg.get("alpha", art.get("alpha", 0.7)))
        self.beta = float(cfg.get("beta", art.get("beta", 0.25)))
        self.role_w = cfg["role_weight"]
        self.variant_credit = cfg["variant_credit"]
        self.sibling_credit = cfg["sibling_credit"]
        self.pantry = set(cfg["pantry"])
        self.vec = art["vectorizer"]
        self.M = art["tfidf_matrix"].tocsr()
        self.keys = [int(k) for k in art["recipe_keys"]]
        self.key_pos = {k: i for i, k in enumerate(self.keys)}
        self.idf = dict(zip(self.vocab.ingredient, self.vocab.idf))
        self.vocab_set = set(self.vocab.ingredient)
        self.parent = {r.ingredient: r.parent for r in self.vocab.itertuples() if isinstance(r.parent, str)}
        self.category = dict(zip(self.vocab.ingredient, self.vocab.category_code))
        self.vocab_list = sorted(self.vocab_set, key=len, reverse=True)
        self.countries = sorted(self.recipes.country.dropna().unique().tolist())
        self.regions = sorted(self.recipes.region.dropna().unique().tolist())
        self._prep_diet()
        self._prep_names()

    # ---------------------------------------------------------------- normalisasi bahan
    def normalize(self, text: str) -> str | None:
        """Ubah teks bahan dari pengguna menjadi nama baku di kosakata (atau None)."""
        t = re.sub(r"\s+", " ", re.sub(r"[^a-z\s]", " ", str(text).lower())).strip()
        t = re.sub(r"^(sedikit|beberapa|banyak|secukupnya|buah|butir|siung|batang|lembar|potong|ekor)\s+", "", t)
        if not t:
            return None
        if t in self.vocab_set:
            return t
        if t in ALIASES and ALIASES[t] in self.vocab_set:
            return ALIASES[t]
        if len(t) < 5 or t in NOT_INGREDIENT:   # koreksi salah ketik hanya untuk kata yang cukup panjang
            return None
        m = difflib.get_close_matches(t, self.vocab_set, n=1, cutoff=0.84)
        return m[0] if m else None

    def ancestors(self, ing: str) -> list[str]:
        out, cur = [], ing
        while cur in self.parent and self.parent[cur] not in out:
            cur = self.parent[cur]
            out.append(cur)
        return out

    def credit(self, u: str, r: str, role: str = "utama") -> Match:
        if u == r:
            return Match(1.0, "exact")
        if r in self.ancestors(u) or u in self.ancestors(r):
            return Match(self.variant_credit, "variant")
        pu, pr = self.parent.get(u), self.parent.get(r)
        # hasil validasi terhadap output tahap 3: kredit sibling hanya berlaku untuk bahan utama
        if pu and pu == pr and role == "utama":
            return Match(self.sibling_credit, "sibling")
        return Match(0.0, "none")

    # ---------------------------------------------------------------- skor
    def _slot_credit(self, slot: dict, user: list[str]) -> tuple[float, str | None]:
        best, who = 0.0, None
        for opt in slot["options"]:
            cs = []
            for r in opt:
                cs.append(max((self.credit(u, r, slot["role"]).credit for u in user), default=0.0))
            c = float(np.mean(cs)) if cs else 0.0
            if c > best:
                best = c
                who = next((u for u in user if any(self.credit(u, r, slot["role"]).credit == c for r in opt)), None)
        return best, who

    def score_recipe(self, key: int, user: list[str]) -> dict:
        slots = [s for s in self.slots[key] if not s["optional"] and not all(o in self.pantry for opt in s["options"] for o in opt)]
        num = den = 0.0
        main_total = main_hit = 0.0
        matched, miss_main, miss_add, used = [], [], [], set()
        for s in slots:
            w = self.role_w[s["role"]]
            c, who = self._slot_credit(s, user)
            num += w * c
            den += w
            name = " / ".join(" + ".join(o) for o in s["options"])
            if s["role"] == "utama":
                main_total += 1
                main_hit += c
            if c > 0:
                matched.append(name)
                if who:
                    used.add(who)
            else:
                (miss_main if s["role"] == "utama" else miss_add).append(name)
        cov_recipe = num / den if den else 0.0
        cov_main = main_hit / main_total if main_total else 0.0
        # cakupan bahan pengguna: seberapa banyak bahan input yang terpakai (dibobot IDF)
        wsum = sum(self.w_user(u) for u in user)
        usum = 0.0
        for u in user:
            best = 0.0
            for s in slots:
                for opt in s["options"]:
                    for r in opt:
                        best = max(best, self.credit(u, r, s["role"]).credit)
            usum += self.w_user(u) * best
        cov_user = usum / wsum if wsum else 0.0
        kecocokan = (1 - self.beta) * cov_user + self.beta * cov_recipe
        return dict(kecocokan=kecocokan, cakupan_resep=cov_recipe, cakupan_utama=cov_main, cakupan_pengguna=cov_user,
                    bahan_cocok=matched, kurang_utama=miss_main, kurang_tambahan=miss_add)

    def w_user(self, u: str) -> float:
        """Bobot bahan pengguna = IDF dari TfidfVectorizer tahap 3."""
        i = self.vec.vocabulary_.get(u)
        return float(self.vec.idf_[i]) if i is not None else 1.0

    def similarity(self, user: list[str]) -> np.ndarray:
        terms = list(dict.fromkeys(user + [a for u in user for a in self.ancestors(u)]))
        q = self.vec.transform([terms])
        return (self.M @ q.T).toarray().ravel()

    # ---------------------------------------------------------------- filter
    def _prep_diet(self):
        cat = self.category
        self._meat_cats = {"MEA", "POU", "SEA"}
        self._animal_extra = {"DAI"}
        pork_words = ("babi", "bacon", "ham", "pancetta", "prosciutto", "chorizo", "salami", "lard", "pepperoni", "sosis")
        alcohol_words = ("anggur", "wine", "bir", "rum", "brandy", "sake", "mirin", "whisky", "wiski", "vodka", "tequila", "liker", "sherry", "cognac", "vermouth")
        self._pork = pork_words
        self._alcohol = alcohol_words
        self.recipe_ings: dict[int, set[str]] = {}
        for k, g in self.rows.groupby("recipe_key"):
            self.recipe_ings[int(k)] = set(g.ingredient)

    def diet_ok(self, key: int, diet: str) -> bool:
        ings = self.recipe_ings.get(key, set())
        def has(words):
            return any(any(w in i.split() or w in i for w in words) for i in ings)
        meat = any(self.category.get(i) in self._meat_cats for i in ings)
        if diet in ("vegetarian", "vegetarian/vegan", "vegetarian_vegan"):
            return not meat and not has(("gelatin", "kaldu ayam", "kaldu sapi", "kaldu daging", "lemak babi", "terasi", "kecap ikan", "minyak ikan", "saus tiram", "ikan teri", "ebi"))
        if diet == "vegan":
            dairy = any(self.category.get(i) == "DAI" for i in ings) or has(("madu",))
            return not meat and not dairy and not has(("gelatin", "kaldu ayam", "kaldu sapi", "kaldu daging", "lemak babi", "terasi", "kecap ikan", "minyak ikan", "saus tiram", "ebi"))
        if diet == "halal":
            return not has(self._pork) and not has(self._alcohol)
        if diet == "pescatarian":
            return not any(self.category.get(i) in {"MEA", "POU"} for i in ings)
        return True

    DAIRY_TERMS = {"susu", "produk susu", "dairy", "laktosa", "olahan susu"}
    SEAFOOD_TERMS = {"seafood", "makanan laut", "hasil laut"}
    GLUTEN_TERMS = {"gluten", "gandum", "terigu"}
    GLUTEN_WORDS = ("terigu", "gandum", "roti", "pasta", "spaghetti", "makaroni", "mi ", "mie", "udon", "ramen", "lasagna", "puff pastry", "biskuit")

    def avoid_ok(self, key: int, avoid: list[str]) -> bool:
        ings = self.recipe_ings.get(key, set())
        for a in avoid:
            # pantangan "susu" dimaknai seluruh produk susu (mentega, keju, krim, ghee), telur tidak ikut
            if a in self.DAIRY_TERMS and any(self.category.get(i) == "DAI" and "telur" not in i for i in ings):
                return False
            if a in self.SEAFOOD_TERMS and any(self.category.get(i) == "SEA" for i in ings):
                return False
            if a in self.GLUTEN_TERMS and any(any(w in i for w in self.GLUTEN_WORDS) for i in ings):
                return False
            for i in ings:
                if i == a or a in self.ancestors(i) or i in self.ancestors(a) or re.search(rf"\b{re.escape(a)}\b", i):
                    return False
        return True

    # ---------------------------------------------------------------- API utama
    def recommend(self, ingredients: list[str], avoid: list[str] | None = None, countries: list[str] | None = None,
                  diets: list[str] | None = None, top_k: int = 5, exclude: set[int] | None = None,
                  diversify: bool = True) -> list[dict]:
        user = list(dict.fromkeys(n for n in (self.normalize(i) for i in ingredients) if n and n not in self.pantry))
        avoid_n = list(dict.fromkeys(n for n in ((a if a in self.DAIRY_TERMS else self.normalize(a) or a.strip().lower()) for a in (avoid or [])) if n))
        if not user:
            return []
        sim = self.similarity(user)
        cand = []
        for pos, key in enumerate(self.keys):
            if exclude and key in exclude:
                continue
            row = self.recipes.loc[key]
            if countries and row.country not in countries and row.region not in countries:
                continue
            if avoid_n and not self.avoid_ok(key, avoid_n):
                continue
            if diets and not all(self.diet_ok(key, d) for d in diets):
                continue
            if sim[pos] <= 0 and not any(self.credit(u, i, "utama").credit for u in user for i in self.recipe_ings.get(key, ())):
                continue
            s = self.score_recipe(key, user)
            s.update(recipe_key=key, similarity=float(sim[pos]), skor=self.alpha * s["kecocokan"] + (1 - self.alpha) * float(sim[pos]))
            cand.append(s)
        cand.sort(key=lambda x: -x["skor"])
        if diversify and len(cand) > top_k:
            out, seen_names = [], set()
            for c in cand:
                nm = re.sub(r"\s+\d{3,}$", "", self.names.get(c["recipe_key"], "")).strip()
                if nm in seen_names:
                    continue
                seen_names.add(nm)
                out.append(c)
                if len(out) >= top_k:
                    break
            if len(out) < top_k:
                picked = {c["recipe_key"] for c in out}
                for c in cand:
                    if c["recipe_key"] not in picked:
                        out.append(c)
                        if len(out) >= top_k:
                            break
            cand = out
        for c in cand[:top_k]:
            c["bahan_dipakai"] = user
        return cand[:top_k]

    def similar_recipes(self, key: int, avoid: list[str] | None = None, countries: list[str] | None = None,
                        diets: list[str] | None = None, top_k: int = 3, exclude: set[int] | None = None) -> list[dict]:
        """Cari resep mirip berdasarkan kemiripan kosinus TF-IDF bahan."""
        pos = self.key_pos.get(int(key))
        if pos is None:
            return []
        sim = (self.M @ self.M[pos].T).toarray().ravel()
        avoid_n = list(dict.fromkeys(n for n in ((a if a in self.DAIRY_TERMS else self.normalize(a) or a.strip().lower()) for a in (avoid or [])) if n))
        excl = set(exclude or ()) | {int(key)}
        cand = []
        for p, k in enumerate(self.keys):
            if k in excl or sim[p] <= 0.05:
                continue
            row = self.recipes.loc[k]
            if countries and row.country not in countries and row.region not in countries:
                continue
            if avoid_n and not self.avoid_ok(k, avoid_n):
                continue
            if diets and not all(self.diet_ok(k, d) for d in diets):
                continue
            cand.append({"recipe_key": k, "skor": float(sim[p]), "bahan_cocok": [], "kurang_utama": []})
        cand.sort(key=lambda x: -x["skor"])
        return cand[:top_k]

    # ---------------------------------------------------------------- pencarian nama (untuk RAG)
    def _prep_names(self):
        self.names = {int(k): re.sub(r"\s+", " ", str(n).lower()) for k, n in zip(self.recipes.recipe_key, self.recipes.recipe_name_bersih)}

    def find_by_name(self, query: str, top_k: int = 5, countries: list[str] | None = None) -> list[tuple[int, float]]:
        q = re.sub(r"[^a-z0-9\s]", " ", query.lower())
        qt = [t for t in q.split() if len(t) > 2 and t not in {"resep", "cara", "membuat", "masak", "bagaimana", "gimana", "yang", "dengan", "untuk", "dan", "atau", "apa", "saja", "aja", "lain", "lainnya", "lagi", "selain", "ingin", "mau", "pengen", "pengin", "makanan", "masakan", "pedas", "gampang", "mudah", "cepat", "aku", "saya", "dong", "tolong", "rekomendasi", "rekomendasikan", "kasih", "berikan", "minta", "variasi", "berbeda", "sesuatu", "vegetarian", "vegan", "halal", "pescatarian", "bikin", "buat", "tanpa", "bebas", "berkuah", "goreng", "manis", "sederhana", "simpel", "simple", "easy", "quick", "recipe", "recipes", "dish", "food", "autentik", "authentic", "tapi", "tetapi", "namun", "karena", "supaya", "biar", "sama", "pakai", "pake", "kalau", "kalo", "jika", "bila", "coba", "bisa"}]
        if not qt:
            return []
        out = []
        for k, name in self.names.items():
            row = self.recipes.loc[k]
            if countries and row.country not in countries and row.region not in countries:
                continue
            nt = set(re.sub(r"[^a-z0-9\s]", " ", name).split())
            hit = sum(1 for t in qt if t in nt)
            sub = sum(1 for t in qt if t not in nt and any(t in w or w in t for w in nt if len(w) > 3))
            if hit == 0 and sub == 0:
                continue
            score = (hit + 0.5 * sub) / len(qt) + 0.3 * (hit / max(len(nt), 1))
            if " ".join(qt) in name:
                score += 0.5
            out.append((k, score))
        out.sort(key=lambda x: -x[1])
        return out[:top_k]


@lru_cache(maxsize=1)
def get_recommender() -> Recommender:
    return Recommender()
