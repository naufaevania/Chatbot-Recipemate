"""Dietary Restriction Awareness: pengenalan pantangan, manajemen profil sesi, audit seluruh bahan resep, & validasi akhir."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

RestrictionCategory = Literal["alergi", "pantangan", "tidak_suka", "diet"]
VerificationStatus = Literal["terverifikasi", "belum_terverifikasi", "ditolak"]


def _wp(words: str) -> re.Pattern:
    return re.compile(r"(?<![a-z])(?:" + words + r")(?![a-z])", re.IGNORECASE)


_FISH = (
    "ikan|salmon|tuna|sarden|teri|tongkol|cakalang|tenggiri|kakap|kerapu|lele|patin|gabus|nila|baronang|"
    "bonito|katsuobushi|dashi|worcestershire|kimchi|caviar|masago|surimi|anchovy|cod|kod"
)
_SHELLFISH = (
    "udang|ebi|terasi|petis|cumi|cumi-cumi|gurita|kerang|remis|tiram|kepiting|lobster|scallop|siput|"
    "teripang|belut|calamari|makanan laut|seafood|prawn|shrimp"
)

# Kelompok pantangan menyeluruh: nama bahan, sinonim, bahan turunan/olahan pasti, pengecualian aman,
# serta pola bahan komposit/olahan yang komposisinya belum dapat dipastikan dari dataset.
RESTRICTION_GROUPS: dict[str, dict] = {
    "babi": {
        "label": "babi",
        "aliases": [
            "babi", "daging babi", "pork", "bacon", "ham", "pancetta", "prosciutto",
            "chorizo", "salami", "pepperoni", "lard", "lemak babi", "guanciale", "jamon", "b2",
        ],
        "pattern": _wp(
            r"babi|pork|bacon|ham|pancetta|prosciutto|chorizo|salami|pepperoni|lard|guanciale|jamon|"
            r"char\s*siu|chashu|tonkatsu|sosis\s+babi|sosis\s+italia|sosis\s+chorizo|sosis\s+adas\s+italia|"
            r"kaki\s+babi|perut\s+babi|bahu\s+babi|iga\s+babi|tenderloin\s+babi"
        ),
        "subcategories": set(),
        "safe": _wp(r"bacon\s+vegetarian|ham\s+vegetarian|sosis\s+vegetarian|sosis\s+ayam|sosis\s+sapi|babi\s+vegetarian"),
        "uncertain_pattern": _wp(
            r"sosis(?!\s+(?:ayam|sapi|vegetarian|babi|italia|chorizo|adas))|"
            r"kaldu(?!\s+(?:ayam|sapi|ikan|sayur|sayuran|jamur|dashi|udang))|"
            r"gelatin|saus\s+hoisin|saus\s+bbq|bumbu\s+instan|kulit\s+pangsit|pangsit|saus\s+xo"
        ),
    },
    "alkohol": {
        "label": "alkohol",
        "aliases": [
            "alkohol", "alcohol", "minuman keras", "miras", "wine", "bir", "beer", "rum",
            "brandy", "sake", "mirin", "wiski", "whisky", "whiskey", "vodka", "tequila",
            "sherry", "cognac", "vermouth", "liker", "liqueur", "arak", "anggur masak",
            "anggur merah", "anggur putih", "anggur beras", "anggur shaoxing",
        ],
        "pattern": _wp(
            r"alkohol|alcohol|wine|anggur\s+(?:merah|putih|beras|sherry|shaoxing|port|madeira|burgundy|rioja|masak)|"
            r"bir|beer|rum|brandy|sake|mirin|wiski|whisky|whiskey|vodka|tequila|sherry|cognac|vermouth|"
            r"liker|liqueur|amaretto|bourbon|gin|arak|marsala|prosecco|champagne|cider|ale|stout|lager"
        ),
        "subcategories": set(),
        "safe": _wp(r"cuka\s+anggur|cuka\s+sari|anggur\s+hijau|minyak\s+biji\s+anggur|jus\s+anggur|sari\s+apel(?!\s+keras)|daun\s+anggur"),
        "uncertain_pattern": _wp(
            r"cuka\s+anggur|ekstrak\s+vanil|pasta\s+vanil|saus\s+worcestershire|saus\s+teriyaki|saus\s+hoisin|kecap\s+jepang"
        ),
    },
    "udang": {
        "label": "udang",
        "aliases": ["udang", "shrimp", "prawn", "prawns", "ebi", "terasi", "petis", "petis udang"],
        "pattern": _wp(r"udang|shrimp|prawn|prawns|ebi|terasi|petis|krill"),
        "subcategories": {"SEA_CRUST"},
        "safe": _wp(r"kerupuk\s+ikan|kerupuk\s+tapioka"),
        "uncertain_pattern": _wp(
            r"saus\s+ikan|kecap\s+ikan|saus\s+tiram|pasta\s+kari|sambal\s+terasi|kimchi|kerupuk|saus\s+xo|bumbu\s+seafood"
        ),
    },
    "seafood": {
        "label": "seafood",
        "aliases": ["seafood", "makanan laut", "hasil laut", "boga bahari"],
        "pattern": _wp(_FISH + "|" + _SHELLFISH),
        "subcategories": {"SEA_FISH", "SEA_CRUST", "SEA_CEPH", "SEA_SHELL"},
        "safe": _wp(r"jamur\s+tiram|jamur\s+tiram\s+raja|pasta\s+kerang"),
        "uncertain_pattern": _wp(
            r"pasta\s+kari|saus\s+hoisin|sambal\s+oelek|bumbu\s+tom\s+yum|kaldu(?!\s+(?:ayam|sapi|sayur|sayuran|jamur))"
        ),
    },
    "ikan": {
        "label": "ikan",
        "aliases": ["ikan", "fish"],
        "pattern": _wp(_FISH),
        "subcategories": {"SEA_FISH"},
        "safe": None,
        "uncertain_pattern": _wp(r"pasta\s+kari|saus\s+tiram|bumbu\s+tom\s+yum"),
    },
    "kacang": {
        "label": "kacang",
        "aliases": [
            "kacang", "kacang-kacangan", "kacang tanah", "nut", "nuts", "peanut", "peanuts",
            "almond", "mete", "kenari", "pistachio", "hazelnut", "pecan", "macadamia",
        ],
        "pattern": _wp(
            r"kacang|almond|kenari|pecan|pistachio|hazelnut|macadamia|mete|marzipan|amaretto|"
            r"pesto|oncom|peanut|walnut|cashew"
        ),
        "subcategories": {"NUT_TREE"},
        "safe": None,
        "uncertain_pattern": _wp(
            r"pasta\s+kari|saus\s+tiram|saus\s+hoisin|saus\s+ikan|saus\s+cabai|saus\s+salad|dressing|"
            r"bumbu\s+kari|bumbu\s+rujak|bumbu\s+sate|saus\s+bbq|sambal\s+oelek|cokelat|biskuit|granola|roti|kecap\s+manis"
        ),
    },
    "susu": {
        "label": "susu",
        "aliases": ["susu", "dairy", "produk susu", "olahan susu", "laktosa", "milk"],
        "pattern": _wp(
            r"susu|keju|krim|mentega|yogurt|ghee|samin|buttermilk|creme|mascarpone|ricotta|"
            r"parmesan|mozzarella|pecorino|paneer|khoya|margarin|custard|gelato|es\s+krim|"
            r"dulce\s+de\s+leche|whey|kefir|dadih|cokelat\s+putih|karamel|pesto|butter"
        ),
        "subcategories": {"DAI_BUTTER", "DAI_CHEESE", "DAI_MILK", "DAI_YOGURT"},
        "safe": _wp(
            r"susu\s+kedelai|susu\s+almond|krim\s+kelapa|krim\s+kelapa\s+kental|krim\s+tartar|mentega\s+putih|"
            r"mentega\s+vegan|mentega\s+kacang|kacang\s+mentega|alpukat\s+mentega|selada\s+mentega|selai\s+kacang\s+krim"
        ),
        "uncertain_pattern": _wp(
            r"roti|baguette|biskuit|cokelat(?!\s+putih)|saus\s+krim|pasta\s+kari|bumbu\s+instan|kulit\s+pangsit"
        ),
    },
    "telur": {
        "label": "telur",
        "aliases": ["telur", "telor", "egg", "eggs"],
        "pattern": _wp(r"telur|mayones|meringue|custard|egg"),
        "subcategories": {"DAI_EGG"},
        "safe": _wp(r"telur\s+rami|telur\s+ikan|telur\s+ikan\s+smelt|mayones\s+vegan"),
        "uncertain_pattern": _wp(
            r"kulit\s+pangsit|pangsit|pasta(?!\s+(?:tomat|kari|cabai|asam|miso|wijen))|roti|biskuit|kue|dressing"
        ),
    },
    "gluten": {
        "label": "gluten",
        "aliases": ["gluten", "gandum", "terigu", "tepung terigu"],
        "pattern": _wp(
            r"terigu|gandum|roti|pasta|spaghetti|makaroni|mi|mie|udon|ramen|lasagna|puff\s+pastry|"
            r"biskuit|baguette|tortilla|kulit\s+pangsit|remah\s+roti|tepung\s+roti|panko|couscous|barley|rye|seitan"
        ),
        "subcategories": set(),
        "safe": _wp(
            r"mi\s+beras|bihun|tepung\s+beras|tepung\s+jagung|tepung\s+maizena|tepung\s+tapioka|"
            r"pasta\s+tomat|pasta\s+kari|pasta\s+cabai|pasta\s+asam|pasta\s+miso|pasta\s+wijen"
        ),
        "uncertain_pattern": _wp(
            r"kecap\s+asin|kecap\s+manis|saus\s+tiram|saus\s+hoisin|saus\s+worcestershire|saus\s+teriyaki|kaldu|bumbu\s+instan"
        ),
    },
}

ALIAS_TO_GROUP: dict[str, str] = {
    alias.lower(): group
    for group, info in RESTRICTION_GROUPS.items()
    for alias in info["aliases"]
}
SORTED_GROUP_ALIASES = sorted(ALIAS_TO_GROUP.keys(), key=len, reverse=True)

SAUCE_SEASONING_RE = _wp(
    r"saus|kecap|sambal|pasta\s+kari|pasta\s+cabai|pasta\s+asam|pasta\s+miso|bumbu|dressing|vinaigrette|cuka|minyak|garam|gula|lada|merica|terasi|petis"
)
BROTH_PROCESSED_RE = _wp(
    r"kaldu|sosis|bacon|ham|pancetta|prosciutto|chorizo|salami|pepperoni|kulit\s+pangsit|pangsit|roti|baguette|biskuit|pasta|mi|mie|keju|mentega|margarin|krim|yogurt|gelatin|mayones|cokelat"
)


@dataclass
class DietaryRestriction:
    term: str
    category: RestrictionCategory
    raw_phrase: str | None = None
    # False untuk filter sementara pada satu permintaan ("resep tanpa susu", "cari resep vegetarian").
    # Hanya pernyataan eksplisit (alergi, tidak boleh makan, "aku vegetarian") yang disimpan di profil sesi.
    persistent: bool = True


@dataclass
class DietaryUpdate:
    additions: list[DietaryRestriction] = field(default_factory=list)
    removals: list[str] = field(default_factory=list)
    clear_all: bool = False
    is_explicit_update: bool = False


@dataclass
class IngredientCheckItem:
    ingredient: str
    raw: str
    role: str
    section: str  # utama | tambahan | bumbu_saus | kaldu_olahan | opsional | nama_resep
    optional: bool
    reason: str
    restriction: str


@dataclass
class RecipeDietaryAudit:
    recipe_key: int
    allowed: bool
    status: VerificationStatus
    checked_count: int
    violated: list[IngredientCheckItem] = field(default_factory=list)
    unverified: list[IngredientCheckItem] = field(default_factory=list)
    breakdown: dict[str, list[str]] = field(default_factory=dict)

    def notes(self) -> list[str]:
        notes: list[str] = []
        if self.violated:
            names = ", ".join(dict.fromkeys(v.ingredient for v in self.violated[:4]))
            notes.append(f"Mengandung bahan terlarang: {names}")
        if self.unverified:
            names = ", ".join(dict.fromkeys(u.ingredient for u in self.unverified[:4]))
            notes.append(f"Belum terverifikasi (bahan olahan/saus perlu cek label): {names}")
        return notes


def canonicalize_restriction_term(raw: str, rec=None) -> str | None:
    """Normalisasi istilah pantangan ke nama kelompok baku ('babi', 'alkohol', 'kacang', ...) atau bahan kosakata."""
    t = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\-\s]", " ", str(raw).lower())).strip()
    t = re.sub(
        r"^(?:makanan|masakan|menu|hidangan|minuman|bahan|produk|olahan|yang|yg|mengandung|ngandung|berbahan|pakai|pake|dari|ada)\s+",
        "",
        t,
    ).strip()
    if not t:
        return None
    if t in ALIAS_TO_GROUP:
        return ALIAS_TO_GROUP[t]
    for alias in SORTED_GROUP_ALIASES:
        if re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", t):
            # Jangan menimpa bahan spesifik yang sudah punya makna tersendiri (mis. 'santan' bukan 'susu')
            if alias == "kacang" and t in {"kacang panjang", "kacang hijau", "kacang merah", "kacang polong", "kacang kapri"}:
                break
            return ALIAS_TO_GROUP[alias]
    if rec is not None:
        n = rec.normalize(t)
        if n:
            return ALIAS_TO_GROUP.get(n, n)
    return t


def extract_restriction_terms_from_clause(clause: str, rec=None) -> list[str]:
    """Ekstrak satu atau lebih istilah pantangan dari sebuah klausa larangan (termasuk istilah kelompok non-kosakata)."""
    low = " " + re.sub(r"[^a-z0-9\-\s]", " ", clause.lower()) + " "
    low = re.sub(r"\s+", " ", low)
    found: list[tuple[int, str]] = []
    taken = [False] * len(low)

    # 1. Tangkap kelompok pantangan (babi, alkohol, seafood, makanan laut, produk susu, kacang, gluten, udang, ...)
    for alias in SORTED_GROUP_ALIASES:
        for m in re.finditer(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", low):
            if not any(taken[m.start():m.end()]):
                # Cek jangan sampai menangkap 'kacang panjang' sebagai grup 'kacang' kalau bukan alergi kacang
                after = low[m.end():m.end() + 12].strip()
                if alias == "kacang" and after.startswith(("panjang", "hijau", "merah", "polong", "kapri")):
                    continue
                for i in range(m.start(), m.end()):
                    taken[i] = True
                found.append((m.start(), ALIAS_TO_GROUP[alias]))

    # 2. Tangkap bahan spesifik lain dari kosakata dataset (mis. santan, terong, bawang putih, cabai)
    if rec is not None:
        from .recommender import ALIASES

        cand_ings = sorted(
            list(rec.vocab_list) + [a for a in ALIASES if a not in rec.vocab_set],
            key=len,
            reverse=True,
        )
        for ing in cand_ings:
            if len(ing) < 3:
                continue
            for m in re.finditer(rf"(?<![a-z]){re.escape(ing)}(?![a-z])", low):
                if not any(taken[m.start():m.end()]):
                    for i in range(m.start(), m.end()):
                        taken[i] = True
                    norm = rec.normalize(ing) or ing
                    found.append((m.start(), ALIAS_TO_GROUP.get(norm, norm)))

    found.sort(key=lambda x: x[0])
    out: list[str] = []
    for _, term in found:
        if term not in out:
            out.append(term)
    return out


# ------------------------------------------------------------------ Deteksi pertanyaan kandungan bahan
CONTENT_Q_CUE = re.compile(
    r"\b(?:mengandung|ngandung|kandungannya|berbahan|pakai|pake|pakek|ada)\b",
    re.IGNORECASE,
)
QUESTION_SIGNAL = re.compile(
    r"\?|\b(?:apakah|beneran|memang)\b|^\s*apa\b|\b(?:ngga|nggak|nggaa|gak|ga|tidak|enggak|engga|kah)\s*[?.!]*$",
    re.IGNORECASE,
)
SUB_EXCLUDE_RE = re.compile(
    r"\b(?:ganti|gantinya|pengganti|diganti|substitusi|tukar|ditukar|pakai\s+apa|pake\s+apa)\b",
    re.IGNORECASE,
)
SEARCH_ASK_RE = re.compile(
    r"\b(?:rekomendasi|rekomendasikan|carikan|cari|kasih\s+resep|minta\s+resep|berikan\s+resep|resep\s+tanpa|"
    r"masak\s+apa|bisa\s+masak|punya|tidak\s+boleh|nggak\s+boleh|gak\s+boleh|ga\s+boleh|gaboleh|"
    r"tidak\s+bisa|nggak\s+bisa|gak\s+bisa|ga\s+bisa|gabisa|alergi|pantang|hindari)\b",
    re.IGNORECASE,
)


def detect_content_question(text: str, rec) -> dict | None:
    """Deteksi pertanyaan seperti 'Sup asam pedas mengandung babi ngga?' tanpa menjadikannya pantangan atau pencarian."""
    raw = text.strip()
    low = raw.lower()
    if SUB_EXCLUDE_RE.search(low) or SEARCH_ASK_RE.search(low):
        return None
    if not CONTENT_Q_CUE.search(low) or not QUESTION_SIGNAL.search(low):
        return None

    # Jangan tangkap pertanyaan takaran ("berapa gram ..."), bahan umum ("bahan-bahannya apa saja?"), atau cara masak
    if re.search(r"\b(?:berapa|takaran|cara\s+(?:masak|buat|bikin)|langkah|bahannya\s+apa|bahan-bahannya)\b", low):
        return None

    dish_part: str | None = None
    ing_part: str | None = None

    # Pola 1: "[apakah] <masakan> mengandung/pakai/ada <bahan> [ngga/tidak]?"
    m1 = re.search(
        r"^(?:apakah\s+|apa\s+)?(?P<dish>.+?)\s+(?:itu\s+)?(?:mengandung|ngandung|berbahan|memakai|menggunakan|pakai|pake|pakek|ada)\s+(?P<ing>.+?)(?:\s+(?:ngga|nggak|gak|ga|tidak|enggak|engga|kah|ya|sih|nih|dong))*[\s?!.]*$",
        low,
    )
    # Pola 2: "[apakah] ada/mengandung <bahan> [ngga] di/pada/dalam <masakan>?"
    m2 = re.search(
        r"^(?:apakah\s+|apa\s+)?(?:ada|mengandung|ngandung|pakai|pake)\s+(?P<ing>.+?)(?:\s+(?:ngga|nggak|gak|ga|tidak|enggak|kah))?\s+(?:di|pada|dalam)\s+(?P<dish>.+?)[\s?!.]*$",
        low,
    )

    if m2:
        dish_part = m2.group("dish").strip()
        ing_part = m2.group("ing").strip()
    elif m1:
        dish_part = m1.group("dish").strip()
        ing_part = m1.group("ing").strip()
    else:
        return None

    queried_terms = extract_restriction_terms_from_clause(ing_part, rec)
    if not queried_terms:
        return None

    # Bersihkan dish_part dari kata sapaan / penunjuk resep aktif
    dish_clean = re.sub(r"^(?:kalau|kalo|di|pada|dalam|resep|masakan|makanan|menu|hidangan)\s+", "", dish_part).strip()
    refers_active = bool(re.search(r"\b(?:ini|itu|tadi|tersebut|barusan|yang ini|yang itu|resep ini|resep itu)\b", dish_part))
    if refers_active:
        dish_clean = ""

    return {
        "dish_query": dish_clean or None,
        "refers_active": refers_active,
        "queried_terms": queried_terms,
    }


# ------------------------------------------------------------------ Deteksi pernyataan & pembaruan pantangan
REMOVE_ALL_RE = re.compile(
    r"\b(?:hapus|hilangkan|reset|kosongkan|abaikan|batalkan|cabut)\s+(?:semua\s+)?(?:pantangan|alergi|larangan|batasan|diet)\b|"
    r"\b(?:boleh|bisa)\s+(?:pakai|pake|makan)\s+semua\b|"
    r"\b(?:tidak|nggak|gak|ga)\s+(?:ada\s+)?(?:alergi|pantangan)\s+lagi\b",
    re.IGNORECASE,
)

REMOVE_SPECIFIC_RE = re.compile(
    r"\b(?:"
    r"(?:hapus|hilangkan|batalkan|cabut|abaikan)\s+(?:pantangan|alergi|larangan|batasan)?\s*|"
    r"(?:sudah|udah|sekarang|skrg)\s+(?:boleh|bisa)\s+(?:makan|pakai|pake|konsumsi)\s+|"
    r"(?:aku|saya|gue|gw)?\s*(?:tidak|nggak|gak|ga|sudah\s+tidak|udah\s+gak|udah\s+nggak)\s+(?:alergi|pantang|menghindari)\s+"
    r")(?P<clause>[^.?!;]+)",
    re.IGNORECASE,
)

RESTRICTION_CLAUSE_RULES: list[tuple[RestrictionCategory, re.Pattern]] = [
    (
        "alergi",
        re.compile(
            r"\b(?:alergi(?:\s+(?:sama|terhadap|dengan))?|alergik|intoleran(?:\s+terhadap)?)\s+(?P<clause>[^.?!;]+)",
            re.IGNORECASE,
        ),
    ),
    (
        "tidak_suka",
        re.compile(
            r"\b(?:(?:tidak|nggak|ngga|gak|ga|enggak|tdk|kurang)\s+(?:suka|doyan)|gasuka|gaksuka|nggaksuka|benci)\s+"
            r"(?:makan\s+|makanan\s+(?:yang\s+)?(?:mengandung\s+|pakai\s+)?)?(?P<clause>[^.?!;]+)",
            re.IGNORECASE,
        ),
    ),
    (
        "pantangan",
        re.compile(
            r"\b(?:"
            r"(?:tidak|nggak|ngga|gak|ga|enggak|tdk|tak)\s+(?:usah\s+|mau\s+|boleh\s+|bisa\s+|dapat\s+)?(?:makan|minum|konsumsi|pakai|pake|pakek|ada|mengandung|ngandung)|"
            r"(?:tidak|nggak|ngga|gak|ga|enggak|tdk|tak)\s+(?:boleh|bisa|dapat)(?:\s+(?:makan|minum|konsumsi|pakai|pake))?|"
            r"(?:gabisa|gakbisa|nggabisa|nggakbisa|gaboleh|gakboleh|nggakboleh|gboleh|gbs|gblh|gamakan|gakmakan)(?:\s+(?:makan|minum|konsumsi|pakai|pake))?|"
            r"dilarang(?:\s+(?:makan|minum|pakai|pake))?|"
            r"jangan(?:\s+(?:rekomendasikan|kasih|beri|berikan|sarankan|tampilkan|masukkan|pakai|pake|pakek|ada))?(?:\s+(?:resep|makanan|masakan|menu))?(?:\s+yang)?(?:\s+(?:mengandung|ngandung|pakai|pake|berbahan|ada))?|"
            r"pantang(?:an)?|menghindari|hindari|tanpa|bebas|anti|lagi\s+diet|sedang\s+diet"
            r")\s+(?P<clause>[^.?!;]+)",
            re.IGNORECASE,
        ),
    ),
]

TRANSIENT_CLAUSE_RULES: list[tuple[RestrictionCategory, re.Pattern]] = []  # "tanpa/bebas X" tetap dicatat sebagai pantangan sesi (perilaku utama)

# Pernyataan diet pribadi ("aku vegetarian", "saya menjalani diet vegan"): hanya ini yang disimpan permanen di profil sesi.
PERSONAL_DIET_RE = re.compile(
    r"\b(?:aku|saya|kami|kita|gue|gw)\s+(?:(?:adalah|menjalani|ikut|sedang|lagi)\s+)?(?:diet\s+)?"
    r"(?:vegetarian|vegan|halal|pescatarian|pescetarian)\b|\b(?:lagi|sedang)\s+diet\s+(?:vegetarian|vegan|halal|pescatarian)\b",
    re.IGNORECASE,
)

CLAUSE_CUT_RE = re.compile(
    r"\b(?:tapi|tetapi|namun|punya|ada\s+di\s+kulkas|carikan|cari|rekomendasikan|rekomendasi|kasih\s+resep|minta\s+resep|"
    r"yang\s+(?:pedas|mudah|cepat|berkuah|goreng|manis|gampang)|untuk\s+hari|supaya|karena|tolong|please|dong|ya\b)\b",
    re.IGNORECASE,
)

DIET_TRIGGERS = {
    "vegetarian": _wp(r"vegetarian|vegetarisme|tanpa\s+daging|nabati|veggie"),
    "vegan": _wp(r"vegan"),
    "halal": _wp(r"halal"),
    "pescatarian": _wp(r"pescatarian|pescetarian"),
}

RECIPE_REQUEST_SIGNAL = re.compile(
    r"\b(?:rekomendasi|rekomendasikan|cari|carikan|minta|berikan|ingin\s+masak|mau\s+masak|pengen\s+masak|pengin\s+masak|"
    r"masak\s+apa|bisa\s+masak|bisa\s+buat|enaknya\s+(?:masak|jadi)|ide\s+masak|punya|ada\s+.+\s+di\s+kulkas|"
    r"resep\s+(?:tanpa|bebas|masakan|makanan|vegetarian|vegan|halal|pescatarian|yang)|"
    r"masakan\s+(?:halal|vegetarian|vegan|pedas|berkuah|jepang|italia|india|thailand|indonesia|cina|korea|meksiko))\b",
    re.IGNORECASE,
)


def extract_dietary_update(text: str, rec) -> DietaryUpdate:
    """Ekstrak penambahan atau penghapusan pantangan/alergi/diet dari pesan pengguna dengan kategori terpisah."""
    low = text.lower().strip()
    upd = DietaryUpdate()

    # Jangan ekstrak pantangan jika pesan adalah pertanyaan kandungan ("Sup asam pedas mengandung babi ngga?")
    # atau pertanyaan pengganti bahan ("tidak ada santan, gantinya apa?")
    if detect_content_question(text, rec) is not None:
        return upd
    if SUB_EXCLUDE_RE.search(low) or re.search(r"\b(?:pakai\s+apa|pake\s+apa)\b", low):
        return upd

    # 1. Penghapusan eksplisit: cek "semua" dulu, lalu penghapusan bahan spesifik, baru hapus seluruhnya jika tidak menyebut bahan
    if re.search(r"\bsemua\b", low) and REMOVE_ALL_RE.search(low):
        upd.clear_all = True
        upd.is_explicit_update = True
        return upd

    m_rem = REMOVE_SPECIFIC_RE.search(low)
    if m_rem:
        clause = re.sub(r"\blagi\b.*$", "", m_rem.group("clause")).strip()
        rem_terms = extract_restriction_terms_from_clause(clause, rec)
        for d, pat in DIET_TRIGGERS.items():
            if pat.search(clause) and d not in rem_terms:
                rem_terms.append(d)
        if rem_terms:
            upd.removals = rem_terms
            upd.is_explicit_update = True
            return upd

    if REMOVE_ALL_RE.search(low):
        upd.clear_all = True
        upd.is_explicit_update = True
        return upd

    # 2. Penambahan berdasarkan kategori
    seen_terms: set[str] = set()
    for cat, pat in RESTRICTION_CLAUSE_RULES:
        for m in pat.finditer(low):
            clause = m.group("clause")
            cut = CLAUSE_CUT_RE.search(clause)
            if cut:
                clause = clause[: cut.start()]
            # Jika klausa didahului "tidak pedas" / "tidak terlalu pedas", itu preferensi bukan pantangan bahan
            if re.match(r"^\s*(?:terlalu\s+)?(?:pedas|manis|asin|ribet|lama)\b", clause):
                continue
            terms = extract_restriction_terms_from_clause(clause, rec)
            for term in terms:
                if term not in seen_terms:
                    seen_terms.add(term)
                    upd.additions.append(DietaryRestriction(term=term, category=cat, raw_phrase=clause.strip()))

    for cat, pat in TRANSIENT_CLAUSE_RULES:
        for m in pat.finditer(low):
            clause = m.group("clause")
            cut = CLAUSE_CUT_RE.search(clause)
            if cut:
                clause = clause[: cut.start()]
            if re.match(r"^\s*(?:terlalu\s+)?(?:pedas|manis|asin|ribet|lama)\b", clause):
                continue
            for term in extract_restriction_terms_from_clause(clause, rec):
                if term not in seen_terms:
                    seen_terms.add(term)
                    upd.additions.append(
                        DietaryRestriction(term=term, category=cat, raw_phrase=clause.strip(), persistent=False)
                    )

    personal_diet = bool(PERSONAL_DIET_RE.search(low))
    for diet_name, pat in DIET_TRIGGERS.items():
        if pat.search(low):
            if diet_name not in seen_terms:
                seen_terms.add(diet_name)
                upd.additions.append(
                    DietaryRestriction(term=diet_name, category="diet", raw_phrase=diet_name, persistent=personal_diet)
                )

    # Hanya pernyataan yang disimpan permanen yang dianggap "pembaruan eksplisit" profil pantangan.
    if any(r.persistent for r in upd.additions):
        upd.is_explicit_update = True
    return upd


def is_standalone_restriction_statement(text: str, upd: DietaryUpdate, ent, state: dict) -> bool:
    """True bila pengguna hanya menyatakan/mengubah pantangan (bukan sekaligus meminta rekomendasi resep)."""
    if not upd.is_explicit_update:
        return False
    if upd.clear_all or upd.removals:
        return True
    low = text.lower().strip()
    # Jika secara eksplisit meminta cari/rekomendasi resep, punya bahan di dapur, menyebut negara/nama resep/preferensi,
    # atau menyaring hasil sebelumnya dengan awalan "yang ..." -> bukan pernyataan pantangan semata.
    if RECIPE_REQUEST_SIGNAL.search(low):
        return False
    if ent.bahan or ent.nama_resep or ent.negara or ent.preferensi:
        return False
    if re.match(r"^(?:yang|yg)\b", low) and (state.get("last_keys") or state.get("last_entities")):
        return False
    return True


# ------------------------------------------------------------------ Manajemen state pantangan terstruktur
def get_active_restrictions(state: dict) -> dict[str, list[str]]:
    """Ambil profil pantangan terpisah berdasarkan kategori dari state sesi."""
    return {
        "alergi": list(dict.fromkeys(state.get("allergies", []))),
        "pantangan": list(dict.fromkeys(state.get("prohibitions", []))),
        "tidak_suka": list(dict.fromkeys(state.get("dislikes", []))),
        "diet": list(dict.fromkeys(state.get("diet_profile", []))),
    }


def all_active_forbidden(state: dict, extra_excluded: list[str] | None = None) -> list[str]:
    """Gabungkan seluruh bahan terlarang aktif (alergi + pantangan + tidak_suka + extra_excluded)."""
    out: list[str] = []
    for k in ("allergies", "prohibitions", "dislikes"):
        for item in state.get(k, []):
            if item not in out:
                out.append(item)
    for item in extra_excluded or []:
        if item not in out:
            out.append(item)
    return out


def apply_dietary_update(state: dict, upd: DietaryUpdate) -> dict:
    """Terapkan penambahan atau penghapusan pantangan ke state sesi secara terpisah per kategori."""
    state.setdefault("allergies", [])
    state.setdefault("prohibitions", [])
    state.setdefault("dislikes", [])
    state.setdefault("diet_profile", [])
    state.setdefault("pantry_ingredients", [])

    if upd.clear_all:
        removed = (
            list(state["allergies"])
            + list(state["prohibitions"])
            + list(state["dislikes"])
            + list(state["diet_profile"])
        )
        state["allergies"] = []
        state["prohibitions"] = []
        state["dislikes"] = []
        state["diet_profile"] = []
        return {"action": "clear_all", "removed": list(dict.fromkeys(removed)), "added": []}

    if upd.removals:
        actually_removed = []
        for term in upd.removals:
            for key in ("allergies", "prohibitions", "dislikes", "diet_profile"):
                if term in state[key]:
                    state[key].remove(term)
                    if term not in actually_removed:
                        actually_removed.append(term)
        return {"action": "remove", "removed": actually_removed, "requested": upd.removals, "added": []}

    added: list[dict] = []
    cat_key = {
        "alergi": "allergies",
        "pantangan": "prohibitions",
        "tidak_suka": "dislikes",
        "diet": "diet_profile",
    }
    for r in upd.additions:
        if not r.persistent:
            continue
        bucket = state[cat_key[r.category]]
        if r.term not in bucket:
            bucket.append(r.term)
        if r.term in state["pantry_ingredients"]:
            state["pantry_ingredients"].remove(r.term)
        added.append({"term": r.term, "category": r.category})
    return {"action": "add", "added": added, "removed": []}


# ------------------------------------------------------------------ Audit menyeluruh bahan resep & validasi akhir
def _classify_section(role: str, ing: str, is_opt: bool, is_gar: bool) -> str:
    if is_opt or is_gar:
        return "opsional"
    if BROTH_PROCESSED_RE.search(ing):
        return "kaldu_olahan"
    if SAUCE_SEASONING_RE.search(ing):
        return "bumbu_saus"
    return "utama" if role == "utama" else "tambahan"


def check_ingredient_against_term(
    ing: str,
    raw_text: str,
    term: str,
    rec,
) -> tuple[Literal["forbidden", "unverified", "safe"], str]:
    """Periksa satu bahan (nama normalisasi + teks mentah) terhadap satu pantangan."""
    gkey = ALIAS_TO_GROUP.get(term.lower(), term.lower())
    hay = f"{ing} {raw_text}".lower()
    info = RESTRICTION_GROUPS.get(gkey)
    if info:
        safe_pat = info.get("safe")
        rest_ing = safe_pat.sub(" ", ing.lower()) if safe_pat else ing.lower()
        rest_hay = safe_pat.sub(" ", hay) if safe_pat else hay
        if info["pattern"].search(rest_ing) or info["pattern"].search(rest_hay):
            return "forbidden", f"mengandung unsur {info['label']}"
        if rest_ing == ing.lower() and rec.subcategory.get(ing) in info["subcategories"]:
            return "forbidden", f"termasuk kategori {info['label']}"
        unc_pat = info.get("uncertain_pattern")
        if unc_pat and (unc_pat.search(rest_ing) or unc_pat.search(rest_hay)):
            return "unverified", f"bahan olahan/saus belum terverifikasi komposisinya terhadap {info['label']}"
        return "safe", ""

    # Pantangan bahan spesifik di luar kelompok baku
    related = {ing} | set(rec.ancestors(ing))
    if gkey in related or re.search(rf"(?<![a-z]){re.escape(gkey)}(?![a-z])", hay):
        return "forbidden", f"mengandung {gkey}"
    return "safe", ""


def audit_recipe_dietary(
    rec,
    store,
    key: int,
    forbidden_terms: list[str],
    diets: list[str] | None = None,
) -> RecipeDietaryAudit:
    """Audit SELURUH baris bahan resep (utama, tambahan, bumbu/saus, kaldu/olahan, opsional) & nama resep."""
    key = int(key)
    diets = diets or []
    forbidden_norm = list(dict.fromkeys(canonicalize_restriction_term(t, rec) or t.lower() for t in forbidden_terms if t))

    rows = store._rows.get(key)
    recipe_row = rec.recipes.loc[key]
    recipe_name = str(recipe_row.recipe_name_bersih)

    breakdown: dict[str, list[str]] = {
        "utama": [],
        "tambahan": [],
        "bumbu_saus": [],
        "kaldu_olahan": [],
        "opsional": [],
    }
    violated: list[IngredientCheckItem] = []
    unverified: list[IngredientCheckItem] = []
    checked_count = 0

    if rows is not None:
        for r in rows.itertuples():
            ing = str(r.ingredient)
            raw = str(r.ingredient_raw)
            role = str(r.role)
            is_opt = bool(r.is_optional)
            is_gar = bool(r.is_garnish)
            section = _classify_section(role, ing, is_opt, is_gar)
            if ing not in breakdown[section]:
                breakdown[section].append(ing)
            checked_count += 1

            for term in forbidden_norm:
                verdict, reason = check_ingredient_against_term(ing, raw, term, rec)
                if verdict == "forbidden":
                    violated.append(
                        IngredientCheckItem(
                            ingredient=ing,
                            raw=raw,
                            role=role,
                            section=section,
                            optional=is_opt or is_gar,
                            reason=reason,
                            restriction=term,
                        )
                    )
                elif verdict == "unverified":
                    unverified.append(
                        IngredientCheckItem(
                            ingredient=ing,
                            raw=raw,
                            role=role,
                            section=section,
                            optional=is_opt or is_gar,
                            reason=reason,
                            restriction=term,
                        )
                    )

            # Audit diet (vegetarian/vegan/halal/pescatarian) per bahan
            for d in diets:
                if d == "halal":
                    for h_term in ("babi", "alkohol"):
                        verdict, reason = check_ingredient_against_term(ing, raw, h_term, rec)
                        if verdict == "forbidden":
                            violated.append(
                                IngredientCheckItem(ing, raw, role, section, is_opt or is_gar, f"{reason} (diet halal)", "halal")
                            )
                        elif verdict == "unverified":
                            unverified.append(
                                IngredientCheckItem(ing, raw, role, section, is_opt or is_gar, f"{reason} (diet halal)", "halal")
                            )

    # Periksa juga nama resep agar tidak pernah meloloskan hidangan bernama bahan terlarang (mis. "Babi Panggang")
    for term in forbidden_norm:
        verdict, reason = check_ingredient_against_term(recipe_name.lower(), recipe_name.lower(), term, rec)
        if verdict == "forbidden":
            violated.append(
                IngredientCheckItem(
                    ingredient=recipe_name,
                    raw=recipe_name,
                    role="utama",
                    section="nama_resep",
                    optional=False,
                    reason=f"nama resep {reason}",
                    restriction=term,
                )
            )

    # Cek kepatuhan diet berbasis kategori (vegetarian, vegan, pescatarian, halal)
    for d in diets:
        if not rec.diet_ok(key, d):
            violated.append(
                IngredientCheckItem(
                    ingredient=recipe_name,
                    raw=recipe_name,
                    role="utama",
                    section="utama",
                    optional=False,
                    reason=f"tidak sesuai aturan diet {d}",
                    restriction=d,
                )
            )

    if violated:
        return RecipeDietaryAudit(key, False, "ditolak", checked_count, violated, unverified, breakdown)
    if unverified:
        return RecipeDietaryAudit(key, True, "belum_terverifikasi", checked_count, [], unverified, breakdown)
    return RecipeDietaryAudit(key, True, "terverifikasi", checked_count, [], [], breakdown)


def validate_picks_final(
    picks: list[dict],
    rec,
    store,
    forbidden_terms: list[str],
    diets: list[str] | None = None,
) -> tuple[list[dict], list[dict]]:
    """Gerbang validasi akhir wajib sebelum rekomendasi dikirim ke frontend atau LLM.

    Mengembalikan (picks_lolos, daftar_ditolak).
    """
    diets = diets or []
    if not forbidden_terms and not diets:
        return picks, []

    passed: list[dict] = []
    rejected: list[dict] = []
    for card in picks:
        audit = audit_recipe_dietary(rec, store, int(card["id"]), forbidden_terms, diets)
        if not audit.allowed:
            rejected.append({"id": card["id"], "name": card["name"], "reasons": audit.notes()})
            continue
        enriched = dict(card)
        enriched["dietary_status"] = audit.status
        enriched["dietary_notes"] = audit.notes()
        enriched["checked_ingredients"] = audit.checked_count
        passed.append(enriched)
    return passed, rejected


def inspect_dish_content(
    rec,
    store,
    dish_query: str | None,
    queried_terms: list[str],
    active_key: int | None = None,
) -> dict:
    """Periksa kandungan bahan suatu masakan di database (untuk menjawab pertanyaan kandungan bahan secara faktual)."""
    keys_to_check: list[int] = []
    if dish_query:
        hits = rec.find_by_name(dish_query, top_k=5)
        # Ambil kecocokan kuat saja agar tidak membahas masakan yang sama sekali berbeda
        if hits:
            top_score = hits[0][1]
            if top_score >= 0.75:
                keys_to_check = [k for k, sc in hits if sc >= max(0.75, top_score - 0.35)][:3]
    elif active_key is not None and int(active_key) in rec.recipes.index:
        keys_to_check = [int(active_key)]

    if not keys_to_check:
        return {
            "found": False,
            "dish_query": dish_query,
            "queried_terms": queried_terms,
            "inspections": [],
        }

    inspections = []
    for k in keys_to_check:
        audit = audit_recipe_dietary(rec, store, k, queried_terms, diets=[])
        card = store.card(k)
        inspections.append(
            {
                "id": k,
                "name": card["name"],
                "country": card["country"],
                "contains": not audit.allowed,
                "status": audit.status,
                "checked_count": audit.checked_count,
                "matched_ingredients": [
                    {"ingredient": v.ingredient, "raw": v.raw, "section": v.section, "reason": v.reason}
                    for v in audit.violated
                ],
                "unverified_ingredients": [
                    {"ingredient": u.ingredient, "raw": u.raw, "section": u.section, "reason": u.reason}
                    for u in audit.unverified
                ],
                "breakdown": audit.breakdown,
            }
        )
    return {
        "found": True,
        "dish_query": dish_query or inspections[0]["name"],
        "queried_terms": queried_terms,
        "inspections": inspections,
    }
