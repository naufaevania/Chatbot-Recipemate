"""Bangun data/image_index.json dari data/image_manifest.csv + berkas di data/images/.

Pemakaian (dari folder backend):
    python -m scripts.build_image_index            # buat/perbarui indeks
    python -m scripts.build_image_index --verify 692 684   # tandai gambar resep 692 & 684 sebagai terverifikasi
    python -m scripts.build_image_index --unverify 692     # kembalikan ke belum terverifikasi

Aturan:
- Kunci indeks = id resep dataset (recipe_key). Nama berkas gambar: {id}_{nama}_{asal}.jpg
- Status ``verified`` yang sudah ada TIDAK direset saat indeks dibangun ulang.
- Resep tanpa gambar (status NOT_FOUND) tidak masuk indeks, sehingga kartu memakai gradien + emoji.
- Kolom opsional ``verified`` (true/false) pada image_manifest.csv dipakai bila ada.
"""
from __future__ import annotations
import argparse, csv, json, re
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
MANIFEST, INDEX, IMG_DIR = DATA / "image_manifest.csv", DATA / "image_index.json", DATA / "images"


def credit_text(kredit: str, url: str) -> str:
    """Hapus ' (url)' di ujung kredit; URL disimpan terpisah sebagai source_url."""
    kredit = (kredit or "").strip()
    if url and kredit.endswith(f"({url})"):
        kredit = kredit[: -len(f"({url})")].strip()
    return re.sub(r"\s+\(https?://\S+\)$", "", kredit).strip()


def build(verify: set[int], unverify: set[int]) -> dict:
    old = json.loads(INDEX.read_text(encoding="utf-8")) if INDEX.exists() else {}
    out, missing = {}, []
    with open(MANIFEST, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            fn = (r.get("file") or "").strip()
            if not fn:
                continue
            if not (IMG_DIR / fn).is_file():
                missing.append(fn); continue
            rid = int(r["id_resep"])
            ver = str(r.get("verified", "")).strip().lower() in ("1", "true", "ya", "yes")
            ver = old.get(str(rid), {}).get("verified", ver)
            if rid in verify: ver = True
            if rid in unverify: ver = False
            out[str(rid)] = {"file": fn, "status": r.get("status", ""), "source": r.get("sumber", ""),
                             "license_class": r.get("kelas_lisensi", ""), "credit": credit_text(r.get("kredit", ""), r.get("url_sumber", "")),
                             "source_url": (r.get("url_sumber") or "").strip(), "verified": bool(ver)}
    if missing:
        print(f"PERINGATAN: {len(missing)} berkas pada manifest tidak ada di {IMG_DIR}: {missing[:5]}")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", type=int, nargs="*", default=[]); ap.add_argument("--unverify", type=int, nargs="*", default=[])
    a = ap.parse_args()
    idx = build(set(a.verify), set(a.unverify))
    INDEX.write_text(json.dumps(dict(sorted(idx.items(), key=lambda kv: int(kv[0]))), ensure_ascii=False, indent=1), encoding="utf-8")
    n_ver = sum(1 for v in idx.values() if v["verified"])
    print(f"{len(idx)} gambar diindeks ({n_ver} terverifikasi, {len(idx) - n_ver} belum) -> {INDEX}")
