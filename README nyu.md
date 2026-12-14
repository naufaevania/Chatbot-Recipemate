# 🍳 RecipeMate

**Chatbot rekomendasi resep berbahasa Indonesia yang menggabungkan Machine Learning, Information Retrieval, aturan, dan Generative AI.**

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-1.6.1-F7931E?logo=scikitlearn&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)
![Gemini](https://img.shields.io/badge/Google-Gemini%20API-4285F4?logo=google&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-memory-003B57?logo=sqlite&logoColor=white)

## Tentang RecipeMate

RecipeMate membantu pengguna menemukan masakan dari bahan yang tersedia, menjelajahi 1.000 resep dari 31 negara, dan bertanya lanjutan seputar resep, substitusi bahan, serta teknik memasak.

Daftar rekomendasi berasal dari database resep lokal. Gemini digunakan untuk memahami percakapan dan menyusun jawaban. Jika Gemini tidak tersedia, aplikasi tetap berjalan dengan aturan, model lokal, dan jawaban templat.

## Fitur Utama

| Fitur | Keterangan |
|---|---|
| Rekomendasi dari bahan | Peringkat resep berdasarkan kecocokan bahan dan kemiripan TF-IDF |
| Pencarian resep | Berdasarkan nama masakan di chat, atau nama dan bahan di halaman jelajah |
| Filter negara | Filter asal masakan di halaman jelajah dan melalui chat |
| Alergi, pantangan, dan diet | Alergi, bahan yang dihindari, serta diet vegetarian, vegan, halal, dan pescatarian (berbasis aturan) |
| Preferensi masakan | Pedas, tidak pedas, mudah, cepat, berkuah, goreng, dan manis (perkiraan) |
| Cek kandungan bahan | Menjawab pertanyaan seperti apakah suatu masakan mengandung bahan tertentu |
| Substitusi bahan | Kandidat pengganti dari data bahan dan daftar yang disusun manual |
| Modifikasi resep | Penyesuaian porsi atau rasa. Penjelasan paling lengkap tersedia saat Gemini aktif |
| Percakapan kontekstual | Memahami rujukan seperti "yang kedua" atau "resep itu" |
| Jelajah dan detail resep | Daftar resep, bahan, takaran, langkah memasak, dan tombol salin |
| Favorit | Disimpan di `localStorage` browser |
| Riwayat chat | Sesi dapat dilanjutkan atau dihapus, disimpan di SQLite |
| Salin dan buat ulang | Menyalin jawaban atau meminta jawaban baru |
| Gambar resep | Foto per resep dengan kredit sumber (belum diverifikasi) |
| Resep buatan Gemini (opsional) | Aktif hanya jika `RECIPEMATE_GENERATE_PANTRY_RECIPES=true` |

## Tampilan Aplikasi

Screenshot belum tersedia di repository. Simpan screenshot asli di folder `docs/screenshots/` dengan nama berikut.

| Halaman | Nama berkas |
|---|---|
| Beranda (chat) | `docs/screenshots/chat.png` |
| Jelajah Resep | `docs/screenshots/explore.png` |
| Detail Resep | `docs/screenshots/detail.png` |
| Favorit | `docs/screenshots/favorites.png` |
| Riwayat Chat | `docs/screenshots/history.png` |

<!-- Setelah berkas tersedia, hapus tanda komentar ini.
![Chat RecipeMate](docs/screenshots/chat.png)
![Jelajah Resep](docs/screenshots/explore.png)
![Detail Resep](docs/screenshots/detail.png)
-->

## Teknologi

| Bagian | Teknologi |
|---|---|
| Frontend | React 19, TypeScript, Vite 8, Tailwind CSS 4, Lucide React |
| Backend | Python, FastAPI, Uvicorn, Pydantic |
| Machine Learning dan retrieval | scikit-learn, NumPy, SciPy, pandas, joblib |
| Generative AI | Google Gemini API (`google-genai`) |
| Penyimpanan | SQLite, CSV, JSON |
| Pengujian | pytest |
| Container | Docker, Docker Compose, Nginx |

## Arsitektur AI dan Machine Learning

RecipeMate bukan sepenuhnya Machine Learning dan bukan sepenuhnya Generative AI. Setiap komponen memiliki tugas tersendiri.

| Komponen | Pendekatan | Tugas |
|---|---|---|
| Klasifikasi intent | Machine Learning | Mengenali maksud pesan dengan TF-IDF dan LinearSVC |
| Pemahaman percakapan | Gemini, dengan cadangan aturan | Membaca intent, entitas, dan rujukan konteks |
| Ekstraksi entitas cadangan | Aturan | Kamus, sinonim, regex, dan koreksi salah ketik |
| Rekomendasi resep | Information Retrieval | Pencocokan bahan dan cosine similarity TF-IDF |
| Validasi pantangan | Aturan | Memeriksa bahan resep sebelum ditampilkan |
| Penyusunan jawaban | Gemini atau templat | Menulis jawaban dari hasil retrieval dan memori |
| Memori percakapan | SQLite | Menyimpan pesan, resep aktif, dan preferensi sesi |

### 1. Klasifikasi Intent

- **Fitur:** gabungan TF-IDF kata (n-gram 1 sampai 2) dan TF-IDF karakter `char_wb` (n-gram 2 sampai 5) dengan `sublinear_tf`.
- **Model:** `LinearSVC(C=1.0)` dengan 13 label intent.
- **Preprocessing:** huruf kecil, angka menjadi `<num>`, penghapusan tanda baca, dan normalisasi slang.
- **Ambang keyakinan:** skor di bawah `-0.3` diberi label `tidak_yakin`.
- **Kompatibilitas:** jika model tersimpan tidak dapat dimuat dengan versi scikit-learn yang terpasang, model dilatih ulang dari data CSV saat server dijalankan.

Saat Gemini aktif, intent dari Gemini diutamakan dan kemudian dikoreksi oleh sejumlah aturan. Model SVM menjadi penentu utama pada mode tanpa Gemini.

### 2. Ekstraksi Entitas

Ekstraksi entitas **tidak menggunakan model ML yang dilatih sendiri**. Gemini menghasilkan JSON terstruktur, lalu nama bahan dinormalisasi ke kosakata dataset. `RuleExtractor` berperan sebagai pengaman dan cadangan. Entitas yang dikenali meliputi bahan, jumlah, satuan, bahan yang dikecualikan, nama resep, negara, diet, preferensi, dan rujukan resep.

### 3. Rekomendasi Resep

```text
kecocokan = (1 - 0,25) × cakupan_bahan_pengguna + 0,25 × cakupan_resep
skor      = 0,7 × kecocokan + 0,3 × cosine_similarity_TF-IDF
```

- Bahan utama berbobot 1,0 dan bahan tambahan 0,3 pada cakupan resep.
- Varian bahan diberi kredit sebagian, misalnya antara `ayam` dan `dada ayam`.
- Air dan es batu dianggap selalu tersedia.
- Pantangan, diet, negara, dan preferensi diterapkan sebagai filter.

Permintaan berdasarkan nama masakan, negara, atau acak memakai jalur pencarian dan filter, tidak selalu memakai rumus di atas.

### 4. Generative AI

Gemini (default `gemini-3.5-flash`) digunakan untuk memahami pesan dengan ringkasan sesi dan riwayat, serta menyusun jawaban dari konteks retrieval. Instruksi sistem meminta Gemini tidak mengarang data resep, tetapi hal tersebut tidak menjamin jawaban selalu bebas kesalahan.

## Alur Sistem

Diagram berikut menggambarkan alur utama. Sapaan, persetujuan singkat, dan topik di luar memasak memiliki jalur yang lebih pendek.

```mermaid
flowchart TD
    U[Pengguna] --> FE[Frontend React]
    FE -->|POST /api/chat| API[FastAPI]
    API --> MEM[(SQLite: riwayat dan state sesi)]
    MEM --> ML[Intent: TF-IDF dan LinearSVC]
    ML --> Q{Pertanyaan kandungan bahan?}
    Q -->|Ya| CHK[Pemeriksaan bahan resep]
    Q -->|Tidak| G{Gemini tersedia?}
    G -->|Ya| NLU[Pemahaman kontekstual Gemini]
    G -->|Tidak atau gagal| RULE[RuleExtractor dan aturan intent]
    NLU --> RET[Retrieval: resep, detail, substitusi, pengetahuan kuliner]
    RULE --> RET
    DB[(Dataset resep dan matriks TF-IDF)] --> RET
    DB --> CHK
    RET --> VAL[Validasi alergi, pantangan, dan diet]
    VAL --> A{Gemini berhasil?}
    CHK --> A
    A -->|Ya| GEN[Jawaban Gemini]
    A -->|Tidak| TPL[Jawaban templat]
    GEN --> SAVE[Simpan ke SQLite]
    TPL --> SAVE
    SAVE --> FE
```

Jika `RECIPEMATE_ONLINE_MODE_REQUIRED=true`, jawaban templat tidak dipakai dan API mengembalikan HTTP 503 saat Gemini gagal.

### Tahapan Pengembangan

| Tahap | Cakupan | Wujud di repository |
|---|---|---|
| 2 | Penyiapan data resep dan bahan | `backend/data/*.csv`, `recipe_slots.json` |
| 3 | Sistem rekomendasi | `recommender.py`, `tfidf_artifacts.joblib` |
| 4 | Klasifikasi intent | `intent.py`, `intent_*.csv`, `intent_model.joblib` |
| 5 | Ekstraksi entitas | `extractor.py`, `schemas.py` |
| 6 | Retrieval dan memori percakapan | `rag.py`, `memory.py` |
| 7 | API, integrasi Gemini, dan antarmuka | `main.py`, `gemini_client.py`, `frontend/` |
| 8 | Pengujian dan evaluasi | `tests/`, `scripts/`, `evaluasi/` |

## Dataset dan Model

| Data | Jumlah |
|---|---|
| Resep | 1.000 |
| Negara asal | 31 |
| Resep per kawasan | Asia 456, Eropa 349, Amerika 171, Afrika 24 |
| Entri kosakata bahan | 1.367 |
| Baris bahan resep | 11.677 |
| Data intent latih, validasi, uji | 3.640, 780, 780 |
| Berkas foto resep | 1.000 |

| Artefak di `backend/data/` | Fungsi |
|---|---|
| `intent_model.joblib`, `intent_labels.joblib` | Model dan label intent |
| `intent_model_config.json` | Konfigurasi klasifikasi intent |
| `tfidf_artifacts.joblib` | Vectorizer dan matriks TF-IDF resep |
| `model_config.json` | Bobot rekomendasi |
| `substitusi_umum.json` | Pengetahuan substitusi yang ditulis manual |
| `image_index.json`, `image_manifest.csv` | Indeks, sumber, lisensi, dan kredit foto |

Notebook pelatihan dan penyiapan data Tahap 2 sampai 4 tidak disertakan dalam repository.

### Sumber dan Lisensi Foto

Foto berasal dari beberapa sumber, antara lain Wikimedia Commons, TheMealDB, Wikipedia, pencarian gambar, dan situs resep pihak ketiga. **Seluruh foto masih berstatus belum diverifikasi** dan sebagian mungkin tidak sesuai dengan hidangannya.

Menurut `image_manifest.csv`, terdapat 25 foto berkelas `HAK_CIPTA_SITUS`, 52 `UNVERIFIED`, dan 7 `UNKNOWN`. Foto tersebut perlu diperiksa atau diganti sebelum project digunakan secara publik.

## Struktur Project

```text
Chatbot-Recipemate/
├── backend/
│   ├── app/                  # API, orkestrasi chat, ML, retrieval, Gemini
│   ├── data/                 # Dataset, model, dan foto resep
│   ├── entity_extraction/    # Skema, contoh, dan metrik ekstraksi entitas
│   ├── retrieval_rag/        # Hasil uji percakapan
│   ├── evaluasi/             # Bank pertanyaan dan laporan pengujian
│   ├── scripts/              # Skrip evaluasi dan indeks gambar
│   ├── tests/                # Pengujian pytest
│   ├── .env.example
│   ├── Dockerfile
│   ├── requirements.txt
│   └── requirements.lock.txt
├── frontend/
│   ├── src/                  # Komponen dan klien API
│   ├── Dockerfile
│   ├── package.json
│   └── vite.config.ts
├── docs/
└── docker-compose.yml
```

## Instalasi di Windows (VS Code dan PowerShell)

### Prasyarat

- Git
- Python 3.12 (disarankan, sesuai `requirements.lock.txt` dan Dockerfile)
- Node.js `^20.19.0` atau `>=22.12.0`
- API key Gemini (opsional), dapat dibuat di [Google AI Studio](https://aistudio.google.com/apikey)

### Clone Repository

Ukuran repository cukup besar karena memuat foto resep.

```powershell
git clone https://github.com/naufaevania/Chatbot-Recipemate.git
cd Chatbot-Recipemate
code .
```

### Terminal 1: Backend

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.lock.txt
Copy-Item .env.example .env
```

Jika PowerShell menolak aktivasi virtual environment, jalankan perintah ini lalu aktifkan kembali.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Isi `GEMINI_API_KEY` di `backend/.env` bila ingin mengaktifkan Gemini, lalu jalankan server.

```powershell
python -m uvicorn app.main:app --reload --port 8000
```

- API: http://localhost:8000
- Dokumentasi interaktif: http://localhost:8000/docs
- Status layanan: http://localhost:8000/api/health

Untuk versi Python yang lebih baru, gunakan `requirements.txt`. Jalur tersebut belum diuji pada audit ini.

### Terminal 2: Frontend

```powershell
cd frontend
npm ci
npm run dev
```

Buka http://localhost:5173. Permintaan `/api` diteruskan oleh Vite ke `http://127.0.0.1:8000`.

## Environment Variables

Backend membaca konfigurasi dari `backend/.env`.

| Variabel | Default | Fungsi |
|---|---|---|
| `GEMINI_API_KEY` | kosong | Kredensial Gemini. Kosong berarti mode tanpa Gemini |
| `GEMINI_MODEL` | `gemini-3.5-flash` | Model Gemini |
| `GEMINI_THINKING_LEVEL` | `low` | Tingkat penalaran untuk Gemini 3 ke atas |
| `GEMINI_THINKING_BUDGET` | `0` | Untuk model Flash sebelum Gemini 3 |
| `GEMINI_TEMPERATURE` | `0.45` | Diabaikan untuk Gemini 3 ke atas |
| `GEMINI_TIMEOUT_S` | `25` | Batas waktu permintaan (detik) |
| `GEMINI_MAX_RETRIES` | `2` | Percobaan ulang untuk gangguan sementara |
| `MEMORY_TURNS` | `8` | Jumlah giliran sebagai memori (`.env.example` mengisi `6`) |
| `TOP_K` | `3` | Jumlah rekomendasi |
| `INTENT_THRESHOLD` | `-0.3` | Ambang intent cadangan. Nilai di `intent_model_config.json` diutamakan |
| `CORS_ORIGINS` | localhost port 5173 dan 8443 | Origin yang diizinkan |
| `RECIPEMATE_ONLINE_MODE_REQUIRED` | `false` | Mewajibkan jawaban Gemini |
| `RECIPEMATE_GENERATE_PANTRY_RECIPES` | `false` | Mengaktifkan resep buatan Gemini |
| `RECIPEMATE_ALLOW_REMOTE_SESSIONS` | `false` | Mengizinkan API sesi dari luar localhost |
| `RECIPEMATE_DB` | `backend/recipemate.db` | Lokasi database sesi |
| `RECIPEMATE_DATA_DIR` | `backend/data` | Lokasi dataset dan model |
| `RECIPEMATE_IMAGES_DIR` | `<data>/images` | Lokasi foto |
| `RECIPEMATE_IMAGE_INDEX` | `<data>/image_index.json` | Lokasi indeks foto |

Frontend menggunakan `VITE_API_URL` (kosong untuk proxy lokal). Proxy Vite dapat diubah melalui `VITE_API_PROXY`.

## Dokumentasi API

| Method | Endpoint | Fungsi |
|---|---|---|
| `POST` | `/api/chat` | Mengirim pesan |
| `POST` | `/api/chat/regenerate` | Membuat ulang jawaban terakhir |
| `GET` | `/api/recipes?q=&country=&page=&size=` | Daftar dan pencarian resep (`size` maksimal 60) |
| `GET` | `/api/recipes/{id}` | Detail resep |
| `GET` | `/api/countries` | Daftar negara |
| `GET` | `/api/images/{berkas}` | Foto resep |
| `GET` | `/api/sessions` | Daftar sesi |
| `GET` | `/api/sessions/{id}` | Isi sesi |
| `DELETE` | `/api/sessions/{id}` | Menghapus sesi |
| `GET` | `/api/health` | Status layanan |
| `GET` | `/api/gemini-test` | Diagnosis koneksi Gemini |

Contoh isi permintaan `POST /api/chat`:

```json
{
  "message": "Aku punya telur dan tahu",
  "session_id": null,
  "focus_recipe_id": null,
  "clear_focus": false
}
```

Respons memuat `session_id` dan `owner_token`. Untuk melanjutkan, membaca, atau menghapus sesi, kirim token tersebut melalui header `X-RecipeMate-Owner`.

## Pengujian dan Evaluasi

### Menjalankan Pengujian

Jalankan dari folder `backend` dengan virtual environment aktif.

```powershell
python -m pytest tests -v
python -m scripts.tahap5_entity_extraction
python -m scripts.tahap6_rag_conversation
python -m scripts.tahap8_run_tests
```

Ketiga skrip evaluasi **menimpa berkas hasil** di `entity_extraction/`, `retrieval_rag/`, dan `evaluasi/`. Jika API key terisi, skrip akan memanggil Gemini dan memakai kuota. Tes live Gemini hanya berjalan jika `RECIPEMATE_RUN_LIVE_GEMINI=1`.

### Hasil Verifikasi (14 Desember 2026)

Diuji pada Linux dengan Python 3.12.3 dan Node.js 22, tanpa API key Gemini.

| Pemeriksaan | Hasil |
|---|---|
| pytest | 66 lulus, 2 dilewati (tes live Gemini) |
| Akurasi intent, 780 data uji | 81,67% (macro F1 0,815) |
| Akurasi intent dengan ambang `-0.3` | 77,44% (`tidak_yakin` dihitung salah) |
| Entitas `bahan`, aturan, 480 kalimat | Precision 0,972, recall 0,925, F1 0,948 |
| Entitas `bahan_dikecualikan`, aturan | Precision 0,843, recall 0,983, F1 0,908 |
| Skenario percakapan Tahap 6 | 13 dari 14 pemeriksaan lulus |
| Bank pertanyaan Tahap 8 | 96 dari 96 pemeriksaan otomatis lulus |
| Type check dan build frontend | Berhasil |

Catatan untuk membaca hasil:

- Pemeriksaan Tahap 6 yang gagal terkait `focus_recipe_id`. Kode saat ini sengaja tidak menampilkan ulang kartu resep yang sedang dibuka, sehingga ekspektasi skrip kemungkinan belum diperbarui.
- Data intent memiliki kolom `template_id`, yang menunjukkan data dibentuk dari templat. Angka di atas belum tentu mewakili percakapan pengguna nyata.
- Kelulusan Tahap 8 adalah pemeriksaan perilaku pada sejumlah skenario, bukan ukuran akurasi chatbot secara umum.
- Kualitas jawaban Gemini belum diukur. Berkas `evaluasi/rubrik_penilaian_manual.csv` tersedia untuk penilaian manual.

## Deployment

Repository menyediakan konfigurasi Docker Compose untuk backend (port 8000) dan frontend (port 5173).

```powershell
$env:GEMINI_API_KEY = "isi-api-key-anda"
docker compose up --build -d
```

Database sesi disimpan pada volume `recipemate-db`. Konfigurasi Docker **belum diuji** pada audit ini, dan belum ada deployment publik yang diverifikasi.

## Keamanan dan Keterbatasan

### Keamanan

- Jangan commit berkas `.env` atau API key.
- Tidak ada sistem login. Token pemilik sesi hanya pemisah sesi anonim.
- API chat dan sesi hanya menerima localhost secara default. Docker Compose mengubahnya menjadi terbuka, sehingga port perlu dibatasi jika server dapat diakses publik.
- `/api/gemini-test` tidak dilindungi autentikasi dan memanggil Gemini, sehingga dapat menghabiskan kuota.
- Saat Gemini aktif, pesan, riwayat, serta data sesi seperti alergi dan diet dikirim ke layanan Google.

### Keterbatasan

- Validasi alergi dan diet bersifat heuristik. Periksa selalu label bahan, terutama untuk alergi berat.
- Status halal hanya pemeriksaan nama bahan, bukan sertifikasi halal.
- Dataset tidak memuat waktu masak dan tingkat kepedasan resmi.
- Jawaban generatif dapat mengandung kesalahan.
- Favorit hanya tersimpan di browser yang digunakan.

## Catatan Pengembangan

- Jika jawaban terlihat seperti templat, periksa `gemini_last_error` di `/api/health` atau buka `/api/gemini-test`.
- Jika preprocessing intent diubah, model perlu dilatih ulang.
- Setelah memeriksa foto, tandai dengan `python -m scripts.build_image_index --verify <id_resep>`.
- Jeda animasi berpikir dapat diubah melalui `MIN_THINK_MS` di `frontend/src/App.tsx`.
