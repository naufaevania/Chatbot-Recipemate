# RecipeMate (Tahap 5, 6, 7)

Chatbot rekomendasi resep: React + Vite + Tailwind (UI kamu) dan FastAPI (backend).

## Alur satu pesan
1. Intent classification (SVM tahap 4) menebak maksud pesan.
2. Entity extraction (tahap 5): Gemini (JSON terstruktur) lalu divalidasi ke kosakata bahan. Tanpa API key, dipakai ekstraktor aturan.
3. Retrieval (tahap 6): rekomendasi tahap 3 (kecocokan bahan + TF-IDF cosine, alpha 0,7 dan beta 0,25), pencarian nama masakan, filter negara, diet, pantangan, kandidat pengganti bahan.
4. Konteks resep dikirim ke Gemini untuk menyusun jawaban. Tanpa API key, jawaban dibuat dari templat.
5. Memori percakapan (SQLite): riwayat pesan, resep terakhir, filter terakhir ("yang kedua", "resep lain", "yang vegetarian").

## Menjalankan
Backend:
    cd backend
    python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env   # isi GEMINI_API_KEY, lalu: export $(cat .env | xargs)
    uvicorn app.main:app --port 8000

Frontend (terminal lain):
    cd frontend
    pnpm install      # atau npm install
    pnpm dev          # http://localhost:5173, /api diteruskan ke port 8000

Cek `GET /api/health`: `gemini_enabled` harus true bila API key terbaca, dan `gemini_last_error` menunjukkan galat bila ada.

## Endpoint
POST /api/chat {message, session_id?, focus_recipe_id?} | GET /api/recipes?q=&country=&page= | GET /api/recipes/{id} | GET /api/countries | GET /api/sessions | GET /api/sessions/{id} | DELETE /api/sessions/{id}

## Skrip uji (tahap 5 dan 6)
    python -m scripts.tahap5_entity_extraction   # output_tahap5/
    python -m scripts.tahap6_rag_conversation    # output_tahap6/
    pytest tests
Jika GEMINI_API_KEY diisi, kedua skrip otomatis memakai Gemini.

## Tahap 8: pengujian dan evaluasi
    python -m scripts.tahap8_run_tests
Membaca `backend/tahap8/test_questions.csv` (87 pertanyaan, 6 kategori: bahan tersedia, cuisine, preferensi, bahan alternatif, pertanyaan lanjutan, pengaman) dan menulis ke `backend/output_tahap8/`:
laporan_pengujian.md, hasil_pengujian.csv, ringkasan_kategori.csv, evaluasi_rekomendasi.csv, grounding_check.csv, rubrik_penilaian_manual.csv.
Dengan GEMINI_API_KEY terisi, skrip memberi jeda 6 detik per pertanyaan (ubah lewat TEST_DELAY) supaya tidak kena batas kuota.
Hasil yang ada di zip dijalankan dalam mode offline (tanpa Gemini). Jalankan ulang dengan API key untuk menguji Gemini.

## Jika jawaban terlihat seperti templat ("Ini rekomendasi resep untukmu: 1. ...")
Itu berarti pemanggilan Gemini gagal dan sistem memakai jawaban cadangan. Buka `http://localhost:8000/api/gemini-test` untuk melihat galat aslinya (key salah, kuota habis, model tidak tersedia, dan sebagainya), atau lihat `gemini_last_error` di `/api/health`.

## Catatan penting
- Efek "sedang berpikir": jeda minimum 1,6 detik dengan status bertahap, lalu jawaban muncul kata demi kata (klik gelembung untuk melewatkan). Atur `MIN_THINK_MS` di `frontend/src/App.tsx`.
- `backend/data/substitusi_umum.json` berisi pengetahuan pengganti bahan yang ditulis manual (bukan dari dataset). Verifikasi sebelum dikutip di laporan akademik. Jawaban bertanda "umum" berasal dari file ini.
- Rumus kecocokan tahap 3 direkonstruksi dari file output (skenario_top5.csv, model_config.json, tfidf_artifacts.joblib), bukan dari kode asli: 46 dari 50 resep top-5 sama, selisih skor rata-rata 0,015.
- Preferensi pedas, mudah, dan cepat adalah perkiraan: pedas dari adanya bahan cabai/sambal, mudah dan cepat dari jumlah bahan dan langkah yang sedikit (data tidak memuat tingkat kepedasan atau waktu masak).
- Dataset tidak punya foto, waktu masak, dan tingkat kesulitan. Kartu resep memakai gradien + emoji per negara.
- Filter diet (vegetarian, vegan, halal, pescatarian) adalah heuristik dari kategori bahan, bukan label resmi. Untuk alergi berat, tetap periksa bahan sendiri.
- Versi Figma Make dari vite.config.ts diganti konfigurasi standar karena bergantung pada .figma/make/site.json.
