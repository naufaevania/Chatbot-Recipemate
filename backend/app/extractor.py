"""Entity extraction: Gemini (utama) + ekstraktor berbasis aturan (cadangan & validator)."""
from __future__ import annotations
import re
from .recommender import ALIASES, Recommender
from .schemas import EntityExtraction, Bahan
from .prefs import detect_prefs, PREF_WORDS

UNIT_ALIASES = {
    "g": "gram", "gr": "gram", "gram": "gram", "kg": "kilogram", "kilo": "kilogram", "kilogram": "kilogram",
    "ml": "mililiter", "mililiter": "mililiter", "l": "liter", "liter": "liter", "sdm": "sendok_makan", "sendok makan": "sendok_makan",
    "sdt": "sendok_teh", "sendok teh": "sendok_teh", "cup": "cup", "gelas": "cup", "buah": "buah", "biji": "buah", "butir": "butir",
    "siung": "siung", "lembar": "lembar", "batang": "batang", "kaleng": "kaleng", "potong": "potong", "ekor": "ekor",
    "ikat": "ikat", "bungkus": "bungkus", "sachet": "bungkus", "tangkai": "tangkai", "iris": "iris",
}
NUM_WORDS = {
    "setengah": 0.5, "seperempat": 0.25, "sebuah": 1, "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6,
    "tujuh": 7, "delapan": 8, "sembilan": 9, "sepuluh": 10, "sebutir": 1, "sesiung": 1, "sepotong": 1, "seekor": 1,
}
COUNTRY_ALIASES: dict[str, str | list[str]] = {
    "italian": "Italia", "italy": "Italia", "japanese": "Jepang", "japan": "Jepang",
    "indonesian": "Indonesia", "nusantara": "Indonesia", "indo": "Indonesia",
    "chinese": "Cina", "china": "Cina", "tiongkok": "Cina",
    "india": "India", "indian": "India", "mexican": "Meksiko", "mexico": "Meksiko",
    "thai": "Thailand", "korean": "Korea", "korea": "Korea",
    "spanish": "Spanyol", "spain": "Spanyol", "british": "Inggris", "english": "Inggris", "inggris": "Inggris",
    "american": "Amerika", "usa": "Amerika", "filipina": "Filipina", "philippines": "Filipina",
    "greek": "Yunani", "turkish": "Turki", "vietnam": "Vietnam", "vietnamese": "Vietnam",
    "malaysia": "Malaysia", "malaysian": "Malaysia", "belanda": "Belanda", "dutch": "Belanda",
    "rusia": "Rusia", "russian": "Rusia", "maroko": "Maroko", "moroccan": "Maroko",
    "mesir": "Mesir", "egyptian": "Mesir", "irlandia": "Irlandia", "irish": "Irlandia",
    "portugal": "Portugal", "jamaika": "Jamaika", "polandia": "Polandia",
    "western": ["Eropa", "Amerika"], "barat": ["Eropa", "Amerika"],
    "arab": ["Mesir", "Maroko", "Tunisia", "Turki"], "timur tengah": ["Mesir", "Maroko", "Tunisia", "Turki"],
    "asian": "Asia",
}
DIET_WORDS = {
    "vegetarian": ("vegetarian", "vegetarisme", "tanpa daging", "nabati", "veggie"),
    "vegan": ("vegan",),
    "halal": ("halal",),
    "pescatarian": ("pescatarian", "pescetarian"),
}
NEG_TRIGGER = re.compile(
    r"\b(?:tanpa|bebas|alergi(?:\s+(?:sama|terhadap|dengan))?|alergik|intoleran(?:\s+terhadap)?|"
    r"pantang(?:an)?|hindari|menghindari|dilarang(?:\s+(?:makan|minum|pakai|pake))?|"
    r"jangan(?:\s+(?:rekomendasikan|kasih|beri|berikan|sarankan|tampilkan|masukkan|pakai|pake|pakek|ada))?(?:\s+(?:resep|makanan|masakan|menu))?(?:\s+yang)?(?:\s+(?:mengandung|ngandung|pakai|pake|berbahan|ada))?|"
    r"(?:tidak|nggak|ngga|gak|ga|enggak|tdk|tak)\s+(?:usah\s+|mau\s+|boleh\s+|bisa\s+|dapat\s+)?(?:pakai|pake|pakek|ada|punya|makan|minum|konsumsi|suka|doyan|mengandung|ngandung|pengen|mau|ingin)|"
    r"(?:tidak|nggak|ngga|gak|ga|enggak|tdk|tak)\s+(?:boleh|bisa|dapat)(?:\s+(?:makan|minum|konsumsi|pakai|pake))?|"
    r"(?:gabisa|gakbisa|nggabisa|nggakbisa|gaboleh|gakboleh|nggakboleh|gboleh|gbs|gblh|gamakan|gakmakan|gapunya|gakpunya|nggakpunya|gasuka|gaksuka|nggaksuka)(?:\s+(?:makan|minum|konsumsi|pakai|pake))?|"
    r"kurang\s+suka|lagi\s+diet|sedang\s+diet|diet|anti)\s+"
)
NEG_CUT = re.compile(
    r"[.?!;]|\b(?:tapi|tetapi|namun|pakai|pake|pakek|dengan|yang|untuk|buat|supaya|karena|lalu|terus|dan (?:aku|saya|ada|punya)|tolong|please|min|kak|dong|deh|nih|ya)\b|\b(?:dalam|di)\s+rekomendasi"
)
NON_NOUN_NYA = {
    "hanya", "punya", "lainnya", "biasanya", "sebenarnya", "akhirnya", "tentunya", "misalnya",
    "rasanya", "caranya", "buatnya", "bikinnya", "masaknya", "gantinya", "sisanya", "sebaiknya",
    "sebelumnya", "berikutnya", "selanjutnya", "keduanya", "pertamanya", "ketiganya", "semuanya",
}


class RuleExtractor:
    def __init__(self, rec: Recommender):
        self.rec = rec
        nrec = dict(zip(rec.vocab.ingredient, rec.vocab.n_recipes))
        names: dict[str, str] = {}
        for _, n in rec.names.items():
            nm = re.sub(r"\s+", " ", re.sub(r"[^a-z\s]", " ", re.sub(r"\s+\d{3,}$", "", n))).strip()
            if len(nm) < 5 or (" " not in nm and nrec.get(nm, 0) >= 25):
                continue
            names.setdefault(nm, nm)
        self.name_list = sorted(names, key=len, reverse=True)
        hyphen_space = [k for k in self.rec._hyphen_map if k not in self.rec.vocab_set]
        self._cand_ings = sorted(
            list(dict.fromkeys(
                list(self.rec.vocab_list)
                + hyphen_space
                + [a for a in ALIASES if a not in self.rec.vocab_set]
            )),
            key=len,
            reverse=True,
        )

    def _strip_nya(self, text: str) -> str:
        """Ubah akhiran '-nya' pada kata bahan (mis. 'susunya' -> 'susu', 'sapinya' -> 'sapi')."""
        tokens = []
        for w in text.split():
            if len(w) >= 5 and w.endswith("nya") and w not in NON_NOUN_NYA:
                base = w[:-3]
                if base in self.rec.vocab_set or base in ALIASES or len(base) >= 3:
                    tokens.append(base)
                    continue
            tokens.append(w)
        return " ".join(tokens)

    def _dish_spans(self, low: str) -> tuple[list[tuple[int, int, str]], str]:
        t = " " + re.sub(r"[^a-z\s]", " ", low) + " "
        t = re.sub(r"\s+", " ", t)
        spans, taken = [], [False] * len(t)
        for nm in self.name_list:
            for m in re.finditer(rf"(?<=\s){re.escape(nm)}(?=\s)", t):
                if not any(taken[m.start():m.end()]):
                    for i in range(m.start(), m.end()):
                        taken[i] = True
                    spans.append((m.start(), m.end(), nm))
        return spans, t

    def _ingredients_in(self, text: str) -> list[str]:
        t = re.sub(r"[^a-z\s]", " ", text.lower().replace("-", " "))
        t = re.sub(r"\b(?:mau|ingin|pengen|biar|supaya|tidak|nggak|gak|ga|belum|kurang)\s+tahu\b", " ", t)
        t = re.sub(r"\b(?:bumbu|bumbunya|rempah|rempahnya)\b(?!\s+(?:dapur|kari|rendang|bubuk|halus))", " ", t)
        t = self._strip_nya(t)
        t = " " + re.sub(r"\s+", " ", t).strip() + " "
        found: list[tuple[int, str]] = []
        taken = [False] * len(t)
        for ing in self._cand_ings:
            surf = ing.replace("-", " ")
            if len(surf) < 3:
                continue
            for m in re.finditer(rf"(?<=\s){re.escape(surf)}(?=\s)", t):
                if not any(taken[m.start():m.end()]):
                    for i in range(m.start(), m.end()):
                        taken[i] = True
                    found.append((m.start(), ing))
        found.sort()
        out = []
        for _, ing in found:
            n = self.rec.normalize(ing)
            if n and n not in out:
                out.append(n)
        return out

    def _quantity_for(self, text: str, ing_surface: str) -> tuple[float | None, str | None]:
        units = "|".join(sorted((re.escape(u) for u in UNIT_ALIASES), key=len, reverse=True))
        nums = "|".join(NUM_WORDS)
        m = re.search(
            rf"(\d+(?:[.,]\d+)?|\d+/\d+|{nums})\s*({units})?\s+(?:buah\s+|butir\s+|siung\s+|lembar\s+|batang\s+)?{re.escape(ing_surface)}",
            text.lower(),
        )
        if not m:
            return None, None
        raw, unit = m.group(1), m.group(2)
        if raw in NUM_WORDS:
            val = float(NUM_WORDS[raw])
        elif "/" in raw:
            a, b = raw.split("/")
            val = float(a) / float(b)
        else:
            val = float(raw.replace(",", "."))
        return val, UNIT_ALIASES.get(unit) if unit else None

    def _mask_ingredients(self, low: str, names: list[str]) -> str:
        """Buang nama bahan dari kalimat sebelum mendeteksi preferensi ('kecap manis' bukan 'makanan manis')."""
        out = low
        for n in names:
            for surf in [n] + [a for a, v in ALIASES.items() if v == n]:
                out = re.sub(rf"\b{re.escape(surf)}(?:nya)?\b", " ", out)
        return out

    def _clean_for_dish_lookup(self, text: str, countries: list[str], diets: list[str], prefs: list[str]) -> str:
        """Hapus kata negara, diet, dan preferensi sebelum fallback pencarian nama resep."""
        low = " " + re.sub(r"[^a-z0-9\s]", " ", text.lower()) + " "
        for c in countries + self.rec.countries + self.rec.regions + list(COUNTRY_ALIASES):
            low = re.sub(rf"\b{re.escape(c.lower())}\b", " ", low)
        for d_words in DIET_WORDS.values():
            for w in d_words:
                low = re.sub(rf"\b{re.escape(w)}\b", " ", low)
        for p_words in PREF_WORDS.values():
            for pat in p_words:
                low = re.sub(pat, " ", low)
        return re.sub(r"\s+", " ", low).strip()

    def extract(self, text: str) -> EntityExtraction:
        from .dietary import detect_content_question, extract_restriction_terms_from_clause

        low = text.lower()
        excluded: list[str] = []
        positive_text = low

        # Pertanyaan kandungan ("Sup asam pedas mengandung babi ngga?"): jangan masukkan bahan yang ditanyakan ke bahan dimiliki/dikecualikan
        cq = detect_content_question(text, self.rec)
        if cq is not None:
            return EntityExtraction(
                bahan=[],
                bahan_dikecualikan=[],
                nama_resep=cq.get("dish_query"),
                negara=[],
                diet=[],
                preferensi=[],
                referensi="resep_terakhir" if cq.get("refers_active") else "tidak_ada",
                nomor_resep=None,
            )

        for m in list(NEG_TRIGGER.finditer(low)):
            rest = low[m.end():]
            cut = NEG_CUT.search(rest)
            clause = rest[:cut.start()] if cut else rest
            if re.match(r"^\s*(?:terlalu\s+)?(?:pedas|manis|asin|ribet|lama)\b", clause):
                continue
            found = self._ingredients_in(clause)
            for term in extract_restriction_terms_from_clause(clause, self.rec):
                if term not in found:
                    found.append(term)
            if re.search(r"\b(susu|laktosa|dairy|susunya)\b", clause) and "susu" not in found:
                found.append("susu")
            for n in found:
                if n not in excluded:
                    excluded.append(n)
            positive_text = positive_text.replace(m.group(0) + clause, " ", 1)
        spans, tmask = self._dish_spans(positive_text)
        dish = None
        if spans:
            dish = max(spans, key=lambda x: x[1] - x[0])[2]
            chars = list(tmask)
            for st, en, _ in spans:
                for i in range(st, en):
                    chars[i] = " "
            positive_text = "".join(chars)
        if re.search(r"\b(ganti|gantinya|pengganti|diganti|substitusi|pakai apa|pake apa)\b", low):
            # "tidak ada X, gantinya apa?": X adalah bahan target pengganti, bukan pantangan
            positive_text += " " + " ".join(excluded)
            excluded = []
        names = [n for n in self._ingredients_in(positive_text) if n not in excluded]
        bahan = []
        norm_pos = self._strip_nya(re.sub(r"[^a-z0-9.,/\s]", " ", positive_text))
        for n in names:
            surfaces = [n] + [a for a, v in ALIASES.items() if v == n]
            q = (None, None)
            for s_ in surfaces:
                q = self._quantity_for(norm_pos, s_)
                if q[0] is not None:
                    break
            bahan.append(Bahan(nama=n, jumlah=q[0], satuan=q[1]))

        negara: list[str] = []
        valid_places = set(self.rec.countries + self.rec.regions)
        for c in self.rec.countries + self.rec.regions:
            if re.search(rf"\b{re.escape(c.lower())}\b", low) and c not in negara:
                negara.append(c)
        for k, v in COUNTRY_ALIASES.items():
            if re.search(rf"\b{re.escape(k)}\b", low):
                vals = v if isinstance(v, list) else [v]
                for item in vals:
                    if item in valid_places and item not in negara:
                        negara.append(item)

        diet = [d for d, words in DIET_WORDS.items() if any(re.search(rf"\b{re.escape(w)}\b", low) for w in words)]
        prefs = detect_prefs(self._mask_ingredients(low, names + excluded))

        ref, nomor = "tidak_ada", None
        m = re.search(
            r"\b(?:yang|resep|nomor|no\.?|ke)\s*(pertama|kedua|ketiga|keempat|kelima|satu|dua|tiga|1|2|3|4|5)\b",
            low,
        )
        order = {"pertama": 1, "kedua": 2, "ketiga": 3, "keempat": 4, "kelima": 5, "satu": 1, "dua": 2, "tiga": 3}
        if m:
            v = m.group(1)
            nomor = order.get(v) or int(v)
            ref = "resep_ke_n"
        elif re.search(r"\b(itu|tadi|tersebut|barusan|yang tadi|resep ini|yang ini|masakan ini|menu ini)\b", low):
            ref = "resep_terakhir"

        nama = dish
        if nama is None and not bahan and re.search(r"\b(resep|cara (?:membuat|bikin|masak)|bikin|membuat|masak)\b", low):
            cleaned = self._clean_for_dish_lookup(positive_text, negara, diet, prefs)
            if cleaned:
                hits = self.rec.find_by_name(cleaned, top_k=1)
                if hits and hits[0][1] >= 0.9:
                    nama = re.sub(r"\s+\d{3,}$", "", self.rec.recipes.loc[hits[0][0]].recipe_name_bersih)

        return EntityExtraction(
            bahan=bahan,
            bahan_dikecualikan=excluded,
            nama_resep=nama,
            negara=negara,
            diet=diet,
            preferensi=prefs,
            referensi=ref,
            nomor_resep=nomor,
        )


def validate(ent: EntityExtraction, rec: Recommender) -> EntityExtraction:
    """Rapikan hasil Gemini: normalisasi nama bahan ke kosakata, satuan baku, negara sesuai dataset."""
    bahan, seen = [], set()
    for b in ent.bahan:
        n = rec.normalize(b.nama) or b.nama.strip().lower()
        if n in seen or not n:
            continue
        seen.add(n)
        unit = UNIT_ALIASES.get((b.satuan or "").lower().replace("_", " "), None) or (
            b.satuan if b.satuan in UNIT_ALIASES.values() else None
        )
        bahan.append(Bahan(nama=n, jumlah=b.jumlah, satuan=unit))
    from .dietary import canonicalize_restriction_term

    excl = []
    for e in ent.bahan_dikecualikan:
        e = e.strip().lower()
        n = canonicalize_restriction_term(e, rec) or (e if e in rec.DAIRY_TERMS else (rec.normalize(e) or e))
        if n and n not in excl and n not in seen:
            excl.append(n)
    place = {c.lower(): c for c in rec.countries + rec.regions}
    negara = []
    for c in ent.negara:
        cl = c.strip().lower()
        if cl in place and place[cl] not in negara:
            negara.append(place[cl])
        elif cl in COUNTRY_ALIASES:
            mapped = COUNTRY_ALIASES[cl]
            for item in (mapped if isinstance(mapped, list) else [mapped]):
                if item in place.values() and item not in negara:
                    negara.append(item)
    nama = ent.nama_resep.strip() if ent.nama_resep and ent.nama_resep.strip() else None
    return EntityExtraction(
        bahan=bahan,
        bahan_dikecualikan=excl,
        nama_resep=nama,
        negara=negara,
        diet=ent.diet,
        preferensi=ent.preferensi,
        referensi=ent.referensi,
        nomor_resep=ent.nomor_resep,
        intent_hint=ent.intent_hint,
    )
