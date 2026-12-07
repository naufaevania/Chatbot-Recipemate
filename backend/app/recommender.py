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

# Alias umum (sinonim bahasa Indonesia/Inggris, salah ketik, dan variasi penulisan) -> nama baku di kosakata
ALIASES = {
    "telor": "telur", "telur ayam": "telur", "egg": "telur", "eggs": "telur",
    "cumi": "cumi-cumi", "cumi cumi": "cumi-cumi", "cumi-cumi": "cumi-cumi",
    "squid": "cumi-cumi", "calamari": "cumi-cumi", "sotong": "cumi-cumi",
    "cabe": "cabai", "cabe rawit": "cabai rawit", "cabe merah": "cabai merah",
    "cabe hijau": "cabai hijau", "lombok": "cabai", "chili": "cabai", "chilli": "cabai",
    "chilies": "cabai", "chillies": "cabai", "red chili": "cabai merah", "green chili": "cabai hijau",
    "bird eye chili": "cabai rawit", "cabe keriting": "cabai keriting",
    "bwang putih": "bawang putih", "baput": "bawang putih", "garlic": "bawang putih",
    "bamer": "bawang merah", "shallot": "bawang merah", "shallots": "bawang merah",
    "bawang bombai": "bawang bombay", "bombay": "bawang bombay", "onion": "bawang bombay", "onions": "bawang bombay",
    "kentang": "kentang", "potato": "kentang", "potatoes": "kentang",
    "tomat": "tomat", "tomato": "tomat", "tomatoes": "tomat",
    "wortel": "wortel", "carrot": "wortel", "carrots": "wortel",
    "ayam fillet": "dada ayam", "fillet ayam": "dada ayam", "chicken": "ayam",
    "daging ayam": "ayam", "chicken breast": "dada ayam", "chicken thigh": "paha ayam",
    "daging sapi cincang": "daging sapi giling", "sapi giling": "daging sapi giling",
    "beef": "daging sapi", "ground beef": "daging sapi giling",
    "keju mozarella": "keju mozzarella", "mozarella": "mozzarella", "cheese": "keju",
    "terigu": "tepung terigu", "tepung": "tepung terigu", "flour": "tepung terigu",
    "maizena": "tepung maizena", "cornstarch": "tepung maizena",
    "kecap": "kecap manis", "sweet soy sauce": "kecap manis", "soy sauce": "kecap asin",
    "oyster sauce": "saus tiram", "fish sauce": "saus ikan",
    "sawi": "sawi hijau", "pisang": "pisang", "banana": "pisang",
    "gula pasir": "gula", "sugar": "gula", "brown sugar": "gula merah",
    "minyak": "minyak goreng", "oil": "minyak goreng", "olive oil": "minyak zaitun",
    "mentega": "mentega", "butter": "mentega", "margarine": "margarin",
    "susu cair": "susu", "milk": "susu", "heavy cream": "krim kental", "whipping cream": "krim kental", "cream": "krim kental",
    "nasi putih": "nasi", "nasi sisa": "nasi", "leftover rice": "nasi", "rice": "nasi", "beras": "beras",
    "jeruk nipis": "jeruk nipis", "limau": "jeruk nipis", "lime": "jeruk nipis",
    "bawang": "bawang merah",
    "tofu": "tahu", "tempeh": "tempe", "ikan": "ikan", "fish": "ikan",
    "udang": "udang", "shrimp": "udang", "prawn": "udang", "prawns": "udang",
    "santan instan": "santan", "coconut milk": "santan", "coconut": "kelapa",
    "mie": "mi", "noodle": "mi", "noodles": "mi",
    "baking soda": "soda kue", "garam": "garam", "salt": "garam",
    "merica": "lada", "pepper": "lada", "black pepper": "lada hitam",
    "daun sop": "seledri", "celery": "seledri",
    "kol": "kubis", "cabbage": "kubis", "broccoli": "brokoli", "cauliflower": "kembang kol",
    "spinach": "bayam", "mushroom": "jamur", "mushrooms": "jamur",
    "toge": "tauge", "bean sprouts": "tauge", "corn": "jagung", "green beans": "buncis",
    "terung": "terong", "eggplant": "terong", "timun": "mentimun", "ketimun": "mentimun", "cucumber": "mentimun",
    "ginger": "jahe", "turmeric": "kunyit", "laos": "lengkuas", "galangal": "lengkuas",
    "sereh": "serai", "lemongrass": "serai",
    "scallion": "daun bawang", "scallions": "daun bawang", "spring onion": "daun bawang", "green onion": "daun bawang",
}

# Keluarga varian yang lazim saling menggantikan (Tahap 3, Langkah 3.1.1)
SUBSTITUTABLE_FAMILIES = {
    "ayam", "dada ayam", "paha ayam", "daging sapi", "daging babi", "ikan", "udang", "pasta", "mi",
    "tahu", "bawang bombay", "lada", "cabai merah", "cabai rawit", "cabai hijau", "jamur", "tomat",
    "santan", "beras", "nasi",
}


def _words_pattern(words: str) -> re.Pattern:
    return re.compile(r"(?<![a-z])(?:" + words + r")(?![a-z])")


_FISH = (
    "ikan|salmon|tuna|sarden|teri|tongkol|cakalang|tenggiri|kakap|kerapu|lele|patin|gabus|nila|baronang|"
    "bonito|katsuobushi|dashi|worcestershire|kimchi|caviar|masago|surimi"
)
_SHELLFISH = (
    "udang|ebi|terasi|petis|cumi|cumi-cumi|gurita|kerang|remis|tiram|kepiting|lobster|scallop|siput|"
    "teripang|belut|calamari|makanan laut|seafood"
)
# Aturan kelompok pantangan & pengecualian aman dari Tahap 3 (Langkah 3.2.1)
ALLERGEN_GROUPS = {
    "susu": {
        "alias": ["susu", "dairy", "produk susu", "olahan susu", "laktosa"],
        "pattern": _words_pattern(
            "susu|keju|krim|mentega|yogurt|ghee|samin|buttermilk|creme|mascarpone|ricotta|"
            "parmesan|mozzarella|pecorino|paneer|khoya|margarin|custard|gelato|es krim|"
            "dulce de leche|whey|kefir|dadih|cokelat putih|karamel|pesto|butter"
        ),
        "subcategories": {"DAI_BUTTER", "DAI_CHEESE", "DAI_MILK", "DAI_YOGURT"},
        "safe": _words_pattern(
            "susu kedelai|susu almond|krim kelapa|krim kelapa kental|krim tartar|mentega putih|"
            "mentega vegan|mentega kacang|kacang mentega|alpukat mentega|selada mentega|"
            "selai kacang krim"
        ),
    },
    "telur": {
        "alias": ["telur", "egg", "telor"],
        "pattern": _words_pattern("telur|mayones|meringue|custard"),
        "subcategories": {"DAI_EGG"},
        "safe": _words_pattern("telur rami|telur ikan|telur ikan smelt|mayones vegan"),
    },
    "kacang": {
        "alias": ["kacang", "kacang-kacangan", "nut", "nuts", "peanut"],
        "pattern": _words_pattern(
            "kacang|almond|kenari|pecan|pistachio|hazelnut|macadamia|mete|marzipan|amaretto|pesto|oncom"
        ),
        "subcategories": {"NUT_TREE"},
        "safe": None,
    },
    "ikan": {
        "alias": ["ikan", "fish"],
        "pattern": _words_pattern(_FISH),
        "subcategories": {"SEA_FISH"},
        "safe": None,
    },
    "seafood": {
        "alias": ["seafood", "makanan laut", "hasil laut"],
        "pattern": _words_pattern(_FISH + "|" + _SHELLFISH),
        "subcategories": {"SEA_FISH", "SEA_CRUST", "SEA_CEPH", "SEA_SHELL"},
        "safe": _words_pattern("jamur tiram|jamur tiram raja|pasta kerang"),
    },
}
GROUP_OF_ALIAS = {alias: group for group, info in ALLERGEN_GROUPS.items() for alias in info["alias"]}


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
        self.n_recipes = dict(zip(self.vocab.ingredient, self.vocab.n_recipes))
        self.vocab_set = set(self.vocab.ingredient)
        self.parent = {r.ingredient: r.parent for r in self.vocab.itertuples() if isinstance(r.parent, str) and r.parent}
        self.relation = {r.ingredient: r.relation for r in self.vocab.itertuples() if isinstance(r.relation, str) and r.relation}
        # Hubungkan varian bentuk potongan cumi ke induk cumi-cumi bila belum bertaut di kosakata
        if "cincin cumi" in self.vocab_set and "cumi-cumi" in self.vocab_set and "cincin cumi" not in self.parent:
            self.parent["cincin cumi"] = "cumi-cumi"
            self.relation["cincin cumi"] = "variant"
        self.known_set = self.vocab_set | set(self.parent.values())
        self._hyphen_map = {n.replace("-", " "): n for n in self.known_set if "-" in n}
        self._known_by_freq = sorted(self.known_set, key=lambda n: (-self.n_recipes.get(n, 0), n))
        self.category = dict(zip(self.vocab.ingredient, self.vocab.category_code))
        norm_df = pd.read_csv(d / "ingredient_normalization.csv", encoding="utf-8-sig")
        self.subcategory: dict[str, str] = {}
        if "ingredient_name" in norm_df.columns and "subcategory_code" in norm_df.columns:
            self.subcategory = {
                str(r.ingredient_name): str(r.subcategory_code)
                for r in norm_df.itertuples()
                if isinstance(r.ingredient_name, str) and isinstance(r.subcategory_code, str)
            }
        self.vocab_list = sorted(self.vocab_set, key=len, reverse=True)
        self.countries = sorted(self.recipes.country.dropna().unique().tolist())
        self.regions = sorted(self.recipes.region.dropna().unique().tolist())
        self._prep_diet()
        self._prep_names()

    # ---------------------------------------------------------------- normalisasi bahan
    def normalize(self, text: str) -> str | None:
        """Ubah teks bahan dari pengguna menjadi nama baku di kosakata (mendukung tanda hubung & sinonim)."""
        raw = re.sub(r"\s+", " ", re.sub(r"[^a-z\-\s]", " ", str(text).lower())).strip(" -")
        raw = re.sub(r"^(sedikit|beberapa|banyak|secukupnya|buah|butir|siung|batang|lembar|potong|ekor)\s+", "", raw)
        if not raw:
            return None
        if raw in self.known_set:
            return raw
        if raw in ALIASES and ALIASES[raw] in self.known_set:
            return ALIASES[raw]
        t = re.sub(r"\s+", " ", raw.replace("-", " ")).strip()
        if not t:
            return None
        if t in self.known_set:
            return t
        if t in self._hyphen_map:
            return self._hyphen_map[t]
        if t in ALIASES and ALIASES[t] in self.known_set:
            return ALIASES[t]
        if len(t) < 4 or t in NOT_INGREDIENT:   # koreksi salah ketik hanya untuk kata yang cukup panjang
            return None
        close = difflib.get_close_matches(t, self._known_by_freq, n=5, cutoff=0.80)
        if not close:
            return None
        best_ratio = max(difflib.SequenceMatcher(None, t, c).ratio() for c in close)
        near = [c for c in close if difflib.SequenceMatcher(None, t, c).ratio() >= best_ratio - 0.04]
        return max(near, key=lambda c: self.n_recipes.get(c, 0))

    def ancestor_chain(self, ing: str) -> list[tuple[str, str]]:
        """Rantai (induk, relasi) dari `ing` ke atas ('variant' atau 'derived'), sesuai Tahap 2 & 3."""
        out: list[tuple[str, str]] = []
        seen: set[str] = {ing}
        cur = ing
        while cur in self.parent:
            par = self.parent[cur]
            if par in seen:
                break
            rel = self.relation.get(cur, "variant")
            out.append((par, rel))
            seen.add(par)
            cur = par
        return out

    def ancestors(self, ing: str) -> list[str]:
        return [p for p, _ in self.ancestor_chain(ing)]

    def credit(self, u: str, r: str, role: str = "utama") -> Match:
        """Kredit searah (0..1) bila pengguna punya `u` dan resep butuh `r` (Tahap 3, Langkah 3.1.1)."""
        if u == r:
            return Match(1.0, "exact")
        needed_chain = self.ancestor_chain(r)
        owned_chain = self.ancestor_chain(u)
        # Pengguna punya induk dari bahan yang dibutuhkan (ayam -> dada ayam = 0.8; telur -> kuning telur = 1.0)
        value = 1.0
        for parent, kind in needed_chain:
            value *= self.variant_credit if kind == "variant" else 1.0
            if parent == u:
                return Match(value, "variant" if value < 1.0 else "derived")
        # Pengguna punya varian dari bahan yang dibutuhkan (dada ayam -> ayam = 1.0)
        for parent, kind in owned_chain:
            if kind != "variant":
                break
            if parent == r:
                return Match(1.0, "variant")
        # Sesama varian pada keluarga yang lazim saling menggantikan (dada ayam <-> paha ayam = 0.5)
        shared = {p for p, k in needed_chain if k == "variant"} & {p for p, k in owned_chain if k == "variant"}
        if shared & SUBSTITUTABLE_FAMILIES:
            return Match(self.sibling_credit, "sibling")
        return Match(0.0, "none")

    # ---------------------------------------------------------------- skor
    def _slot_credit(self, slot: dict, user: list[str]) -> tuple[float, str | None]:
        best, who = 0.0, None
        for opt in slot["options"]:
            cs = []
            for r in opt:
                if r in self.pantry:
                    cs.append(1.0)
                else:
                    cs.append(max((self.credit(u, r, slot["role"]).credit for u in user), default=0.0))
            c = min(float(np.mean(cs)), 1.0) if cs else 0.0
            if c > best:
                best = c
                who = next((u for u in user if any(self.credit(u, r, slot["role"]).credit > 0 for r in opt if r not in self.pantry)), None)
        return best, who

    def score_recipe(self, key: int, user: list[str]) -> dict:
        all_slots = self.slots[key]
        slots = [
            s for s in all_slots
            if not s["optional"]
            and not s.get("garnish", False)
            and not any(all(o in self.pantry for o in opt) for opt in s["options"])
        ]
        optional_ings: list[str] = []
        for s in all_slots:
            if s["optional"] or s.get("garnish", False):
                label = " atau ".join(" + ".join(o) for o in s["options"] if not all(x in self.pantry for x in o))
                if label and label not in optional_ings:
                    optional_ings.append(label)

        num = den = 0.0
        main_total = main_hit = 0.0
        matched, miss_main, miss_add = [], [], []
        for s in slots:
            w = self.role_w[s["role"]]
            # Pilih opsi alternatif dengan kredit rata-rata tertinggi (selaras Tahap 3, Langkah 3.2.2)
            best_c = -1.0
            best_opt: list[str] = s["options"][0] if s["options"] else []
            for opt in s["options"]:
                cs = [
                    1.0 if r in self.pantry else max((self.credit(u, r, s["role"]).credit for u in user), default=0.0)
                    for r in opt
                ]
                c_opt = min(float(np.mean(cs)), 1.0) if cs else 0.0
                if c_opt > best_c:
                    best_c = c_opt
                    best_opt = opt
            c = max(best_c, 0.0)
            num += w * c
            den += w
            if s["role"] == "utama":
                main_total += 1
                main_hit += c
            if c > 0:
                have = [
                    r for r in best_opt
                    if r not in self.pantry and max((self.credit(u, r, s["role"]).credit for u in user), default=0.0) > 0
                ]
                lacking = [
                    r for r in best_opt
                    if r not in self.pantry and max((self.credit(u, r, s["role"]).credit for u in user), default=0.0) == 0
                ]
                for item in have:
                    if item not in matched:
                        matched.append(item)
                target_miss = miss_main if s["role"] == "utama" else miss_add
                for item in lacking:
                    if item not in target_miss:
                        target_miss.append(item)
            else:
                name = " atau ".join(" + ".join(o) for o in s["options"])
                target_miss = miss_main if s["role"] == "utama" else miss_add
                if name not in target_miss:
                    target_miss.append(name)

        cov_recipe = num / den if den else 0.0
        cov_main = main_hit / main_total if main_total else 0.0
        # Pemanfaatan input (cakupan bahan pengguna): dihitung terhadap seluruh bahan resep non-pantry (Tahap 3, Langkah 3.2.2)
        all_recipe_ings = {
            r for s in all_slots for opt in s["options"] for r in opt if r not in self.pantry
        }
        wsum = sum(self.w_user(u) for u in user if u not in self.pantry)
        usum = 0.0
        for u in user:
            if u in self.pantry:
                continue
            best = max((self.credit(u, r).credit for r in all_recipe_ings), default=0.0)
            usum += self.w_user(u) * best
        cov_user = usum / wsum if wsum else 0.0
        kecocokan = (1 - self.beta) * cov_user + self.beta * cov_recipe
        return dict(
            kecocokan=kecocokan,
            cakupan_resep=cov_recipe,
            cakupan_utama=cov_main,
            cakupan_pengguna=cov_user,
            bahan_cocok=matched,
            kurang_utama=miss_main,
            kurang_tambahan=miss_add,
            opsional=optional_ings,
        )

    def w_user(self, u: str) -> float:
        """Bobot bahan pengguna = IDF dari TfidfVectorizer tahap 3."""
        i = self.vec.vocabulary_.get(u)
        return float(self.vec.idf_[i]) if i is not None else 1.0

    def similarity(self, user: list[str]) -> np.ndarray:
        """Cosine similarity TF-IDF kueri terhadap resep (selaras Tahap 3, Langkah 3.4.1)."""
        tokens: list[str] = []
        for u in user:
            tokens += [u] * 2
            tokens += [p for p, kind in self.ancestor_chain(u) if kind == "variant"]
        q = self.vec.transform([tokens])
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

    def is_forbidden_ingredient(self, name: str, avoid: list[str]) -> bool:
        """Benar bila bahan `name` termasuk salah satu pantangan (Tahap 3 + kelompok babi, alkohol, udang, gluten)."""
        from .dietary import ALIAS_TO_GROUP, RESTRICTION_GROUPS

        for raw in avoid:
            term = ALIAS_TO_GROUP.get(raw.lower(), GROUP_OF_ALIAS.get(raw.lower(), raw.lower()))
            info = RESTRICTION_GROUPS.get(term) or ALLERGEN_GROUPS.get(term)
            if info:
                rest = info["safe"].sub(" ", name) if info.get("safe") else name
                if info["pattern"].search(rest):
                    return True
                if rest == name and self.subcategory.get(name) in info.get("subcategories", set()):
                    return True
            elif term in self.GLUTEN_TERMS:
                if any(w in name for w in self.GLUTEN_WORDS):
                    return True
            else:
                related = {name} | set(self.ancestors(name))
                if term in related or re.search(rf"(?<![a-z]){re.escape(term)}(?![a-z])", name):
                    return True
        return False

    def avoid_ok(self, key: int, avoid: list[str]) -> bool:
        """Resep ditolak bila ada slot wajib yang semua pilihannya mengandung bahan pantangan (Tahap 3)."""
        if not avoid:
            return True
        slots = self.slots.get(int(key))
        if not slots:
            ings = self.recipe_ings.get(int(key), set())
            return not any(self.is_forbidden_ingredient(i, avoid) for i in ings)
        for slot in slots:
            if slot["optional"] or slot.get("garnish", False):
                continue  # bahan opsional / hiasan boleh ditinggalkan pada skor dasar Tahap 3
            if all(any(self.is_forbidden_ingredient(n, avoid) for n in option) for option in slot["options"]):
                return False
        return True

    # ---------------------------------------------------------------- API utama
    def recommend(self, ingredients: list[str], avoid: list[str] | None = None, countries: list[str] | None = None,
                  diets: list[str] | None = None, top_k: int = 5, exclude: set[int] | None = None,
                  diversify: bool = True) -> list[dict]:
        from .dietary import ALIAS_TO_GROUP

        user = list(dict.fromkeys(n for n in (self.normalize(i) for i in ingredients) if n and n not in self.pantry))
        avoid_n = list(dict.fromkeys(
            ALIAS_TO_GROUP.get(
                a.strip().lower(),
                GROUP_OF_ALIAS.get(
                    a.strip().lower(),
                    a.strip().lower() if a.strip().lower() in self.GLUTEN_TERMS else (self.normalize(a) or a.strip().lower()),
                ),
            )
            for a in (avoid or []) if a and a.strip()
        ))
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
            s = self.score_recipe(key, user)
            if s["cakupan_pengguna"] <= 0:
                continue
            s.update(recipe_key=key, similarity=float(sim[pos]), skor=self.alpha * s["kecocokan"] + (1 - self.alpha) * float(sim[pos]))
            cand.append(s)
        cand.sort(key=lambda x: (-round(x["skor"], 12), -round(x["cakupan_utama"], 12), x["recipe_key"]))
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
