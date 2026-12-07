# Laporan Pengujian Tahap 8

- Mode jawaban: **templat offline (GEMINI_API_KEY belum diisi)**
- Jumlah pertanyaan: 96 (termasuk 13 dialog berantai)
- Lulus pemeriksaan otomatis: **96/96 (100.0%)**

## Hasil per kategori

| Kategori | Jumlah | Lulus | % |
|---|---|---|---|
| 1_bahan_tersedia | 12 | 12 | 100.0 |
| 2_cuisine | 10 | 10 | 100.0 |
| 3_preferensi | 16 | 16 | 100.0 |
| 4_bahan_alternatif | 11 | 11 | 100.0 |
| 5_pertanyaan_lanjutan | 28 | 28 | 100.0 |
| 6_pengaman_dan_edge | 19 | 19 | 100.0 |

## Kualitas rekomendasi

- Rekomendasi berbasis bahan (12 pertanyaan): rata-rata cakupan bahan pengguna pada resep teratas **0.933**, rata-rata top-3 **0.879** (1.0 = semua bahan pengguna terpakai).
- Kepatuhan filter (negara, diet, preferensi, pantangan): **100.0%** resep yang ditampilkan memenuhi seluruh filter (35 pertanyaan berfilter).

## Kesesuaian jawaban dengan konteks resep

- Jawaban yang dicek: 81; tanpa masalah: **80/81**.
- Sumber jawaban: {'templat': 80, 'baku': 11, 'profil_pantangan': 4, 'validasi_bahan': 1}.
- **Catatan:** mode offline memakai templat dari hasil retrieval, sehingga pemeriksaan ini belum menguji Gemini. Jalankan ulang dengan GEMINI_API_KEY untuk menilai Gemini.

Jawaban yang ditandai:

- T094 "Rekomendasikan makanan Thailand.": {"bahan_tidak_ada_di_konteks": ["saus ikan thailand"]}

## Pertanyaan yang gagal

Tidak ada.

## Penilaian manual

Isi `rubrik_penilaian_manual.csv` (skala 1-5 untuk relevansi, keakuratan, kelengkapan, bahasa, serta tandai halusinasi) untuk minimal 20 sampel, lalu hitung rata-ratanya sebagai skor kualitas jawaban.