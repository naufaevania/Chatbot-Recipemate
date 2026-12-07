# Laporan Audit, Perbaikan, dan Integrasi Menyeluruh Project RecipeMate (Tahap 2–8)

## 1. Ringkasan Hasil Audit

Audit menyeluruh dilakukan terhadap tiga sumber utama:
1. Source code project terbaru di `d:\tugas naw smt 5\recipemate_chatbot` (backend FastAPI, frontend React + Vite + Tailwind, skrip evaluasi, dan suite `pytest`).
2. Arsip `tahap 2 3.zip` berisi notebook asli `FoodDWH_Tahap2_Tahap3_Lengkap.ipynb` beserta 19 file output ML (dataset final, kosakata, slot resep, artefak TF-IDF, dan hasil skenario/evaluasi).
3. Arsip `tahap4_intent_classification(1)_1.zip` berisi kode training `tahap4_intent_classification.py` beserta model (`intent_model.joblib`), label (`intent_labels.joblib`), konfigurasi (`model_config.json`), log, dan laporan evaluasi.

**Temuan inti:**
- File dataset dan artefak model inti dari Tahap 2, 3, dan 4 **sudah identik secara biner (SHA-256 sama persis)** di `backend/data/`.
- Namun, **implementasi algoritma Tahap 3 di `backend/app/recommender.py` sebelumnya hanya hasil rekonstruksi** (bukan dari notebook asli), sehingga menghasilkan ketidakcocokan urutan pada skenario uji Tahap 3 (**44/50** kecocokan peringkat persis, selisih skor hingga `0,0247`).
- Di Tahap 4, `intent_model.joblib` sudah termuat tanpa galat, tetapi `backend/app/intent.py` belum membaca `intent_model_config.json` maupun memverifikasi `intent_labels.joblib`.
- Di Tahap 6 & 7, ditemukan **4 pengujian otomatis (`pytest`) yang gagal** pada alur percakapan multi-turn (pencarian resep mirip, pertanyaan pengetahuan kuliner dengan 2 bahan, modifikasi "lebih tidak pedas", dan mock multi-turn Gemini).
- Di Tahap 8, skrip evaluasi `tahap8_run_tests.py` memiliki *false positive* grounding akibat pembandingan alias bahan yang tidak dinormalisasi di konteks, serta peringatan `Pandas4Warning`.
- Seluruh perbaikan telah diterapkan langsung pada kode, sehingga **kecocokan skenario Tahap 3 menjadi 50/50 dengan selisih skor 0,0000000000**, **metrik Tahap 4 identik 100% (`acc=0,8167`, `macro-F1=0,8152`)**, **pytest lulus 28/28** (1 skipped karena `GEMINI_API_KEY` belum diisi), **Tahap 6 lulus 14/14**, **Tahap 8 lulus 87/87 (100%) dengan grounding 76/76**, dan **frontend lulus typecheck + production build**.

---

## 2. Kondisi Awal Project

- **Tahap 2 (Dataset & Preprocessing):** `recipe_dataset.csv` (1.000 resep), `ingredient_vocabulary.csv` (1.367 bahan termasuk kolom `parent` dan `relation`), `recipe_ingredient_clean.csv`, `recipe_slots.json`, `ingredient_normalization.csv`, dan split intent (`intent_train.csv`, `intent_validation.csv`, `intent_test.csv`) sudah ada dan identik dengan arsip Tahap 2–3.
- **Tahap 3 (Recommendation System):** `tfidf_artifacts.joblib` dan `model_config.json` (`alpha=0.7`, `beta=0.25`) sudah tersedia, tetapi `backend/app/recommender.py` menggunakan rumus rekonstruksi: tidak memakai kolom `relation` (`variant` vs `derived`), tidak mengecualikan slot `garnish`, memakai vektor kueri TF-IDF yang berbeda, dan tidak menggunakan aturan `ALLERGEN_GROUPS` + pengecualian aman dari notebook asli.
- **Tahap 4 (Intent Classification):** `intent_model.joblib` (TF-IDF word+char + LinearSVC C=1.0) dan fungsi `preprocess()` di `backend/app/intent.py` sudah sama dengan `tahap4_intent_classification.py`, tetapi `intent_model_config.json` dan `intent_labels.joblib` belum dibaca oleh `IntentClassifier`.
- **Tahap 5 (Entity Extraction):** `backend/app/extractor.py` (`RuleExtractor` + validator `validate`) berfungsi dengan F1 `0,9804` (bahan) dan `0,9752` (bahan dikecualikan).
- **Tahap 6 (RAG & Conversational System):** `backend/app/rag.py`, `backend/app/chat_service.py`, `backend/app/memory.py`, `backend/app/culinary_knowledge.py`, dan `backend/app/style.py` sudah terhubung, tetapi 3 skenario percakapan gagal pada `test_conversational_intelligence.py`.
- **Tahap 7 (Backend & Frontend):** Backend FastAPI (`backend/app/main.py`) dan Frontend React + Vite (`frontend/src/`) sudah kompatibel pada seluruh kontrak endpoint. `backend/.env` belum memiliki nilai `GEMINI_API_KEY` (kosong), sehingga server berjalan dalam mode offline secara default.
- **Tahap 8 (Evaluasi):** Terdapat folder `backend/evaluasi/` dan `backend/output_tahap8/` yang berisi output eksekusi offline sebelumnya, dengan 5–7 tanda masalah grounding pada `minyak goreng`.

---

## 3. Masalah yang Ditemukan

| No | Tahap | File Terkait | Masalah | Dampak |
|---|---|---|---|---|
| 1 | Tahap 3 | `backend/app/recommender.py` | Kolom `relation` (`variant` vs `derived`) di `ingredient_vocabulary.csv` tidak dibaca; kredit hierarki bersifat dua arah (`0,8`) untuk semua relasi, dan kredit sibling (`0,5`) diberikan ke semua bahan utama tanpa `SUBSTITUTABLE_FAMILIES`. | `kuning telur -> telur` dan `air lemon -> lemon` keliru diberi kredit `0,8` (seharusnya `0,0`); `dada ayam -> ayam` hanya `0,8` (seharusnya `1,0`). |
| 2 | Tahap 3 | `backend/app/recommender.py` | `score_recipe()` tidak mengecualikan slot `garnish` dan hanya menghitung `cakupan_pengguna` pada slot non-opsional; `similarity()` tidak mengulang token `[u]*2` dan ikut memasukkan induk `derived`. | Urutan rekomendasi hanya cocok 44/50 terhadap `skenario_top5.csv` (meleset pada S04 dan S06) dengan selisih skor hingga `0,0247`. |
| 3 | Tahap 3 | `backend/app/recommender.py` | `avoid_ok()` tidak memakai `ALLERGEN_GROUPS` + frasa aman (seperti `susu kedelai`, `jamur tiram`) dan memeriksa semua bahan resep alih-alih slot wajib beserta opsi alternatifnya. | Resep aman berbahan `susu kedelai` atau yang punya alternatif aman bisa ikut tertolak. |
| 4 | Tahap 4 | `backend/app/intent.py` | `intent_model_config.json` dan `intent_labels.joblib` tidak pernah dibaca; parameter `C`, `random_seed`, `confidence_threshold`, dan `fallback_label` ditulis statis di kode. | File konfigurasi dan label Tahap 4 hanya menjadi pajangan. |
| 5 | Tahap 6 | `backend/app/chat_service.py` & `backend/app/rag.py` | Kalimat `"Ada resep lain yang mirip?"` diklasifikasikan SVM sebagai `cari_pengganti_bahan`, dan pencarian `similar` di `rag.py` bisa kosong jika `prefs` dari giliran sebelumnya ikut terbawa. | Gagal pada `test_multi_turn_7_step_cooking_conversation` giliran ke-7. |
| 6 | Tahap 6 | `backend/app/chat_service.py` | `_resolve_intent_offline()` memblokir `tanya_kuliner` bila `len(ent.bahan) >= 2`, sehingga `"Apa bedanya baking powder dan baking soda?"` masuk ke `rekomendasi_resep`. | Gagal pada `test_culinary_knowledge_questions`. |
| 7 | Tahap 6 | `backend/app/chat_service.py` | `MOD_PATTERN` belum mencakup frasa `"lebih tidak pedas"` / `"kurang pedas"`. | `"Bagaimana cara membuat resep ini lebih tidak pedas?"` keliru masuk ke `cari_resep` (`test_recipe_scaling_and_modifications` gagal). |
| 8 | Tahap 6 | `backend/app/rag.py` | `check_pair(src, rep)` memanggil `rec.credit(src, rep)` terbalik arahnya (seharusnya `rec.credit(rep, src)`: apakah memiliki `rep` memenuhi kebutuhan `src`). | Arah kredit substitusi tidak konsisten dengan definisi searah Tahap 3. |
| 9 | Tahap 7 | `backend/tests/test_gemini_integration.py` | Mock `TurnUnderstanding` memeriksa `"alergi" in prompt_text.lower()` pada seluruh prompt (termasuk ringkasan memori sesi dari giliran sebelumnya). | Giliran ke-2 pada `test_gemini_multi_turn_mock_with_allergy_guardrail` salah memicu cabang giliran ke-1. |
| 10 | Tahap 8 | `backend/scripts/tahap8_run_tests.py` | Fungsi `grounding()` membandingkan bahan hasil normalisasi balasan melawan teks mentah konteks (sehingga alias seperti `"minyak"` -> `"minyak goreng"` dianggap tidak ada di konteks), serta muncul `Pandas4Warning` pada `fillna("")`. | 5 jawaban valid tertandai masalah grounding palsu. |

---

## 4. Perubahan yang Dilakukan

### 4.1. `backend/app/recommender.py` (Penyelarasan Penuh Tahap 2 & Tahap 3)
- **Bagian yang diperbaiki:** Inisialisasi `Recommender`, `normalize()`, `ancestor_chain()`, `credit()`, `score_recipe()`, `similarity()`, `is_forbidden_ingredient()`, `avoid_ok()`, dan pengurutan di `recommend()`.
- **Kondisi sebelum perbaikan:** Menggunakan rumus rekonstruksi yang mengabaikan kolom `relation`, slot `garnish`, `SUBSTITUTABLE_FAMILIES`, pembobotan kueri TF-IDF `[u]*2`, pengecualian aman alergen, serta tie-breaker `cakupan_utama`.
- **Perubahan yang dilakukan:**
  - Membaca kolom `relation` (`variant` / `derived`) dan `n_recipes` dari `ingredient_vocabulary.csv` serta `subcategory_code` dari `ingredient_normalization.csv`.
  - Menerapkan `credit()` searah persis seperti `credit_between()` di notebook Tahap 3 (Langkah 3.1.1) beserta `SUBSTITUTABLE_FAMILIES`.
  - Memperbarui `normalize()` agar mendukung alias `merica -> lada`, `daun sop -> seledri`, dan pemilihan kandidat koreksi ejaan berbasis frekuensi (cutoff `0,80`).
  - Memperbarui `score_recipe()` agar mengecualikan `optional`, `garnish`, dan slot `pantry_only` dari cakupan resep, serta menghitung `cakupan_pengguna` terhadap seluruh bahan non-pantry resep.
  - Memperbarui `similarity()` agar membentuk token kueri `[u] * 2` + induk `variant` saja.
  - Mengintegrasikan `ALLERGEN_GROUPS` (`susu`, `telur`, `kacang`, `ikan`, `seafood`) beserta pengecualian aman (`susu kedelai`, `jamur tiram`, dll.) dan pemeriksaan per slot wajib (`avoid_ok`), sambil tetap mempertahankan dukungan `gluten`.
  - Menambahkan tie-breaker `(-round(skor, 12), -round(cakupan_utama, 12), recipe_key)` pada `recommend()`.
- **Alasan perubahan:** Memastikan mesin rekomendasi di backend identik 100% dengan eksperimen asli Tahap 3 tanpa melatih ulang model.
- **Hubungan dengan tahapan lain:** Hasil skor, normalisasi, dan filter pantangan ini dipakai langsung oleh `extractor.py` (Tahap 5), `rag.py` (Tahap 6), endpoint API (Tahap 7), dan skrip evaluasi (Tahap 8).
- **Hasil pengujian setelah perubahan:** Benchmark terhadap `skenario_top5.csv` (10 skenario × Top-5 = 50 resep) mencapai **50/50 urutan persis** dengan **selisih skor rata-rata `0,0000000000`** dan **selisih maksimum `0,0000000000`**.

### 4.2. `backend/app/intent.py` (Integrasi Penuh Artefak Tahap 4)
- **Bagian yang diperbaiki:** `_load_intent_config()`, `_build()`, `train_from_csv()`, dan `IntentClassifier.__init__()` / `predict()`.
- **Kondisi sebelum perbaikan:** Tidak membaca `intent_model_config.json` maupun `intent_labels.joblib`.
- **Perubahan yang dilakukan:** Memuat `C`, `random_seed`, `confidence_threshold`, dan `fallback_label` dari `backend/data/intent_model_config.json`, serta memverifikasi urutan kelas terhadap `backend/data/intent_labels.joblib`.
- **Alasan perubahan:** Memastikan konfigurasi dan artefak Tahap 4 benar-benar aktif dipakai saat inferensi maupun fallback retraining.
- **Hubungan dengan tahapan lain:** Digunakan langsung di `ChatService.handle()` (Tahap 6 & 7) sebagai tahap pertama pemrosesan pesan.
- **Hasil pengujian setelah perubahan:** Evaluasi pada `intent_test.csv` (780 sampel) menghasilkan **accuracy `0,8167`**, **macro-precision `0,8500`**, **macro-recall `0,8167`**, dan **macro-F1 `0,8152`** — identik dengan `log_output_tahap4.txt`.

### 4.3. `backend/app/rag.py` (Perbaikan Retrieval Resep Mirip & Arah Substitusi Tahap 6)
- **Bagian yang diperbaiki:** `Retriever.search()` (cabang `similar`) dan `Retriever.check_pair()`.
- **Kondisi sebelum perbaikan:** Cabang `similar` mengembalikan hasil kosong jika preferensi dari giliran lama menyaring semua kandidat; `check_pair()` memanggil `rec.credit(src, rep)` terbalik.
- **Perubahan yang dilakukan:** Menambahkan relaksasi bertahap pada pencarian resep mirip (melonggarkan preferensi bawaan lama bila tidak disebut di pesan terbaru, lalu melonggarkan `exclude` hanya ke `{current_key}`), serta membalik argumen `r.credit(rep, src)` agar sesuai arah substitusi.
- **Alasan perubahan:** Menjaga kesinambungan percakapan multi-turn dan akurasi pengecekan pasangan substitusi bahan.
- **Hubungan dengan tahapan lain:** Terhubung ke `ChatService` (Tahap 6), `/api/chat` (Tahap 7), dan pengujian multi-turn (Tahap 8).
- **Hasil pengujian setelah perubahan:** `test_multi_turn_7_step_cooking_conversation` dan `scripts.tahap6_rag_conversation` (14/14) lulus penuh.

### 4.4. `backend/app/chat_service.py` (Perbaikan Resolusi Intent Kontekstual Tahap 6)
- **Bagian yang diperbaiki:** `MOD_PATTERN` dan `_resolve_intent_offline()`.
- **Kondisi sebelum perbaikan:** `"Ada resep lain yang mirip?"` masuk ke `cari_pengganti_bahan`; `"Apa bedanya baking powder dan baking soda?"` masuk ke `rekomendasi_resep`; `"Bagaimana cara membuat resep ini lebih tidak pedas?"` masuk ke `cari_resep`.
- **Perubahan yang dilakukan:**
  - Memperluas `MOD_PATTERN` untuk menangkap `"lebih tidak pedas"`, `"kurang pedas"`, dan `"biar tidak pedas/manis/asin"`.
  - Menambahkan aturan prioritas untuk permintaan resep mirip/lain (`"resep/masakan ... mirip/serupa/lain"`) agar diarahkan ke `cari_resep` (bukan substitusi bahan).
  - Menambahkan deteksi pertanyaan pengetahuan kuliner eksplisit (`"apa beda"`, `"bedanya"`, `"perbedaan"`, `"kenapa"`, `"fungsi"`, dll.) agar tetap masuk ke `tanya_kuliner` meski memuat ≥2 nama bahan.
- **Alasan perubahan:** Memperbaiki kesalahan routing intent di mode offline maupun fallback saat Gemini tidak aktif.
- **Hubungan dengan tahapan lain:** Memperbaiki orkestrasi antara output SVM Tahap 4, `RuleExtractor` Tahap 5, dan `Retriever` Tahap 6.
- **Hasil pengujian setelah perubahan:** Seluruh 8 pengujian di `test_conversational_intelligence.py` lulus (8/8).

### 4.5. `backend/tests/test_gemini_integration.py` (Perbaikan Mock Multi-Turn)
- **Bagian yang diperbaiki:** Handler mock pada `test_gemini_multi_turn_mock_with_allergy_guardrail`.
- **Kondisi sebelum perbaikan:** Mengecek `"alergi"` pada keseluruhan prompt (termasuk ringkasan sesi), sehingga giliran ke-2 salah merespons sebagai giliran ke-1.
- **Perubahan yang dilakukan:** Mengecek hanya bagian setelah `"PESAN TERBARU PENGGUNA:"` pada prompt.
- **Hasil pengujian setelah perubahan:** Seluruh 3 uji mock Gemini lulus (1 uji live di-skip karena `GEMINI_API_KEY` belum terisi).

### 4.6. `backend/scripts/tahap8_run_tests.py` (Perbaikan Grounding Check & Pandas Warning)
- **Bagian yang diperbaiki:** Pembacaan CSV `test_questions.csv` (`dtype=str`) dan fungsi `grounding()`.
- **Kondisi sebelum perbaikan:** Muncul `Pandas4Warning` dan 5 false positive grounding pada alias `"minyak goreng"`.
- **Perubahan yang dilakukan:** Menggunakan `dtype=str` saat membaca CSV dan membandingkan bahan hasil normalisasi balasan dengan himpunan bahan hasil normalisasi konteks + pesan (`ctx_ings`).
- **Hasil pengujian setelah perubahan:** Evaluasi Tahap 8 berjalan tanpa peringatan pandas, lulus **87/87 (100%)**, dan grounding **76/76 (100%)**.

### 4.7. `backend/tests/test_tahap2_3_4_integration.py` (Penambahan Uji Integrasi Otomatis Tahap 2–4)
- **Perubahan yang dilakukan:** Menambahkan 4 pengujian regresi otomatis untuk memverifikasi integritas dataset Tahap 2, kredit searah + keamanan alergen + reproduksi persis skenario Tahap 3 (`S01`, `S04`, `S06`, `S10`), serta konsistensi model + metrik test set Tahap 4.
- **Hasil pengujian:** 4/4 lulus.

---

## 5. Daftar File yang Ditambahkan

1. `backend/tests/test_tahap2_3_4_integration.py` — Suite pengujian otomatis integrasi Tahap 2, 3, dan 4.
2. `LAPORAN_PERBAIKAN_RECIPMATE.md` — Dokumentasi lengkap hasil audit, perbaikan, pengujian, dan panduan menjalankan project.
3. Output hasil eksekusi ulang skrip evaluasi:
   - `backend/output_tahap5/` (`entity_extraction_schema.json`, `entity_extraction_examples.json`, `entity_extraction_metrics.csv`)
   - `backend/output_tahap6/` (`rag_checks.json`, `conversation_transcript.md`)
   - Pembaruan hasil di `backend/output_tahap8/` (`laporan_pengujian.md`, `hasil_pengujian.csv`, `ringkasan_kategori.csv`, `evaluasi_rekomendasi.csv`, `grounding_check.csv`, `rubrik_penilaian_manual.csv`)

---

## 6. Daftar File yang Diubah

1. `backend/app/recommender.py` — Penyelarasan penuh algoritma pencocokan, TF-IDF cosine, dan filter pantangan Tahap 3.
2. `backend/app/intent.py` — Integrasi `intent_model_config.json` dan verifikasi `intent_labels.joblib` Tahap 4.
3. `backend/app/rag.py` — Perbaikan fallback pencarian resep mirip dan arah `check_pair()`.
4. `backend/app/chat_service.py` — Perbaikan pola modifikasi resep, routing pertanyaan kuliner eksplisit, dan routing permintaan resep mirip/lain.
5. `backend/scripts/tahap8_run_tests.py` — Perbaikan `Pandas4Warning` dan perbandingan normalisasi bahan pada `grounding()`.
6. `backend/tests/test_gemini_integration.py` — Perbaikan pembacaan pesan terbaru pada mock multi-turn Gemini.
7. `README.md` — Pembaruan dokumentasi agar sesuai dengan kondisi terbaru project dan panduan menjalankan di Windows/VS Code.

---

## 7. Daftar File yang Tidak Digunakan Saat Runtime (Tetap Dipertahankan, Tidak Dihapus)

1. `backend/.venv_local/` — Virtual environment Python 3.14 dari mesin sebelumnya (`C:\Users\Mayy\...`); tidak dapat dijalankan di mesin ini karena path interpreter asalnya tidak ada. Gunakan `backend/.venv/` (Python 3.12.10) yang aktif dan lengkap.
2. `backend/evaluasi/` — Salinan output evaluasi Tahap 8 dari pengerjaan sebelumnya; dipertahankan sebagai arsip historis, sementara skrip `scripts/tahap8_run_tests.py` menulis hasil terbaru ke `backend/output_tahap8/`.
3. `backend/entity_extraction/` dan `backend/retrieval_rag/` — Arsip hasil Tahap 5 dan Tahap 6 sebelumnya; dipertahankan untuk referensi laporan, sementara eksekusi ulang skrip `scripts/tahap5_entity_extraction.py` dan `scripts/tahap6_rag_conversation.py` menulis ke `backend/output_tahap5/` dan `backend/output_tahap6/`.
4. `frontend/package-lock.json` vs `frontend/pnpm-lock.yaml` — Terdapat dua lockfile manajer paket; keduanya dibiarkan agar pengguna bebas memakai `npm` maupun `pnpm`.
5. File-file eksperimen dan grafik di dalam ZIP (`FoodDWH_Tahap2_Tahap3_Lengkap.ipynb`, `evaluasi_*.csv/png`, `confusion_matrix_intent.png`, `error_analysis.csv`, `model_comparison.csv`) — Merupakan artefak dokumentasi/eksperimen Google Colab yang tidak perlu dimuat saat runtime aplikasi, namun seluruh hasil model/dataset turunannya sudah terintegrasi penuh di `backend/data/`.

---

## 8. Pemetaan Integrasi Tahap 2–8

| Tahap | Artefak / Sumber Asli | Modul Terintegrasi di Project | Status Integrasi |
|---|---|---|---|
| **Tahap 2** | `recipe_dataset.csv`, `ingredient_vocabulary.csv`, `recipe_ingredient_clean.csv`, `recipe_slots.json`, `ingredient_normalization.csv`, `intent_*.csv` | `backend/app/recommender.py`, `backend/app/recipes.py`, `backend/app/rag.py` | **Terintegrasi penuh** (100% file identik + kolom `relation` & `subcategory_code` aktif dipakai) |
| **Tahap 3** | `tfidf_artifacts.joblib`, `model_config.json`, rumus `FoodDWH_Tahap2_Tahap3_Lengkap.ipynb` | `backend/app/recommender.py` (`Recommender`) | **Terintegrasi penuh** (50/50 exact rank, selisih skor `0,0000000000`) |
| **Tahap 4** | `intent_model.joblib`, `intent_labels.joblib`, `intent_model_config.json`, `preprocess()` | `backend/app/intent.py` (`IntentClassifier`) -> `backend/app/chat_service.py` | **Terintegrasi penuh** (`acc=0,8167`, `macro-F1=0,8152` identik dengan training) |
| **Tahap 5** | Skema `EntityExtraction`, `RuleExtractor`, validasi kosakata | `backend/app/extractor.py`, `backend/app/schemas.py`, `backend/app/gemini_client.py` | **Terintegrasi penuh** (F1 bahan `0,9804`, dikecualikan `0,9752`) |
| **Tahap 6** | Retrieval hibrida, substitusi, modifikasi, pengetahuan kuliner, memori SQLite | `backend/app/rag.py`, `backend/app/chat_service.py`, `backend/app/memory.py`, `backend/app/culinary_knowledge.py`, `backend/app/style.py` | **Terintegrasi penuh** (14/14 cek Tahap 6 + 8/8 uji kecerdasan percakapan lulus) |
| **Tahap 7** | FastAPI REST API + Gemini API + Frontend React/Vite | `backend/app/main.py`, `backend/app/gemini_client.py`, `frontend/src/*` | **Terintegrasi** (API & UI sinkron; Gemini lulus uji mock; mode live menunggu `GEMINI_API_KEY`) |
| **Tahap 8** | Bank 87 pertanyaan uji + grounding check + rubrik manual | `backend/scripts/tahap8_run_tests.py`, `backend/tahap8/test_questions.csv`, `backend/output_tahap8/*` | **Terintegrasi penuh** (87/87 lulus, 76/76 grounding bersih pada mode offline) |

---

## 9. Diagram Alur Kerja RecipeMate Setelah Perbaikan

```mermaid
flowchart TD
    U["Pengguna di Frontend React (Chat / Detail Resep / Explore)"] -->|"POST /api/chat (message, session_id, focus_recipe_id)"| API["FastAPI Backend (app/main.py)"]
    API --> CS["ChatService (app/chat_service.py)"]
    CS <-->|"Baca & simpan riwayat + state sesi"| MEM["Memory SQLite (app/memory.py)"]

    CS --> T4["Tahap 4: IntentClassifier (app/intent.py)\npreprocess() + TF-IDF + LinearSVC\n+ intent_model_config.json"]
    CS --> T5["Tahap 5: Entity Extraction\nGemini TurnUnderstanding (jika API key aktif)\n+ RuleExtractor & validate() (app/extractor.py)"]

    T4 --> NLU["Resolusi Intent & Konteks Sesi\n(modifikasi, kuliner, resep mirip, alergi persisten)"]
    T5 --> NLU

    NLU -->|"Intent pencarian / filter"| T3["Tahap 3: Recommender (app/recommender.py)\nKredit searah + TF-IDF Cosine (alpha=0.7, beta=0.25)\n+ ALLERGEN_GROUPS + Diet + PrefFilter"]
    NLU -->|"Detail / Substitusi / Modifikasi / Kuliner"| T6["Tahap 6: Retriever (app/rag.py)\nRecipeStore + substitusi_umum.json + culinary_knowledge.py"]

    T2["Tahap 2: Dataset & Artefak Final (backend/data/)\nrecipe_dataset, vocabulary, slots, tfidf_artifacts"] --> T3
    T2 --> T6

    T3 --> CTX["Penyusunan Konteks RAG Terstruktur"]
    T6 --> CTX

    CTX -->|"GEMINI_API_KEY aktif"| GEM["Tahap 7: Gemini API (app/gemini_client.py)\nJawaban natural berbasis konteks + anti-halusinasi"]
    CTX -->|"Mode offline / fallback"| STY["Fallback Style Engine (app/style.py)\nJawaban terstruktur dari konteks retrieval"]

    GEM --> OUT["ChatOut (reply, picks, entities, quick_replies, focus_recipe)"]
    STY --> OUT
    OUT --> U
```

---

## 10. Hasil Pengujian

| No | Jenis Pengujian | Perintah / Target | Hasil | Status |
|---|---|---|---|---|
| 1 | Integritas Dataset Tahap 2 | `tests/test_tahap2_3_4_integration.py::test_tahap2_dataset_integrity` | 1.000 resep, 1.367 bahan, kolom `relation`, `alpha=0.7`, `beta=0.25` | **Berhasil** |
| 2 | Benchmark Rekomendasi Tahap 3 vs `skenario_top5.csv` | 10 skenario (`S01`–`S10`), 50 posisi Top-5 | **50/50 urutan persis**, selisih skor rata-rata `0,0000000000` | **Berhasil** |
| 3 | Evaluasi Intent Classification Tahap 4 | `intent_test.csv` (780 sampel) + 5 kalimat uji resmi | `acc=0,8167`, `macro-F1=0,8152`, 13 label, threshold `-0,3` | **Berhasil** |
| 4 | Evaluasi Entity Extraction Tahap 5 | `python -m scripts.tahap5_entity_extraction` | F1 `bahan=0,9804`, F1 `bahan_dikecualikan=0,9752` (480 kalimat) | **Berhasil** |
| 5 | Evaluasi RAG & Multi-Turn Tahap 6 | `python -m scripts.tahap6_rag_conversation` | **14/14** pemeriksaan dialog berantai lulus | **Berhasil** |
| 6 | Suite Pengujian Otomatis Backend (`pytest`) | `pytest tests -v -p no:cacheprovider` | **28 passed, 0 failed**, 1 skipped (`test_live_gemini_multi_turn_connectivity`) | **Berhasil** |
| 7 | Evaluasi Otomatis Tahap 8 | `python -m scripts.tahap8_run_tests` | **87/87 (100%)** lulus, kepatuhan filter **100%**, grounding **76/76 (100%)** | **Berhasil** |
| 8 | Typecheck & Production Build Frontend | `npx tsc --noEmit` & `npx vite build` | 0 error TypeScript; bundle production sukses dalam 2,19 detik | **Berhasil** |
| 9 | Uji Live Gemini API | `test_live_gemini_multi_turn_connectivity` & `/api/gemini-test` | `GEMINI_API_KEY` di `backend/.env` masih kosong | **Belum Diuji** (menunggu API key) |

---

## 11. Kekurangan yang Masih Tersisa

1. **Pengujian Live Gemini API belum dapat dijalankan:** `GEMINI_API_KEY` di `backend/.env` belum diisi. Seluruh jalur integrasi Gemini (retry 429, fallback transparan, pengiriman memori sesi, dan pengaman alergi) sudah diuji menggunakan mock di `tests/test_gemini_integration.py`, tetapi pengujian langsung ke server Google Gemini (termasuk menjalankan ulang `scripts.tahap8_run_tests` dalam mode Gemini) perlu dilakukan setelah Anda mengisi API key yang valid.
2. **Peringatan versi `scikit-learn` saat memuat `tfidf_artifacts.joblib`:** Artefak `tfidf_artifacts.joblib` disimpan dengan `scikit-learn 1.6.1`, sedangkan environment `.venv` saat ini memakai `scikit-learn 1.9.1`. Hasil perhitungan sudah diverifikasi identik 100% (selisih `0,0000000000`), namun `InconsistentVersionWarning` tetap muncul di log saat startup.
3. **Penilaian manual rubrik Tahap 8:** File `backend/output_tahap8/rubrik_penilaian_manual.csv` sudah siap, namun kolom penilaian manual skala 1–5 tetap harus diisi oleh evaluator manusia (minimal 20 sampel) sesuai pedoman akademik.
4. **Keterbatasan bawaan dataset:** Dataset resep tidak memiliki foto asli, durasi memasak resmi, tingkat kepedasan resmi, maupun label diet tersertifikasi; semuanya ditangani secara transparan menggunakan heuristik yang dijelaskan ke pengguna.

---

## 12. Panduan Menjalankan Backend dan Frontend di VS Code (Windows)

Buka folder `d:\tugas naw smt 5\recipemate_chatbot` di VS Code, lalu buka **dua terminal PowerShell** terpisah.

### Terminal 1 — Backend (FastAPI)

```powershell
cd "d:\tugas naw smt 5\recipemate_chatbot\backend"
.\.venv\Scripts\Activate.ps1
```

*(Opsional, agar jawaban memakai Google Gemini API)*: buka file `backend\.env`, lalu isi baris:
```env
GEMINI_API_KEY=masukkan_api_key_gemini_anda_di_sini
```

Jalankan server backend (gunakan `python -m uvicorn` agar tetap jalan meski folder `.venv` pernah dipindahkan):
```powershell
python -m uvicorn app.main:app --reload --port 8000
```

Verifikasi backend di browser:
- `http://localhost:8000/api/health` -> pastikan `"status": "ok"`, `"n_recipes": 1000`, dan `"gemini_enabled": true` (jika API key sudah diisi).
- `http://localhost:8000/api/gemini-test` -> untuk mengecek koneksi langsung ke Gemini API.
- `http://localhost:8000/docs` -> dokumentasi interaktif Swagger UI.

### Terminal 2 — Frontend (React + Vite)

```powershell
cd "d:\tugas naw smt 5\recipemate_chatbot\frontend"
npm run dev
```
*(Jika memakai `pnpm`, jalankan `pnpm dev`.)*

Buka aplikasi di browser:
- `http://localhost:5173` (semua permintaan `/api` otomatis diteruskan oleh proxy Vite ke `http://localhost:8000`).

### Menjalankan Pengujian & Skrip Evaluasi (di Terminal Backend)

```powershell
cd "d:\tugas naw smt 5\recipemate_chatbot\backend"
.\.venv\Scripts\Activate.ps1

# 1. Seluruh unit & integration tests (Tahap 2-7)
python -m pytest tests -v

# 2. Evaluasi Tahap 5 (Entity Extraction)
python -m scripts.tahap5_entity_extraction

# 3. Evaluasi Tahap 6 (RAG & Multi-turn Conversation)
python -m scripts.tahap6_rag_conversation

# 4. Evaluasi Tahap 8 (96 Pertanyaan Uji & Grounding)
python -m scripts.tahap8_run_tests
```

---

## 13. Pembaruan Fitur Dietary Restriction Awareness & Validasi Kandungan Bahan

Setelah audit Tahap 2–8, ditambahkan perbaikan menyeluruh pada sistem pengelolaan pantangan makanan dan pengecekan kandungan bahan:
- **Modul baru:** `backend/app/dietary.py` (pengenalan pantangan informal/formal, pemisahan kategori `alergi`, `pantangan`, `tidak_suka`, dan `diet`, deteksi pertanyaan kandungan bahan `cek_kandungan_bahan`, audit menyeluruh `audit_recipe_dietary()` untuk bahan utama, tambahan, bumbu/saus, kaldu/olahan, opsional, & nama resep, serta gerbang validasi akhir `validate_picks_final()`).
- **Integrasi:** Terhubung penuh ke `extractor.py`, `memory.py`, `recommender.py`, `rag.py`, `chat_service.py`, `style.py`, `schemas.py`, `gemini_client.py`, serta badge verifikasi di `frontend/src/api.ts` dan `frontend/src/components/RecipeCard.tsx`.
- **Pengujian terbaru:**
  - `python -m pytest tests -v`: **35 passed, 0 failed** (1 skipped live Gemini), termasuk 7 kasus uji di `backend/tests/test_dietary_restrictions.py` (6 skenario utama + variasi bahasa & pemisahan kategori).
  - `python -m scripts.tahap8_run_tests`: **96/96 (100,0%)** lulus (termasuk dialog `T088`–`T096` pantangan & kandungan bahan).
  - `npx tsc --noEmit` & `npx vite build`: lulus 0 error (build 1,66 detik).
