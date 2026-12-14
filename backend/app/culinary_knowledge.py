"""Lapisan pengetahuan kuliner tepercaya (teknik memasak, fungsi bahan, penyimpanan, takaran, modifikasi).

Digunakan sebagai konteks pendamping untuk Gemini maupun jawaban terstruktur saat mode offline,
dan selalu dibedakan secara eksplisit dari data resep di database.
"""
from __future__ import annotations
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class KnowledgeEntry:
    id: str
    title: str
    patterns: tuple[str, ...]
    summary: str
    tips: tuple[str, ...]
    search_hint: str | None = None  # kata kunci opsional untuk mencari resep pendukung di database


ENTRIES: tuple[KnowledgeEntry, ...] = (
    KnowledgeEntry(
        id="baking_powder_vs_soda",
        title="Perbedaan Baking Powder dan Baking Soda",
        patterns=(
            r"baking\s*powder", r"baking\s*soda", r"soda\s*kue", r"pengembang",
        ),
        summary=(
            "Keduanya sama-sama bahan pengembang kimia, tetapi cara kerjanya berbeda:\n"
            "- **Baking soda (natrium bikarbonat)**: basa murni, butuh bahan asam (seperti buttermilk, yogurt, air lemon, cuka, atau cokelat bubuk natural) agar bereaksi menghasilkan gas CO₂. Kekuatannya sekitar 3–4 kali lebih kuat daripada baking powder.\n"
            "- **Baking powder**: sudah mengandung basa (baking soda) sekaligus asam kering di dalamnya, sehingga cukup bertemu cairan dan panas untuk mengembang (biasanya double-acting)."
        ),
        tips=(
            "Jika resep hanya memakai baking soda tanpa bahan asam, kue bisa terasa pahit atau berbau sabun.",
            "Umumnya 1 sdt baking powder bisa diganti sekitar 1/4 sdt baking soda + 1/2 sdt bahan asam (seperti air lemon atau cuka), tetapi sebaliknya butuh 3–4x baking powder dan hasilnya bisa sedikit berbeda.",
        ),
    ),
    KnowledgeEntry(
        id="cake_dense",
        title="Penyebab Kue Bantat / Padat",
        patterns=(
            r"bantat", r"kue\s+(?:jadi\s+)?padat", r"cake\s+(?:become\s+)?dense",
            r"tidak\s+mengembang", r"nggak\s+mengembang", r"gak\s+mengembang", r"gagal\s+ngembang",
        ),
        summary=(
            "Kue menjadi bantat/padat biasanya disebabkan oleh satu atau beberapa faktor berikut:\n"
            "1. **Overmixing setelah tepung masuk**: mengaduk adonan terlalu lama membentuk gluten berlebih sehingga tekstur kue keras/padat.\n"
            "2. **Bahan pengembang kedaluwarsa atau takaran kurang**: baking powder/baking soda yang sudah tidak aktif gagal menghasilkan gelembung udara.\n"
            "3. **Suhu bahan dan oven tidak tepat**: telur/mentega terlalu dingin saat dikocok atau oven belum dipanaskan; membuka pintu oven terlalu awal membuat udara mengempis.\n"
            "4. **Terlalu banyak cairan atau tepung**: menakar tepung dengan menyendok padat (tidak diayak/diratakan) membuat adonan terlalu berat."
        ),
        tips=(
            "Pastikan bahan pada suhu ruang sebelum dikocok, aduk tepung dengan teknik lipat (folding) secukupnya saja.",
            "Uji keaktifan baking powder dengan sedikit air hangat (harus berbuih) dan baking soda dengan tetesan cuka/lemon.",
        ),
    ),
    KnowledgeEntry(
        id="authentic_carbonara",
        title="Cara Membuat Carbonara Autentik",
        patterns=(
            r"\bcarbonara\b",
        ),
        summary=(
            "Dalam tradisi kuliner Italia (khususnya Roma), **spaghetti alla carbonara autentik** tidak memakai krim/susu kental, melainkan emulsi dari:\n"
            "- **Pasta** (spaghetti atau rigatoni) yang direbus al dente, plus sedikit air rebusan pasta yang berpati.\n"
            "- **Telur** (kuning telur atau campuran telur utuh dan kuning telur).\n"
            "- **Keju keras parut** (Pecorino Romano atau campuran dengan Parmigiano Reggiano).\n"
            "- **Guanciale** (atau alternatif seperti pancetta/daging asap/beef bacon untuk versi non-babi) beserta lemak lelehannya, dan **lada hitam** yang baru ditumbuk."
        ),
        tips=(
            "Kunci saus creamy tanpa pecah (tidak menjadi telur orak-arik): matikan api atau angkat wajan dari kompor sebelum menuang campuran telur-keju, lalu aduk cepat sambil tuang air rebusan pasta hangat sedikit demi sedikit.",
            "Untuk versi halal, ganti guanciale dengan smoked beef atau daging sapi asap.",
        ),
        search_hint="carbonara",
    ),
    KnowledgeEntry(
        id="heavy_cream_sub",
        title="Pengganti Heavy Cream / Krim Kental",
        patterns=(
            r"heavy\s*cream", r"whipping\s*cream", r"krim\s*kental",
        ),
        summary=(
            "Heavy cream / krim kental (~35–40% lemak) bisa diganti sesuai kebutuhannya:\n"
            "- **Untuk saus gurih/sup**: campur 3/4 bagian susu cair penuh lemak + 1/4 bagian mentega leleh (tidak bisa dikocok jadi whipped cream, tapi pas untuk memasak).\n"
            "- **Susu evaporasi**: memberi kekentalan dan rasa gurih susu tanpa terlalu berlemak.\n"
            "- **Santan kental**: alternatif bebas susu sapi yang gurih untuk kari, sup, atau saus.\n"
            "- **Greek yogurt / krim asam**: cocok untuk saus dingin atau pengental di akhir masak (jangan dididihkan keras agar tidak pecah)."
        ),
        tips=(
            "Jika butuh krim untuk dikocok (whipped topping), hanya whipping cream atau santan dingin bagian kental (coconut cream) yang bisa mengembang.",
        ),
    ),
    KnowledgeEntry(
        id="fried_rice_tips",
        title="Tips Membuat Nasi Goreng Lebih Enak",
        patterns=(
            r"nasi\s+goreng.*(?:enak|sedap|lezat|gurih|wangi|tips|lebih)", r"fried\s+rice\s+taste\s+better",
            r"bikin\s+nasi\s+goreng",
        ),
        summary=(
            "Agar nasi goreng harum, pulen (tidak lembek/menggumpal), dan berbumbu merata:\n"
            "1. **Gunakan nasi dingin/sisa semalam**: kadar airnya lebih rendah sehingga butiran nasi terpisah dan tidak lengket.\n"
            "2. **Api besar dan wajan panas**: tumis bumbu halus/bawang terlebih dahulu hingga harum, lalu besarkan api saat nasi masuk agar ada aroma *smoky* (*wok hei*).\n"
            "3. **Masak komponen terpisah lalu gabung**: orak-arik telur dan tumis protein di awal, sisihkan, baru masukkan nasi.\n"
            "4. **Bumbui bertahap**: masukkan kecap manis/kecap asin di pinggir wajan panas agar sedikit terkaramelisasi sebelum diaduk ke nasi."
        ),
        tips=(
            "Jika hanya punya nasi baru matang, sebarkan di piring lebar dan dinginkan 15–20 menit di kipas/kulkas sebelum digoreng.",
        ),
        search_hint="nasi goreng",
    ),
    KnowledgeEntry(
        id="pancake_no_milk",
        title="Membuat Pancake Tanpa Susu",
        patterns=(
            r"pancake.*tanpa\s+susu", r"pancakes?\s+without\s+milk", r"panekuk.*tanpa\s+susu",
        ),
        summary=(
            "Ya, pancake bisa dibuat tanpa susu sapi! Cairan bisa diganti dengan rasio 1:1 menggunakan:\n"
            "- **Air biasa atau air soda**: hasil lebih ringan dan netral (tambahkan sedikit mentega/minyak atau vanili agar tetap gurih).\n"
            "- **Susu nabati** (susu kedelai, oat milk, almond milk): tekstur paling mendekati susu sapi.\n"
            "- **Santan encer**: memberi aroma gurih lembut.\n"
            "- **Pisang lumat + telur**: untuk pancake 2 bahan tanpa susu maupun tepung."
        ),
        tips=(
            "Diamkan adonan 10–15 menit sebelum dipanggang agar tepung terhidrasi dan pancake tetap lembut meski tanpa susu.",
        ),
        search_hint="pancake",
    ),
    KnowledgeEntry(
        id="leftover_rice",
        title="Ide Mengolah Nasi Sisa",
        patterns=(
            r"nasi\s+(?:sisa|kemarin|dingin|semalam)", r"leftover\s+rice", r"sisa\s+nasi",
        ),
        summary=(
            "Nasi sisa justru sangat bagus untuk beberapa olahan karena teksturnya lebih kering:\n"
            "- **Nasi goreng** (Indonesia, Yangzhou, kimchi fried rice, atau nasi goreng bawang putih).\n"
            "- **Onigiri / nasi kepal panggang (yaki onigiri)** dengan olesan kecap asin.\n"
            "- **Bubur ayam / bubur gurih** dengan merebus nasi sisa dalam kaldu.\n"
            "- **Arancini / bola nasi goreng isi keju** atau perkedel nasi.\n"
            "- **Nasi panggang keju (baked rice)** dengan saus tomat atau krim."
        ),
        tips=(
            "Pastikan nasi sisa disimpan di kulkas (suhu ≤4°C) dan dipanaskan hingga benar-benar panas merata sebelum disajikan (keamanan pangan untuk mencegah *Bacillus cereus*).",
        ),
        search_hint="nasi",
    ),
    KnowledgeEntry(
        id="kitchen_measurements",
        title="Konversi Takaran Dapur Umum",
        patterns=(
            r"(?:takaran|konversi|ukuran)\s+(?:dapur|sendok|cup|gelas|gram|ml|ons)",
            r"\bsdm\b.*(?:ml|gram|sdt)", r"\bcup\b.*(?:ml|gram)", r"berapa\s+(?:ml|gram)\s+(?:dalam\s+)?1\s+(?:sdm|sdt|cup|gelas|ons)",
            r"kitchen\s+measurements",
        ),
        summary=(
            "Panduan takaran dapur standar yang sering dipakai di resep:\n"
            "- **1 sendok teh (sdt)** ≈ 5 ml\n"
            "- **1 sendok makan (sdm)** ≈ 15 ml (= 3 sdt)\n"
            "- **1 cup standar (US/internasional)** ≈ 240 ml (16 sdm)\n"
            "- **1 gelas belimbing Indonesia** ≈ 200–250 ml\n"
            "- **Catatan berat (gram)**: berbeda tergantung kepadatan bahan. Sebagai patokan rata: 1 sdm air/susu ≈ 15 g, 1 sdm tepung terigu ≈ 8–10 g, 1 sdm gula pasir ≈ 12–15 g; 1 cup tepung terigu ≈ 120–125 g, 1 cup gula pasir ≈ 200 g."
        ),
        tips=(
            "Untuk hasil kue yang konsisten, gunakan timbangan digital (gram) terutama untuk tepung, mentega, dan gula.",
        ),
    ),
    KnowledgeEntry(
        id="food_storage",
        title="Penyimpanan Bahan & Kesegaran Makanan",
        patterns=(
            r"(?:cara|tips)\s+(?:simpan|menyimpan|mengawetkan|menjaga\s+kesegaran)",
            r"(?:tahan|awet)\s+berapa\s+lama", r"kulkas|freezer|suhu\s+ruang", r"food\s+storage",
        ),
        summary=(
            "Prinsip dasar menjaga kesegaran dan keamanan bahan masakan:\n"
            "- **Sayuran daun**: cuci hanya saat akan dimasak, atau keringkan tuntas lalu bungkus tisu dapur di wadah tertutup dalam kulkas (tahan 4–7 hari).\n"
            "- **Daging/ayam/ikan mentah**: simpan di chiller (0–4°C) maksimal 1–2 hari, atau bekukan di freezer (-18°C) dalam porsi sekali masak.\n"
            "- **Masakan matang / sisa makanan**: dinginkan maksimal 2 jam di suhu ruang sebelum masuk kulkas wadah tertutup; habiskan dalam 3–4 hari.\n"
            "- **Bumbu aromatik (bawang merah, bawang putih, kentang)**: simpan di tempat kering, sejuk, dan berventilasi (bukan kulkas untuk kentang/bawang utuh)."
        ),
        tips=(
            "Beri label tanggal pada wadah freezer agar mudah menerapkan sistem *first in, first out*.",
        ),
    ),
    KnowledgeEntry(
        id="meal_prep",
        title="Bahan yang Bisa Disiapkan Sebelumnya (Meal Prep)",
        patterns=(
            r"meal\s*prep", r"siapkan\s+(?:sebelumnya|lebih\s+awal|di\s+awal)",
            r"prepare\s+in\s+advance", r"stok\s+bumbu",
        ),
        summary=(
            "Untuk mempercepat waktu masak harian, bahan-bahan ini aman disiapkan sebelumnya:\n"
            "- **Bumbu dasar (merah, putih, kuning)**: haluskan, tumis matang dengan sedikit minyak, simpan di toples kulkas (tahan 1–2 minggu) atau freezer (1–2 bulan).\n"
            "- **Protein marinasi**: potong dan bumbui ayam/daging/tahu, simpan dalam wadah porsi terpisah di kulkas (1–2 hari) atau freezer.\n"
            "- **Sayuran keras (wortel, buncis, brokoli, paprika)**: cuci, keringkan, dan potong sebelum disimpan di wadah kedap udara berlapiskan tisu.\n"
            "- **Kaldu & saus**: buat dalam jumlah banyak lalu bekukan per porsi."
        ),
        tips=(
            "Hindari memotong dan menyimpan bahan yang mudah berubah warna/berair terlalu lama (seperti kentang kupas tanpa direndam atau tomat potong).",
        ),
    ),
    KnowledgeEntry(
        id="make_vegetarian",
        title="Mengubah Resep Menjadi Vegetarian",
        patterns=(
            r"(?:ubah|jadikan|buat|bikin).*(?:versi\s+)?vegetarian", r"make.*vegetarian",
            r"ganti\s+daging.*vegetarian",
        ),
        summary=(
            "Untuk mengadaptasi resep biasa menjadi vegetarian tanpa kehilangan rasa gurih (umami):\n"
            "- **Pengganti daging**: gunakan tahu, tempe, jamur (shiitake, tiram, portobello), nangka muda (untuk rendang/gulai), atau kacang-kacangan (lentil, buncis, chickpea).\n"
            "- **Pengganti kaldu hewani**: pakai kaldu sayuran atau kaldu jamur.\n"
            "- **Pengganti bumbu berbasis ikan/udang** (terasi, kecap ikan, saus tiram): ganti dengan kecap asin, miso, tauco, atau saus tiram vegetarian berbasis jamur."
        ),
        tips=(
            "Panggang atau tumis jamur/tempe hingga kecokelatan terlebih dahulu untuk membangun kedalaman rasa gurih seperti daging.",
        ),
    ),
    KnowledgeEntry(
        id="reduce_spiciness",
        title="Cara Mengurangi Rasa Pedas pada Masakan",
        patterns=(
            r"(?:kurangi|mengurangi|terlalu|kelebihan|tidak\s+terlalu|biar\s+(?:nggak|gak|tidak)\s+terlalu)\s+pedas",
            r"less\s+spicy", r"keasinan|terlalu\s+asin",
        ),
        summary=(
            "Jika ingin membuat resep tidak terlalu pedas atau menyelamatkan masakan yang terlanjur pedas:\n"
            "- **Sebelum memasak**: buang biji dan urat putih cabai (sumber capsaicin terbanyak), gunakan cabai merah besar dibanding cabai rawit, atau kurangi takaran cabai setengahnya.\n"
            "- **Saat sudah terlanjur pedas**: tambahkan komponen lemak/susu (santan, susu, krim, yogurt, keju), sedikit pemanis (gula/madu), asam (jeruk nipis/tomat), atau tambah volume bahan utama/kuah (kentang, tahu, sayuran, kaldu) untuk mengencerkan pedas."
        ),
        tips=(
            "Untuk masakan terlalu asin: tambah air/kaldu tawar, bahan berpati seperti kentang/nasi/pasta, atau sedikit asam/gula untuk menyeimbangkan rasa.",
        ),
    ),
    KnowledgeEntry(
        id="ingredient_function",
        title="Fungsi Bahan Utama dalam Memasak & Baking",
        patterns=(
            r"fungsi\s+(?:telur|tepung|gula|garam|mentega|minyak|ragi|maizena|santan)",
            r"kenapa\s+(?:harus\s+)?pakai\s+(?:telur|garam|gula|mentega|maizena)",
        ),
        summary=(
            "Setiap bahan dasar punya peran struktural dan rasa:\n"
            "- **Telur**: pengikat (binder), pengemulsi (kuning telur menyatukan air & lemak), pengembang mekanis saat dikocok, dan memberi warna/kelembutan.\n"
            "- **Garam**: memperkuat rasa bahan lain dan mengontrol laju fermentasi ragi pada roti.\n"
            "- **Gula**: memberi rasa manis, membantu karamelisasi/warna kecokelatan (reaksi Maillard), dan menjaga kelembapan kue.\n"
            "- **Mentega / Lemak**: memberi rasa gurih, melembutkan remah kue (melapisi gluten), dan membuat tekstur renyah.\n"
            "- **Tepung maizena**: pengental saus/sup yang jernih dan perenyah gorengan."
        ),
        tips=(
            "Karena fungsi ini, mengganti satu bahan (misalnya telur atau mentega) sering mengubah tekstur akhir masakan.",
        ),
    ),
)


def lookup_knowledge(text: str) -> list[KnowledgeEntry]:
    """Cari topik pengetahuan kuliner yang cocok dengan pertanyaan pengguna."""
    low = text.lower()
    hits: list[KnowledgeEntry] = []
    for entry in ENTRIES:
        if any(re.search(pat, low) for pat in entry.patterns):
            hits.append(entry)
    return hits


def format_knowledge_context(entries: list[KnowledgeEntry]) -> str:
    if not entries:
        return ""
    blocks = []
    for e in entries[:2]:
        tips = "\n".join(f"  * {t}" for t in e.tips)
        blocks.append(f"TOPIK: {e.title}\n{e.summary}\nTips praktis:\n{tips}")
    return (
        "PENGETAHUAN KULINER UMUM (bukan berasal dari baris resep database):\n"
        + "\n\n".join(blocks)
    )
