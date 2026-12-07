"""Tahap 8: menjalankan bank pertanyaan uji, mengevaluasi rekomendasi, memeriksa kesesuaian jawaban dengan konteks, dan menulis laporan.
Jalankan dari folder backend:  python -m scripts.tahap8_run_tests
Env: TEST_DELAY=detik jeda antar pertanyaan (default 6 detik bila Gemini aktif, 0 bila tidak) agar tidak kena batas kuota.
"""
import csv, json, os, re, sys, tempfile, time
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("RECIPEMATE_DB", tempfile.mktemp(suffix=".db"))
import pandas as pd
from app.chat_service import ChatService
from app.config import GEMINI_MODEL

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output_tahap8"; OUT.mkdir(exist_ok=True)
svc = ChatService(); rec = svc.rec; pf = svc.retriever.prefs
MODE = f"Gemini ({GEMINI_MODEL})" if svc.gemini.enabled else "templat offline (GEMINI_API_KEY belum diisi)"
DELAY = float(os.getenv("TEST_DELAY", "6" if svc.gemini.enabled else "0"))
Q = pd.read_csv(ROOT / "tahap8" / "test_questions.csv", encoding="utf-8-sig", dtype=str).fillna("")


# ---------------------------------------------------------------- pemeriksaan per resep (dipakai juga untuk metrik kepatuhan filter)
def per_pick(token: str, pick: dict, resp: dict) -> bool | None:
    kind, _, val = token.partition(":")
    key = pick["id"]
    if kind == "negara":
        return pick["country"] == val
    if kind == "diet":
        return rec.diet_ok(key, val)
    if kind == "pref":
        return pf.ok(key, [val])
    if kind == "avoid":
        n = val if val in rec.DAIRY_TERMS else (rec.normalize(val) or val)
        return rec.avoid_ok(key, [n])
    return None


def evaluate(row, resp, hist):
    """Mengembalikan (daftar token gagal, kepatuhan_filter)."""
    fails, comp = [], []
    picks = resp["picks"]
    for tok in str(row.pemeriksaan_otomatis).split("|"):
        kind, _, val = tok.partition(":")
        ok = True
        if tok == "picks": ok = len(picks) > 0
        elif tok == "no_picks": ok = len(picks) == 0
        elif tok == "no_crash": ok = bool(resp["reply"])
        elif kind == "intent": ok = resp["intent"] == val
        elif kind in ("negara", "diet", "pref", "avoid"):
            res = [per_pick(tok, p, resp) for p in picks]
            ok = bool(picks) and all(res)
            comp.append(res)
        elif kind == "bahan":
            n = rec.normalize(val) or val
            ok = any(rec.credit(n, i).credit > 0 for p in picks[:3] for i in rec.recipe_ings.get(p["id"], ()))
        elif kind == "nama": ok = bool(picks) and val in picks[0]["name"].lower()
        elif kind == "reply_has": ok = val.lower() in resp["reply"].lower()
        elif kind == "reply_not": ok = val.lower() not in resp["reply"].lower()
        elif kind == "ref":
            turn, _, which = val.partition(":")
            prev = hist.get(int(turn), [])
            idx = {"first": 0, "second": 1, "third": 2}[which]
            ok = bool(picks) and len(prev) > idx and picks[0]["id"] == prev[idx]
        elif tok == "disjoint":
            seen = {i for v in hist.values() for i in v}
            ok = bool(picks) and not ({p["id"] for p in picks} & seen)
        if not ok: fails.append(tok)
    kep = None
    if comp and picks:
        kep = sum(all(c[i] for c in comp) for i in range(len(picks))) / len(picks)
    return fails, kep


# ---------------------------------------------------------------- pemeriksaan kesesuaian jawaban dengan konteks (grounding)
NUM = re.compile(r"(\d+(?:[.,]\d+)?)\s*(g|gram|kg|ml|sdm|sdt|menit|cm|buah|butir|siung|lembar|batang)\b")
names_idx = [(k, re.sub(r"\s+\d{3,}$", "", n)) for k, n in rec.names.items() if len(n) >= 10]


def grounding(resp, message):
    ctx = resp.get("context", "")
    if not ctx or resp["answer_by"] in ("baku", "profil_pantangan"):
        return None
    reply = resp["reply"].lower(); c = ctx.lower(); m = message.lower()
    pick_names = {p["name"].lower() for p in resp["picks"]}
    foreign = [n for _, n in names_idx if n in reply and not any(n in pn or pn in n for pn in pick_names) and n not in c]
    nums = [f"{a} {u}" for a, u in NUM.findall(reply) if a.replace(",", ".") not in c.replace(",", ".")]
    body = reply
    for pn in sorted(pick_names, key=len, reverse=True):   # nama resep bukan klaim bahan
        body = body.replace(pn, " ")
    ctx_ings = set(svc.rules._ingredients_in(c)) | set(svc.rules._ingredients_in(m))
    ings = [i for i in svc.rules._ingredients_in(body) if i not in c and i not in m and i not in ctx_ings]
    issues = {"resep_asing": foreign[:3], "angka_tidak_ada_di_konteks": nums[:3], "bahan_tidak_ada_di_konteks": ings[:5]}
    return {k: v for k, v in issues.items() if v}


# ---------------------------------------------------------------- jalankan
rows, hist, cur = [], {}, None
for r in Q.itertuples():
    if r.dialog != cur:
        cur, hist, sid = r.dialog, {}, None
    if not r.dialog:
        sid = None
    t0 = time.time()
    resp = svc.handle(r.pertanyaan, sid)
    sid = resp["session_id"]
    fails, kep = evaluate(r, resp, hist)
    if r.dialog:
        hist[int(r.giliran)] = [p["id"] for p in resp["picks"]]
    g = grounding(resp, r.pertanyaan)
    rows.append({"id": r.id, "kategori": r.kategori, "dialog": r.dialog, "giliran": r.giliran, "pertanyaan": r.pertanyaan,
                 "intent_terdeteksi": resp["intent"], "jawaban_oleh": resp["answer_by"], "balasan": resp["reply"].replace("\n", " / "),
                 "resep": " | ".join(p["name"] for p in resp["picks"]), "pemeriksaan": r.pemeriksaan_otomatis,
                 "lulus_otomatis": not fails, "gagal": ",".join(fails), "kepatuhan_filter": kep,
                 "grounding_masalah": json.dumps(g, ensure_ascii=False) if g else "", "grounding_dicek": g is not None,
                 "entities": resp["entities"], "picks_raw": resp["picks"], "resp": resp, "pertanyaan_user": r.pertanyaan})
    if DELAY and svc.gemini.enabled:
        time.sleep(DELAY)
df = pd.DataFrame(rows)
cols = ["id", "kategori", "dialog", "giliran", "pertanyaan", "intent_terdeteksi", "jawaban_oleh", "resep", "balasan", "pemeriksaan", "lulus_otomatis", "gagal", "kepatuhan_filter", "grounding_masalah"]
df[cols].to_csv(OUT / "hasil_pengujian.csv", index=False, encoding="utf-8-sig")

# ringkasan per kategori
summ = df.groupby("kategori").agg(jumlah=("id", "count"), lulus=("lulus_otomatis", "sum")).reset_index()
summ["persen_lulus"] = (summ.lulus / summ.jumlah * 100).round(1)
summ.to_csv(OUT / "ringkasan_kategori.csv", index=False, encoding="utf-8-sig")

# evaluasi kualitas rekomendasi
ev = []
for r in rows:
    resp = r["resp"]; picks = r["picks_raw"]
    if not picks or r["kategori"] not in ("1_bahan_tersedia", "2_cuisine", "3_preferensi", "5_pertanyaan_lanjutan"):
        continue
    user = [b["nama"] for b in resp["entities"]["bahan"]]
    user_n = [n for n in (rec.normalize(u) for u in user) if n]
    cov = [rec.score_recipe(p["id"], user_n)["cakupan_pengguna"] for p in picks[:3]] if user_n else []
    ev.append({"id": r["id"], "kategori": r["kategori"], "pertanyaan": r["pertanyaan"], "n_resep": len(picks),
               "bahan_pengguna_terdeteksi": ", ".join(user_n),
               "cakupan_bahan_top1": round(cov[0], 3) if cov else None, "cakupan_bahan_rata2_top3": round(sum(cov) / len(cov), 3) if cov else None,
               "skor_top1": picks[0].get("score"), "kepatuhan_filter": r["kepatuhan_filter"], "lulus_otomatis": r["lulus_otomatis"]})
evd = pd.DataFrame(ev); evd.to_csv(OUT / "evaluasi_rekomendasi.csv", index=False, encoding="utf-8-sig")

# grounding
gd = df[df.grounding_dicek][["id", "pertanyaan", "jawaban_oleh", "balasan", "grounding_masalah"]].copy()
gd["terdukung_konteks"] = gd.grounding_masalah == ""
gd.to_csv(OUT / "grounding_check.csv", index=False, encoding="utf-8-sig")

# rubrik manual
rub = df[["id", "kategori", "pertanyaan", "balasan", "resep"]].copy()
for c in ("relevansi_1_5", "keakuratan_1_5", "kelengkapan_1_5", "bahasa_1_5", "ada_halusinasi_Y_N", "catatan"):
    rub[c] = ""
rub.to_csv(OUT / "rubrik_penilaian_manual.csv", index=False, encoding="utf-8-sig")

# laporan markdown
tot, ok = len(df), int(df.lulus_otomatis.sum())
bahan_rows = evd[evd.kategori == "1_bahan_tersedia"]
kep = evd.kepatuhan_filter.dropna()
L = [f"# Laporan Pengujian Tahap 8\n", f"- Mode jawaban: **{MODE}**", f"- Jumlah pertanyaan: {tot} (termasuk {df.dialog.replace('', pd.NA).nunique()} dialog berantai)",
     f"- Lulus pemeriksaan otomatis: **{ok}/{tot} ({ok / tot * 100:.1f}%)**\n", "## Hasil per kategori\n", "| Kategori | Jumlah | Lulus | % |", "|---|---|---|---|"]
L += [f"| {r.kategori} | {r.jumlah} | {r.lulus} | {r.persen_lulus} |" for r in summ.itertuples()]
L += ["\n## Kualitas rekomendasi\n"]
if len(bahan_rows):
    L.append(f"- Rekomendasi berbasis bahan ({len(bahan_rows)} pertanyaan): rata-rata cakupan bahan pengguna pada resep teratas **{bahan_rows.cakupan_bahan_top1.mean():.3f}**, rata-rata top-3 **{bahan_rows.cakupan_bahan_rata2_top3.mean():.3f}** (1.0 = semua bahan pengguna terpakai).")
if len(kep):
    L.append(f"- Kepatuhan filter (negara, diet, preferensi, pantangan): **{kep.mean() * 100:.1f}%** resep yang ditampilkan memenuhi seluruh filter ({len(kep)} pertanyaan berfilter).")
L += ["\n## Kesesuaian jawaban dengan konteks resep\n"]
if len(gd):
    L.append(f"- Jawaban yang dicek: {len(gd)}; tanpa masalah: **{int(gd.terdukung_konteks.sum())}/{len(gd)}**.")
    L.append(f"- Sumber jawaban: {df.jawaban_oleh.value_counts().to_dict()}.")
    if not svc.gemini.enabled:
        L.append("- **Catatan:** mode offline memakai templat dari hasil retrieval, sehingga pemeriksaan ini belum menguji Gemini. Jalankan ulang dengan GEMINI_API_KEY untuk menilai Gemini.")
    bad = gd[~gd.terdukung_konteks]
    if len(bad):
        L += ["\nJawaban yang ditandai:\n"] + [f"- {r.id} \"{r.pertanyaan}\": {r.grounding_masalah}" for r in bad.itertuples()]
if svc.gemini.enabled:
    L.append(f"- Galat Gemini terakhir: {svc.gemini.last_error}")
fl = df[~df.lulus_otomatis]
L += ["\n## Pertanyaan yang gagal\n"] + ([f"- {r.id} [{r.kategori}] \"{r.pertanyaan}\" -> intent {r.intent_terdeteksi}, gagal: {r.gagal}" for r in fl.itertuples()] or ["Tidak ada."])
L += ["\n## Penilaian manual\n", "Isi `rubrik_penilaian_manual.csv` (skala 1-5 untuk relevansi, keakuratan, kelengkapan, bahasa, serta tandai halusinasi) untuk minimal 20 sampel, lalu hitung rata-ratanya sebagai skor kualitas jawaban."]
(OUT / "laporan_pengujian.md").write_text("\n".join(L), encoding="utf-8")
print("\n".join(L))
