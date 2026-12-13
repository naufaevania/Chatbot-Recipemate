# RecipeMate (Tahap 5, 6, 7)

Chatbot rekomendasi resep: React + Vite + Tailwind (UI kamu) dan FastAPI (backend).

## Alur satu pesan
1. **Intent classification (Tahap 4):** `IntentClassifier` (`TF-IDF word+char + LinearSVC C=1.0`) membaca `intent_model.joblib`, `intent_labels.joblib`, dan `intent_model_config.json` dengan preprocessing identik saat training.
2. **Entity extraction (Tahap 5):** Gemini `TurnUnderstanding` (JSON terstruktur) + pengaman & fallback `RuleExtractor` divalidasi ke kosakata bahan Tahap 2.
3. **Retrieval & Rekomendasi (Tahap 3 & 6):** Mesin rekomendasi Tahap 3 (`credit` hierarki searah `variant`/`derived`, `SUBSTITUTABLE_FAMILIES`, TF-IDF cosine kueri `[u]*2`, bobot `alpha=0.7` dan `beta=0.25`, serta `ALLERGEN_GROUPS` + pengecualian aman), pencarian nama masakan, filter negara/diet/preferensi, substitusi bahan, modifikasi resep, dan pengetahuan kuliner.
4. **Generasi jawaban (Tahap 7):** Konteks retrieval + memori sesi dikirim ke Google Gemini API. Tanpa API key, jawaban disusun oleh fallback style engine yang terstruktur dari hasil retrieval.
5. **Memori percakapan (SQLite):** Riwayat pesan, resep aktif, daftar rekomendasi terakhir, alergi persisten, dan preferensi sesi.

## Menjalankan di Windows (VS Code PowerShell)
Backend:
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
# (Opsional) isi GEMINI_API_KEY di backend\.env untuk mengaktifkan Gemini API
python -m uvicorn app.main:app --reload --port 8000
```

Frontend (terminal lain):
```powershell
cd frontend
npm run dev       # atau: pnpm dev -> http://localhost:5173 (/api diteruskan ke port 8000)
```

Cek `GET /api/health`: `gemini_enabled` harus `true` bila API key terbaca, `gemini_verified` menjadi `true` setelah satu panggilan sukses, dan `gemini_last_error` menunjukkan galat bila ada.

## Endpoint
`POST /api/chat {message, session_id?, focus_recipe_id?}` | `POST /api/chat/regenerate {session_id}` | `GET /api/recipes?q=&country=&page=` | `GET /api/recipes/{id}` | `GET /api/images/{berkas}` | `GET /api/countries` | `GET /api/sessions` | `GET /api/sessions/{id}` | `DELETE /api/sessions/{id}` | `GET /api/health` | `GET /api/gemini-test`

## Gambar resep (versi belum diverifikasi)
Setiap resep dapat memiliki satu foto. Gambar dicari lewat **id resep dataset** (`recipe_key`), dan berkasnya diberi nama `{id_resep}_{nama}_{asal}.jpg`, mis. `692_arroz-imperial-con-pollo_amerika-latin.jpg`.

| Berkas | Fungsi |
|---|---|
| `backend/data/images/` | 947 foto (53 resep belum punya foto: lihat `resep_tanpa_gambar.csv` pada zip gambar) |
| `backend/data/image_index.json` | indeks `id_resep -> berkas, kredit, sumber, verified` (dibaca saat server start) |
| `backend/data/image_manifest.csv` | sumber, skor pencarian, kelas lisensi, dan kredit tiap gambar |
| `backend/data/image_attribution.csv` | pembuat, lisensi, dan URL halaman sumber |
| `backend/app/images.py` | `ImageStore`: mengisi `image_url`, `image_credit`, `image_source_url`, `image_verified` pada setiap kartu resep |
| `frontend/src/components/RecipeImage.tsx` | menampilkan foto; bila tidak ada atau gagal dimuat, kembali ke gradien + emoji |

- API: setiap kartu resep (`/api/recipes`, `/api/recipes/{id}`, `picks` dan `focus_recipe` pada `/api/chat`) membawa `image_url` (mis. `/api/images/692_...jpg`), `image_credit`, `image_source_url`, dan `image_verified`. Gambar disajikan dengan cache browser 1 hari. `/api/health` melaporkan `n_images`.
- **Semua gambar saat ini `verified: false`.** Halaman detail menampilkan kredit, tautan sumber, dan catatan "Foto belum diverifikasi". Beberapa gambar memang tidak persis sama dengan hidangannya (otomatis dari pencarian nama), jadi periksa sebelum rilis.
- Setelah memeriksa gambar:
  ```powershell
  cd backend
  python -m scripts.build_image_index --verify 692 684 4   # tandai terverifikasi (status tidak direset saat indeks dibangun ulang)
  python -m scripts.build_image_index --unverify 4         # kembalikan
  ```
  Untuk mengganti gambar: taruh berkas baru di `data/images/` (nama `{id}_{nama}_{asal}.jpg`), ubah kolom `file`/`kredit`/`url_sumber` pada `data/image_manifest.csv`, lalu jalankan `python -m scripts.build_image_index`.
- Variabel lingkungan opsional: `RECIPEMATE_IMAGES_DIR`, `RECIPEMATE_IMAGE_INDEX`. Bila API berada di domain lain, set `VITE_API_URL` agar URL gambar mengikutinya.
- **Lisensi:** gambar berasal dari Wikimedia Commons/Wikipedia (CC BY, CC BY-SA, CC0, dsb.) dan TheMealDB. Kredit wajib tetap tampil di halaman detail; untuk gambar TheMealDB berlaku syarat mereka (kunci gratis hanya untuk pengembangan/edukasi). Periksa kolom `kelas_lisensi` pada `image_manifest.csv` (`UNKNOWN` perlu dicek manual) sebelum dipublikasikan.

## Keamanan sesi
- API chat/sesi (`/api/chat`, `/api/chat/regenerate`, `/api/sessions*`) secara bawaan **hanya menerima klien localhost**. Set `RECIPEMATE_ALLOW_REMOTE_SESSIONS=true` hanya untuk demo yang diakses dari luar (sudah diset di `docker-compose.yml`).
- Setiap percakapan baru mendapat `owner_token` acak yang disimpan frontend di `localStorage` dan dikirim sebagai header `X-RecipeMate-Owner`. Membuka, melanjutkan, membuat ulang, dan menghapus sesi memerlukan token itu. Ini hanya kepemilikan sesi anonim untuk demo, **bukan** pengganti login.
- Error dari Gemini ditampilkan sebagai kategori yang sudah disanitasi, API key tidak pernah dikembalikan oleh `/api/health` maupun `/api/gemini-test`.
- Sesi di `recipemate.db` yang dibuat sebelum fitur ini tidak punya pemilik sehingga tidak muncul di daftar riwayat; hapus `recipemate.db` untuk memulai bersih (file dibuat ulang otomatis).

## Variabel lingkungan
| Variabel | Fungsi | Default |
|---|---|---|
| `GEMINI_API_KEY` | Kredensial Gemini (hanya di server) | kosong = mode offline |
| `GEMINI_MODEL` | Nama model | `gemini-2.5-flash` |
| `RECIPEMATE_ONLINE_MODE_REQUIRED` | Wajib dijawab Gemini; gagal -> HTTP 503, tanpa templat | `false` |
| `RECIPEMATE_GENERATE_PANTRY_RECIPES` | "Aku punya X, Y" dijawab resep buatan Gemini (kartu bahan hijau/merah, tanpa foto) | `false` (memakai resep database + foto) |
| `RECIPEMATE_ALLOW_REMOTE_SESSIONS` | Izinkan API sesi dari non-localhost | `false` |
| `GEMINI_TIMEOUT_S`, `GEMINI_MAX_RETRIES`, `GEMINI_TEMPERATURE`, `GEMINI_THINKING_BUDGET` | Pengaturan panggilan Gemini; error 429 tidak di-retry buta | 25 / 2 / 0.45 / 0 |
| `MEMORY_TURNS`, `TOP_K`, `INTENT_THRESHOLD` | Memori percakapan, jumlah rekomendasi, ambang intent | 8 / 3 / -0.3 |
| `CORS_ORIGINS` | Origin browser yang diizinkan | localhost:5173 dkk. |
| `RECIPEMATE_DB`, `RECIPEMATE_DATA_DIR`, `RECIPEMATE_IMAGES_DIR`, `RECIPEMATE_IMAGE_INDEX` | Lokasi database, data, dan gambar | lihat `config.py` |

## Docker
```powershell
$env:GEMINI_API_KEY = "kunci-server-anda"
$env:CORS_ORIGINS = "http://localhost:5173"
docker compose up --build -d      # backend :8000, frontend :5173
```
Folder `backend/data/images/` ikut ter-build ke image backend. Basis data SQLite disimpan di volume `recipemate-db`. Image backend memakai `backend/requirements.lock.txt` (versi dipin agar cocok dengan model scikit-learn 1.6.1); untuk pengembangan lokal pakai `requirements.txt` (versi longgar, mendukung Python 3.14; model intent dilatih ulang otomatis bila versi scikit-learn berbeda).

## Audit
Audit sebelum penggabungan: `docs/FINAL_AUDIT_REPORT.md` dan `backend/evaluasi/laporan_audit.md` (dari Recipe-Mate-main).

## Skrip uji & evaluasi (Tahap 2–8)
```powershell
python -m pytest tests -v                      # uji integrasi Tahap 2-8 + gambar + keamanan sesi (tes live Gemini bersifat opsional: RECIPEMATE_RUN_LIVE_GEMINI=1)
python -m scripts.tahap5_entity_extraction     # menulis ke backend/entity_extraction/
python -m scripts.tahap6_rag_conversation      # menulis ke backend/retrieval_rag/
python -m scripts.tahap8_run_tests             # menulis ke backend/evaluasi/
```
Jika `GEMINI_API_KEY` diisi di `backend/.env`, skrip otomatis memakai Gemini (dengan jeda `TEST_DELAY=6` detik per pertanyaan pada Tahap 8 untuk menghindari batas kuota).

## Laporan Audit & Perbaikan
Lihat rincian audit, perubahan kode, pemetaan Tahap 2–8, diagram alur kerja, dan hasil pengujian di [`LAPORAN_PERBAIKAN_RECIPMATE.md`](LAPORAN_PERBAIKAN_RECIPMATE.md).

## Jika jawaban terlihat seperti templat ("Ini rekomendasi resep untukmu: 1. ...")
Itu berarti pemanggilan Gemini belum aktif atau gagal, sehingga sistem memakai jawaban cadangan. Buka `http://localhost:8000/api/gemini-test` untuk melihat galat aslinya (key kosong/salah, kuota habis, model tidak tersedia), atau lihat `gemini_last_error` di `/api/health`.

## Catatan penting
- **Keselarasan Tahap 3:** Rumus rekomendasi di `backend/app/recommender.py` sudah diselaraskan penuh dengan notebook asli `FoodDWH_Tahap2_Tahap3_Lengkap.ipynb` (**50/50 urutan Top-5 identik** pada `skenario_top5.csv` dengan selisih skor rata-rata `0,0000000000`).
- **Efek "sedang berpikir":** jeda minimum `750 ms` dengan status bertahap, lalu jawaban muncul kata demi kata (klik gelembung untuk melewatkan). Atur `MIN_THINK_MS` di `frontend/src/App.tsx`.
- `backend/data/substitusi_umum.json` berisi pengetahuan pengganti bahan yang ditulis manual (bukan dari dataset). Jawaban bertanda "umum" berasal dari file ini.
- Preferensi `pedas`, `mudah`, dan `cepat` adalah perkiraan: `pedas` dari bahan cabai/sambal, `mudah` dan `cepat` dari jumlah bahan dan langkah yang sedikit (dataset tidak memuat tingkat kepedasan atau waktu masak resmi).
- Dataset tidak punya waktu masak dan tingkat kesulitan. Foto ditambahkan terpisah (lihat "Gambar resep"); resep tanpa foto memakai gradien + emoji per negara.
- Filter diet (`vegetarian`, `vegan`, `halal`, `pescatarian`) adalah heuristik dari kategori bahan, bukan label resmi. Untuk alergi berat, tetap periksa bahan sendiri.
