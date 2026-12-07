"""Tahap 5: uji entity extraction (bahan, jumlah, satuan, cuisine/negara, diet) + skema JSON.

Mode otomatis: jika GEMINI_API_KEY terisi -> Gemini (dengan validasi/normalisasi), jika tidak -> ekstraktor aturan (cadangan).
Jalankan dari folder backend:  python -m scripts.tahap5_entity_extraction
"""
import json, os, sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import DATA_DIR, GEMINI_MODEL
from app.recommender import get_recommender
from app.extractor import RuleExtractor, validate
from app.gemini_client import GeminiService
from app.schemas import EntityExtraction

OUT = Path(__file__).resolve().parent.parent / "entity_extraction"
OUT.mkdir(exist_ok=True)
rec = get_recommender(); rules = RuleExtractor(rec); gem = GeminiService()
MODE = f"Gemini ({GEMINI_MODEL}) + validasi" if gem.enabled else "ekstraktor aturan (GEMINI_API_KEY belum diisi)"


def extract(text):
    if gem.enabled:
        g = gem.extract(text, [], rec.countries)
        if g is not None:
            return validate(g, rec)
    return rules.extract(text)


# 1) skema JSON
json.dump(EntityExtraction.model_json_schema(), open(OUT / "entity_extraction_schema.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

# 2) contoh kasus (bahan + jumlah + satuan + negara + diet + pantangan)
cases = [
    "aku punya 2 butir telur, 3 siung bawang putih, dan 200 gram ayam",
    "resep masakan italia yang vegetarian",
    "mau masak rendang tapi tanpa santan",
    "ada 500 g daging sapi giling, bawang bombay, tomat. bisa buat apa?",
    "alergi udang dan kacang, cari resep jepang",
    "setengah kilo tahu dan 2 sdm kecap manis, enaknya jadi apa?",
    "yang kedua cara masaknya gimana",
    "resep halal dari india dong",
    "aku punya telor sama cabe, gak pake susu",
    "pengganti santan apa ya",
]
rows = [{"input": t, "hasil": extract(t).model_dump(exclude={"intent_hint"})} for t in cases]
json.dump({"mode": MODE, "contoh": rows}, open(OUT / "entity_extraction_examples.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

# 3) evaluasi kuantitatif pada intent_test.csv (label entities dari tahap 2/4)
test = pd.read_csv(DATA_DIR / "intent_test.csv", encoding="utf-8-sig")
test = test[test.entities.fillna("[]") != "[]"].reset_index(drop=True)
N = int(os.getenv("EVAL_N", len(test)))  # batasi bila memakai Gemini agar hemat kuota
test = test.head(N)
norm = lambda s: rec.normalize(s) or s.strip().lower()
tp = {"bahan": 0, "bahan_dikecualikan": 0}; fp = dict(tp); fn = dict(tp)
for r in test.itertuples():
    gold = {"bahan": set(), "bahan_dikecualikan": set()}
    for e in json.loads(r.entities):
        if e["entity"] in gold:
            gold[e["entity"]].add(norm(e["value"]))
    ex = extract(r.text)
    pred = {"bahan": {norm(b.nama) for b in ex.bahan}, "bahan_dikecualikan": {norm(x) for x in ex.bahan_dikecualikan}}
    for k in gold:
        tp[k] += len(gold[k] & pred[k]); fp[k] += len(pred[k] - gold[k]); fn[k] += len(gold[k] - pred[k])
res = []
for k in tp:
    p = tp[k] / (tp[k] + fp[k]) if tp[k] + fp[k] else 0; rc = tp[k] / (tp[k] + fn[k]) if tp[k] + fn[k] else 0
    res.append({"entitas": k, "precision": round(p, 4), "recall": round(rc, 4), "f1": round(2 * p * rc / (p + rc), 4) if p + rc else 0, "tp": tp[k], "fp": fp[k], "fn": fn[k], "n_kalimat": len(test), "mode": MODE})
pd.DataFrame(res).to_csv(OUT / "entity_extraction_metrics.csv", index=False)
print("MODE:", MODE); print(pd.DataFrame(res).drop(columns="mode").to_string(index=False))
for r in rows[:6]:
    print("\n>", r["input"]); print("  ", json.dumps(r["hasil"], ensure_ascii=False))
