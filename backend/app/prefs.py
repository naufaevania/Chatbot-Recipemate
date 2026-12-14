"""Filter preferensi (pedas, mudah, cepat, berkuah, goreng, manis).

Dataset tidak punya kolom tingkat kepedasan atau waktu masak, jadi semuanya diperkirakan dari data yang ada:
- pedas / tidak_pedas : ada bahan cabai, sambal, atau saus pedas di daftar bahan
- mudah               : <= 7 bahan dan <= 6 langkah
- cepat               : <= 8 bahan dan <= 5 langkah (atau nama resep memuat '<=30 menit')
- berkuah / goreng / manis : dari kata di nama resep
"""
from __future__ import annotations
import re
from .recommender import Recommender
from .recipes import split_steps

CHILI = re.compile(r"cabai|cabe|sambal|jalape|gochu|harissa|sriracha|habanero|cayenne|chili|chilli|tabasco|rawit|peperoncino|saus pedas|pasta cabai")
SOUPY = re.compile(r"\b(sup|sop|soto|kuah|kari|gulai|rawon|laksa|ramen|pho|stew|lodeh|opor|bakso|tom yum|rebus|semur|bubur|chowder|konro)\b")
SWEET = re.compile(r"\b(kue|puding|es krim|brownies|kukis|cookies|cake|tart|donat|pancake|cokelat|manisan|dessert|pai|muffin|kolak|selai|bolu|waffle|crepe)\b")
PREF_WORDS = {
    "tidak_pedas": [r"tidak pedas", r"nggak pedas", r"gak pedas", r"ga pedas", r"anti pedas", r"non pedas", r"yang tidak pedas", r"bukan pedas", r"not spicy", r"non-spicy", r"mild"],
    "pedas": [r"pedas", r"pedes", r"spicy", r"nampol", r"sambal"],
    "mudah": [r"mudah", r"gampang", r"simpel", r"simple", r"praktis", r"gak ribet", r"nggak ribet", r"tidak ribet", r"pemula", r"sederhana", r"easy", r"beginner"],
    "cepat": [r"cepat", r"kilat", r"instan", r"buru buru", r"buru-buru", r"nggak lama", r"gak lama", r"tidak lama", r"singkat", r"quick", r"fast"],
    "berkuah": [r"berkuah", r"yang kuah", r"\bsup\b", r"\bsop\b", r"\bsoto\b", r"bersantan", r"\bsoup\b", r"\bbroth\b"],
    "goreng": [r"yang digoreng", r"gorengan", r"\bgoreng\b", r"\bfried\b"],
    "manis": [r"\bmanis\b", r"\bdessert\b", r"pencuci mulut", r"camilan manis", r"\bkue\b", r"\bsweet\b"],
}


class PrefFilter:
    def __init__(self, rec: Recommender):
        self.rec = rec
        self.info: dict[int, dict] = {}
        for k in rec.keys:
            ings = rec.recipe_ings.get(k, set())
            name = rec.names[k]
            m = re.search(r"(\d+)\s*menit", name)
            n_ing = sum(1 for s in rec.slots[k] if not s["optional"])
            n_st = len(split_steps(rec.recipes.loc[k].instructions_text))
            chili_n = sum(1 for sl in rec.slots[k] if not sl["optional"] for opt in sl["options"] for ing in opt if CHILI.search(ing))
            chili_n += 2 * bool(re.search(r"cabai|sambal|\bpedas\b|balado|\brica\b", name))
            self.info[k] = {
                "chili_n": chili_n,
                "pedas": chili_n >= 1,
                "mudah": n_ing <= 7 and n_st <= 6,
                "cepat": (n_ing <= 8 and n_st <= 5) or bool(m and int(m.group(1)) <= 30),
                "berkuah": bool(SOUPY.search(name)),
                "goreng": "goreng" in name,
                "manis": bool(SWEET.search(name)),
                "size": n_ing + n_st,
                "condiment": bool(re.match(r"(saus|minyak|bumbu|dressing|acar|selai|kaldu|pasta|sambal|mentega|kecap|taburan|campuran|vinaigrette|marinade|olesan)\b", name)),
            }

    def ok(self, key: int, prefs: list[str]) -> bool:
        i = self.info[key]
        for p in prefs:
            if p == "tidak_pedas":
                if i["pedas"]:
                    return False
            elif not i.get(p, False):
                return False
        return True


def detect_prefs(low: str) -> list[str]:
    out: list[str] = []
    t = " " + re.sub(r"\s+", " ", low) + " "
    for p in ("tidak_pedas", "pedas", "mudah", "cepat", "berkuah", "goreng", "manis"):
        if any(re.search(w, t) for w in PREF_WORDS[p]):
            out.append(p)
    if "tidak_pedas" in out and "pedas" in out:
        out.remove("pedas")
    return out
