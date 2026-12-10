"""Akses detail resep: bahan + takaran + langkah memasak (dari tabel tahap 2)."""
from __future__ import annotations
import re, math
import pandas as pd
from .recommender import Recommender
from .images import ImageStore

UNIT_LABEL = {"sendok_makan": "sdm", "sendok_teh": "sdt", "mililiter": "ml", "gram": "g", "kilogram": "kg", "pinch": "sejumput", "liter": "l"}
REGION_EMOJI = {"Asia": "🍜", "Eropa": "🥖", "Amerika": "🌮", "Afrika": "🍲"}
COUNTRY_EMOJI = {"Indonesia": "🍛", "Italia": "🍝", "Jepang": "🍣", "India": "🍛", "Meksiko": "🌮", "Cina": "🥟", "Thailand": "🍜", "Filipina": "🍢",
                 "Inggris": "🥧", "Spanyol": "🥘", "Prancis": "🥐", "Korea": "🍲", "Amerika": "🍔", "Yunani": "🥗", "Turki": "🥙"}


def clean_name(n: str) -> str:
    return re.sub(r"\s+\d{3,}$", "", str(n)).strip()


def _fmt(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.2f}".rstrip("0").rstrip(".")


def split_steps(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", str(text)).strip()
    parts = [p.strip() for p in re.split(r"\bLANGKAH\s*\d+\b", text) if p.strip()]
    if len(parts) <= 1 and len(re.findall(r"(?:^|\s)\d{1,2}\)\s", text)) >= 2:
        parts = [p.strip() for p in re.split(r"(?:^|\s)\d{1,2}\)\s", text) if p.strip()]
    if len(parts) <= 1:
        parts = re.split(r"(?<=[a-z\)\.])(?<!\bcm)(?<!\bdkk)\.\s+(?=[A-Z])", text)
    steps: list[str] = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if steps and len(p) < 28:
            steps[-1] += " " + p
        else:
            steps.append(p if p.endswith((".", "!", "?")) else p + ".")
    return steps


class RecipeStore:
    def __init__(self, rec: Recommender):
        self.rec = rec
        self.images = ImageStore()
        self._rows = {int(k): g.sort_values(["slot_no", "option_no"]) for k, g in rec.rows.groupby("recipe_key")}

    def card(self, key: int, extra: dict | None = None) -> dict:
        r = self.rec.recipes.loc[key]
        h = (sum(ord(c) for c in r.country) * 7) % 360
        d = {"id": int(key), "name": clean_name(r.recipe_name_bersih), "country": r.country, "region": r.region,
             "n_ingredients": int(r.n_main + r.n_additional), "n_steps": len(split_steps(r.instructions_text)),
             "emoji": COUNTRY_EMOJI.get(r.country) or REGION_EMOJI.get(r.region, "🍽️"), "hue": int(h)}
        d.update(self.images.info(int(key)))
        if extra:
            d.update(extra)
        return d

    def ingredient_lines(self, key: int) -> list[dict]:
        g = self._rows.get(int(key))
        if g is None:
            return []
        out = []
        for slot, grp in g.groupby("slot_no", sort=True):
            texts = []
            for opt, og in grp.groupby("option_no", sort=True):
                parts = []
                for r in og.itertuples():
                    q = ""
                    if r.quantity_type == "range" and pd.notna(r.quantity_min):
                        q = f"{_fmt(r.quantity_min)}-{_fmt(r.quantity_max)}"
                    elif pd.notna(r.quantity_value):
                        q = _fmt(r.quantity_value)
                    unit = UNIT_LABEL.get(r.quantity_unit, r.quantity_unit) if isinstance(r.quantity_unit, str) else ""
                    parts.append(" ".join(x for x in (q, unit, str(r.ingredient_raw)) if x))
                texts.append(" + ".join(parts))
            first = grp.iloc[0]
            if not any(t.strip() for t in texts):
                continue
            out.append({"text": " atau ".join(texts), "ingredient": first.ingredient, "role": first.role,
                        "optional": bool(first.is_optional), "garnish": bool(first.is_garnish)})
        return out

    def detail(self, key: int) -> dict | None:
        if int(key) not in self.rec.recipes.index:
            return None
        r = self.rec.recipes.loc[int(key)]
        c = self.card(int(key))
        c.update(ingredients=self.ingredient_lines(int(key)), steps=split_steps(r.instructions_text))
        return c

    def context_text(self, key: int, max_steps_chars: int = 6000) -> str:
        d = self.detail(key)
        ing = "\n".join(f"- {i['text']}" + (" (opsional)" if i["optional"] else "") + (" [bahan utama]" if i["role"] == "utama" else "") for i in d["ingredients"])
        steps = "\n".join(f"{n}. {s}" for n, s in enumerate(d["steps"], 1))
        return f"RESEP: {d['name']} (asal: {d['country']})\nBAHAN:\n{ing}\nLANGKAH:\n{steps[:max_steps_chars]}"

    def list_page(self, q: str = "", country: str = "", page: int = 1, size: int = 24) -> dict:
        df = self.rec.recipes
        if country:
            df = df[df.country == country]
        if q.strip():
            toks = [t for t in re.split(r"\s+", q.lower().strip()) if t]
            def ok(row):
                hay = f"{clean_name(row.recipe_name_bersih).lower()} {row.country.lower()} {str(row.main_ingredients).lower()} {str(row.additional_ingredients).lower()}"
                return all(t in hay for t in toks)
            df = df[df.apply(ok, axis=1)]
        total = len(df)
        part = df.iloc[(page - 1) * size: page * size]
        return {"total": total, "page": page, "size": size, "items": [self.card(int(k)) for k in part.recipe_key]}
