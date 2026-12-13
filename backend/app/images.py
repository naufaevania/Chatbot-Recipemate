"""Gambar resep: indeks id_resep -> berkas gambar + kredit.

Gambar diberi nama {id_resep}_{nama}_{asal}.jpg dan dicari lewat id resep dataset (recipe_key).
Semua gambar saat ini berstatus BELUM DIVERIFIKASI (``verified: false`` pada image_index.json);
ubah menjadi true setelah dicek manual (lihat scripts/build_image_index.py).
"""
from __future__ import annotations
import json
import logging
from .config import IMAGES_DIR, IMAGE_INDEX_PATH, IMAGES_URL_PREFIX

log = logging.getLogger("recipemate.images")


class ImageStore:
    def __init__(self, index_path=IMAGE_INDEX_PATH, images_dir=IMAGES_DIR):
        self.dir = images_dir
        self._idx: dict[int, dict] = {}
        try:
            raw = json.loads(index_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            log.warning("image_index.json tidak ditemukan: kartu resep memakai gradien + emoji")
            return
        for k, v in raw.items():
            f = v.get("file")
            if f and (images_dir / f).is_file():
                self._idx[int(k)] = v
            else:
                log.warning("Gambar resep %s tidak ada di disk, dilewati: %s", k, f)

    def __len__(self) -> int:
        return len(self._idx)

    def has(self, key: int) -> bool:
        return int(key) in self._idx

    def info(self, key: int) -> dict:
        """Field gambar untuk kartu resep. Kosong (None) bila resep belum punya gambar."""
        v = self._idx.get(int(key))
        if not v:
            return {"image_url": None, "image_credit": None, "image_source_url": None, "image_verified": False}
        return {
            "image_url": f"{IMAGES_URL_PREFIX}/{v['file']}",
            "image_credit": v.get("credit") or None,
            "image_source_url": v.get("source_url") or None,
            "image_verified": bool(v.get("verified", False)),
        }
