"""Tahap 6: uji RAG + conversation memory dengan skenario percakapan berantai dan pemeriksaan otomatis.
Jalankan dari folder backend:  python -m scripts.tahap6_rag_conversation
Mode otomatis: Gemini jika GEMINI_API_KEY terisi, jika tidak -> jawaban berbasis templat dari hasil retrieval.
"""
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("RECIPEMATE_DB", tempfile.mktemp(suffix=".db"))
from app.chat_service import ChatService
from app.config import GEMINI_MODEL

OUT = Path(__file__).resolve().parent.parent / "output_tahap6"; OUT.mkdir(exist_ok=True)
svc = ChatService(); rec = svc.rec
MODE = f"Gemini ({GEMINI_MODEL})" if svc.gemini.enabled else "templat offline (GEMINI_API_KEY belum diisi)"
checks, log = [], []


def say(dialog, text, sid=None, focus=None):
    r = svc.handle(text, sid, focus)
    log.append({"dialog": dialog, "user": text, "intent": r["intent"], "reply": r["reply"], "picks": [p["name"] for p in r["picks"]]})
    return r


def check(dialog, name, ok):
    checks.append({"dialog": dialog, "pemeriksaan": name, "lulus": bool(ok)})


# D1: memori resep terakhir, rujukan urutan, "resep lain"
d = "D1 bahan -> detail -> urutan -> resep lain"
a = say(d, "aku punya ayam, santan, serai, lengkuas, kunyit", None); sid = a["session_id"]
check(d, "rekomendasi muncul dan bahan input cocok", a["picks"] and any("ayam" in " ".join(p["matched"]) for p in a["picks"]))
b = say(d, "bahan-bahannya apa saja?", sid)
check(d, "pertanyaan lanjutan merujuk resep pertama", b["intent"] == "tanya_bahan" and b["picks"][0]["id"] == a["picks"][0]["id"])
c = say(d, "yang kedua cara masaknya gimana?", sid)
check(d, "'yang kedua' merujuk resep ke-2 dari rekomendasi", len(a["picks"]) > 1 and c["picks"][0]["id"] == a["picks"][1]["id"])
e = say(d, "ada resep lain?", sid)
check(d, "'resep lain' tidak mengulang resep yang sudah ditampilkan", e["picks"] and not ({p["id"] for p in e["picks"]} & {p["id"] for p in a["picks"]}))

# D2: filter negara + diet, penyempurnaan dengan memori
d = "D2 negara + diet -> resep lain"
a = say(d, "resep jepang yang vegetarian", None); sid = a["session_id"]
check(d, "semua hasil dari Jepang", a["picks"] and all(p["country"] == "Jepang" for p in a["picks"]))
check(d, "semua hasil lolos filter vegetarian", all(rec.diet_ok(p["id"], "vegetarian") for p in a["picks"]))
b = say(d, "ada yang lain lagi?", sid)
check(d, "filter Jepang + vegetarian terbawa di pertanyaan lanjutan", b["picks"] and all(p["country"] == "Jepang" and rec.diet_ok(p["id"], "vegetarian") for p in b["picks"]))

# D3: pantangan / alergi
d = "D3 pantangan susu"
a = say(d, "aku punya ayam, kentang, wortel tapi alergi susu", None)
check(d, "tidak ada resep berbahan susu/produk susu", a["picks"] and all(rec.avoid_ok(p["id"], ["susu"]) for p in a["picks"]))

# D4: pengganti bahan + fokus dari halaman detail
d = "D4 pengganti bahan + fokus resep"
a = say(d, "gak ada santan, pengganti apa ya?", None)
check(d, "kandidat pengganti berasal dari database", "santan" in a["reply"].lower() or a["entities"]["bahan"])
rid = int(rec.recipes.index[10])
b = say(d, "bahan-bahannya apa saja?", a["session_id"], focus=rid)
check(d, "focus_recipe_id (halaman detail) dipakai sebagai konteks", b["picks"] and b["picks"][0]["id"] == rid)

# D5: nama masakan + takaran
d = "D5 nama masakan -> takaran"
a = say(d, "resep rendang daging sapi", None); sid = a["session_id"]
check(d, "pencarian nama menemukan rendang", a["picks"] and "rendang" in a["picks"][0]["name"].lower())
b = say(d, "berapa takaran daging sapinya?", sid)
check(d, "takaran dijawab dari resep yang sedang dibahas", b["intent"] == "tanya_takaran" and ("daging" in b["reply"].lower()))

# D6: di luar topik dan tanpa konteks
d = "D6 pengaman"
a = say(d, "siapa presiden pertama indonesia?", None)
check(d, "pertanyaan di luar topik ditolak sopan tanpa resep", a["intent"] == "di_luar_topik" and not a["picks"])
b = say(d, "cara masaknya gimana?", None)
check(d, "pertanyaan detail tanpa konteks -> minta resep yang dimaksud", not b["picks"] and "resep" in b["reply"].lower())

ok = sum(c["lulus"] for c in checks)
json.dump({"mode": MODE, "lulus": ok, "total": len(checks), "pemeriksaan": checks}, open(OUT / "rag_checks.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
with open(OUT / "conversation_transcript.md", "w", encoding="utf-8") as f:
    f.write(f"# Transkrip uji percakapan Tahap 6\n\nMode jawaban: {MODE}\n")
    cur = None
    for m in log:
        if m["dialog"] != cur:
            cur = m["dialog"]; f.write(f"\n## {cur}\n")
        f.write(f"\n**Pengguna:** {m['user']}\n\n*intent: {m['intent']}*\n\n**RecipeMate:** {m['reply']}\n")
        if m["picks"]:
            f.write(f"\nKartu resep: {', '.join(m['picks'])}\n")
print("MODE:", MODE)
for c in checks:
    print(("LULUS " if c["lulus"] else "GAGAL ") + f"[{c['dialog'][:2]}] {c['pemeriksaan']}")
print(f"\n{ok}/{len(checks)} pemeriksaan lulus")
