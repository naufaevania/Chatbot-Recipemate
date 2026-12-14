"""Gaya bicara RecipeMate untuk jawaban cadangan (tanpa Gemini) dan tombol balasan cepat.
Dibuat bervariasi dan ngobrol supaya tidak terasa seperti templat kaku.
"""
from __future__ import annotations
import random

START_CHIPS = ["Aku punya telur dan tahu", "Resep masakan Italia", "Aku ingin yang pedas", "Makanan gampang"]

CANNED = {
    "sapaan": [
        "Halo! Aku RecipeMate. Lagi punya bahan apa di dapur, atau lagi pengin masak apa hari ini?",
        "Hai! Siap bantu cari resep dan tips masak. Ceritain aja bahan yang ada, masakan yang kamu pengin, atau negara asal masakannya.",
        "Halo, selamat datang di dapur RecipeMate! Mau masak apa hari ini?",
    ],
    "terima_kasih": [
        "Sama-sama! Kalau mau cari ide masakan lain atau tanya tips masak, tinggal bilang aja ya.",
        "Senang bisa bantu! Selamat memasak, semoga hasilnya enak.",
        "Siap, sama-sama! Kabari aku kalau butuh resep atau saran bumbu lagi.",
    ],
    "pamit": [
        "Sampai jumpa! Selamat memasak dan semoga hasilnya enak.",
        "Dadah! Semoga masakannya sukses dan lezat ya.",
    ],
    "bantuan": [
        "Aku bisa bantu kamu dengan berbagai urusan dapur:\n"
        "- Cari resep dari bahan yang kamu punya (misalnya \"aku punya telur, tepung, dan susu\")\n"
        "- Cari masakan berdasarkan negara, selera (pedas, mudah, cepat), diet (vegetarian, vegan, halal), atau pantangan/alergi\n"
        "- Jelaskan bahan, takaran, cara masak, modifikasi porsi/rasa, hingga pengganti bahan\n"
        "- Jawab pertanyaan kuliner umum (tips masak, fungsi bahan, penyimpanan makanan)\n\n"
        "Mau coba yang mana dulu?"
    ],
    "di_luar_topik": [
        "Hehe, kalau soal itu di luar keahlianku. Aku khusus bantu urusan dapur, resep, bahan, dan teknik memasak. Mau kucarikan resep atau bahas ide masak?",
        "Maaf ya, aku fokusnya di seputar resep dan memasak. Lagi punya bahan apa di dapur atau mau masak apa nih?",
    ],
    "ok_tanpa_konteks": [
        "Siap! Kamu mau lanjut ke apa? Sebut aja bahan yang kamu punya, masakan yang kamu pengin, atau pertanyaan masak lainnya.",
        "Oke! Ceritain dulu bahan di dapurmu atau masakan yang kamu mau, nanti kubantu.",
    ],
    "tolak_tawaran": [
        "Oke, nggak masalah. Kalau butuh ide masakan atau tips lain, tinggal bilang aja ya.",
        "Siap! Kabari aku kalau mau cari resep lainnya.",
    ],
    "tanya_langkah": ["Langkah nomor berapa yang mau kujelaskan lebih detail?"],
    "klarifikasi": [
        "Hmm, aku belum nangkep maksudmu nih. Kamu lagi punya bahan apa di dapur, pengin masakan apa, atau mau tanya seputar teknik masak?",
        "Aku belum yakin maksudnya. Coba ceritain bahan yang kamu punya, nama masakan, negara asal, atau pertanyaan dapurmu ya.",
    ],
}

PREF_LABEL = {
    "pedas": "pedas",
    "tidak_pedas": "tidak pedas",
    "mudah": "mudah",
    "cepat": "cepat",
    "berkuah": "berkuah",
    "goreng": "digoreng",
    "manis": "manis",
}
PREF_OPEN = {
    "pedas": "Lagi pengin yang pedas ya? Ini yang bahan cabainya paling nendang:",
    "mudah": "Biar nggak ribet, ini yang bahannya sedikit dan langkahnya ringkas:",
    "cepat": "Buat yang lagi buru-buru, ini yang paling ringkas:",
    "tidak_pedas": "Oke, yang tidak pedas ya. Coba ini:",
    "berkuah": "Yang berkuah dan hangat, ini pilihannya:",
    "goreng": "Yang digoreng ya, ini ide-idenya:",
    "manis": "Lagi pengin yang manis-manis? Coba ini:",
}


def canned(intent: str, rng: random.Random) -> str:
    return rng.choice(CANNED[intent])


def _join(xs: list[str], n: int = 3) -> str:
    xs = [x for x in xs if x][:n]
    if not xs:
        return ""
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " dan " + xs[-1]


def search_reply(picks: list[dict], f: dict, rng: random.Random, more: bool = False, rand: bool = False) -> str:
    bahan, negara, diet, prefs, excl = (f.get(k) or [] for k in ("bahan", "negara", "diet", "prefs", "excluded"))
    if not picks:
        if f.get("blocked_dish"):
            rest_desc = _join(excl + diet, 5)
            return (
                f"Maaf, aku belum menemukan variasi resep **{f['blocked_dish']}** di database yang bisa dipastikan "
                f"bebas dari pantanganmu ({rest_desc or 'pantangan aktif'}). "
                "Semua resep yang cocok mengandung bahan yang kamu hindari, jadi tidak kutampilkan agar tetap aman. "
                "Mau kucarikan jenis masakan lain yang sesuai pantanganmu?"
            )
        crit = _join(bahan + negara + diet + [PREF_LABEL[p] for p in prefs], 5)
        if excl or diet:
            rest_desc = _join(excl + diet, 5)
            return (
                f"Maaf, aku belum menemukan resep di database untuk {crit or 'kriteria itu'} yang dapat dipastikan "
                f"sesuai pantanganmu ({rest_desc}). Aku tidak menghilangkan pantanganmu demi memaksakan hasil. "
                "Coba ubah bahan, negara, atau jenis masakan lainnya ya."
            )
        return rng.choice([
            f"Waduh, aku belum nemu resep di database yang pas untuk {crit or 'kriteria itu'}. Coba kurangi syaratnya, atau tambah bahan dan negara lain ya.",
            f"Hmm, kombinasi {crit or 'itu'} belum ketemu di koleksiku. Mau coba longgarkan salah satu syaratnya?",
        ])
    if more:
        opener = rng.choice(["Oke, ini pilihan lainnya:", "Ada lagi nih, coba lihat:", "Siap, aku carikan yang beda ya:"])
    elif bahan:
        b = _join(bahan, 4)
        opener = rng.choice([
            f"Dari {b} yang kamu punya, ini yang bisa kamu masak:",
            f"Wah, {b} bisa jadi beberapa hidangan enak, misalnya:",
            f"Dengan {b}, aku punya ide-ide ini:",
        ])
    elif negara:
        n = _join(negara, 2)
        opener = rng.choice([f"Masakan {n}? Boleh banget, coba yang ini:", f"Dari dapur {n}, ini beberapa pilihannya:"])
    elif prefs:
        opener = PREF_OPEN[prefs[0]]
    elif rand:
        opener = rng.choice([
            "Belum ada bahan atau selera khusus, jadi aku pilihkan dulu beberapa ide ya:",
            "Lagi bingung mau masak apa? Ini beberapa ide acak dariku:",
        ])
    else:
        opener = "Ini beberapa pilihan untukmu:"
    notes = []
    if bahan and prefs and not more:
        notes.append("Aku pilih yang " + _join([PREF_LABEL[p] for p in prefs], 3) + ".")
    if (negara or prefs) and diet:
        notes.append("Sudah kusaring untuk yang " + _join(diet, 3) + ".")
    elif diet and not (negara or prefs):
        notes.append("Semuanya sudah kusaring untuk yang " + _join(diet, 3) + ".")
    if excl:
        notes.append("Seluruh bahan resep sudah kuperiksa terhadap pantangan " + _join(excl, 4) + ".")
    lines = []
    has_unverified = False
    for i, p in enumerate(picks, 1):
        tail = ""
        if p.get("matched"):
            tail = f": pakai {_join(p['matched'], 4)} kamu"
        if p.get("missing_main"):
            tail += (", " if tail else ": ") + f"tinggal siapkan {_join(p['missing_main'], 3)}"
        if p.get("optional_ingredients"):
            tail += f" (opsional: {_join(p['optional_ingredients'], 2)})"
        badge = ""
        if p.get("dietary_status") == "belum_terverifikasi":
            has_unverified = True
            dnote = (p.get("dietary_notes") or [""])[0]
            badge = f" — *belum terverifikasi* ({dnote})" if dnote else " — *belum terverifikasi*"
        lines.append(f"{i}. **{p['name']}** ({p['country']}){tail}{badge}")
    if has_unverified:
        notes.append("Catatan: resep bertanda *belum terverifikasi* memakai saus/bumbu/bahan olahan yang komposisinya belum rinci di database, jadi pastikan cek label kemasannya sebelum memasak.")
    caveat = (
        "(Tingkat pedas dan kemudahan kuperkirakan dari bahan dan jumlah langkahnya, ya.)"
        if set(prefs) & {"pedas", "mudah", "cepat"}
        else ""
    )
    closers = [
        "Mau lihat bahan dan cara masak salah satunya? Sebut saja nomornya.",
        "Ada yang menarik? Sebut nomornya, nanti kujabarkan bahan dan cara masaknya.",
    ]
    return "\n".join([opener, *lines, *([" ".join(notes)] if notes else []), *([caveat] if caveat else []), rng.choice(closers)])


def detail_reply(intent: str, d: dict, wanted: list[str], rng: random.Random) -> str:
    name = d["name"]
    if intent == "tanya_cara_masak":
        steps = "\n".join(f"{i}. {s}" for i, s in enumerate(d["steps"][:10], 1))
        more = f"\n(dan {len(d['steps']) - 10} langkah lagi, bisa dilihat lengkap di halaman detail resep)" if len(d["steps"]) > 10 else ""
        return f"{rng.choice(['Oke, ini cara bikin **' + name + '**:', 'Siap, langkah-langkah **' + name + '**:'])}\n{steps}{more}\nAda langkah yang mau dijelaskan lebih detail atau bahan yang ingin diganti?"
    lines = d["ingredients"]
    if intent == "tanya_takaran":
        if wanted:
            sel = [i for i in lines if any(w in i["ingredient"] or i["ingredient"] in w for w in wanted)]
            if sel:
                return f"Untuk **{name}**, takarannya begini:\n" + "\n".join(f"- {i['text']}" for i in sel) + "\nMau sekalian lihat cara masaknya?"
            return f"Hmm, bahan itu nggak ada di **{name}**. Bahan yang dipakai resep ini:\n" + "\n".join(f"- {i['text']}" for i in lines[:12])
        return f"Ini takaran bahan untuk **{name}**:\n" + "\n".join(f"- {i['text']}" for i in lines) + "\nMau sekalian lihat cara masaknya?"
    return (
        f"{rng.choice(['Ini bahan-bahan untuk **' + name + '**:', 'Siapkan bahan berikut untuk **' + name + '**:'])}\n"
        + "\n".join(f"- {i['text']}" for i in lines)
        + f"\n{rng.choice(['Mau lanjut ke cara masaknya?', 'Mau sekalian lihat cara masaknya?'])}"
    )


def substitute_reply(context: str, targets: list[str], rng: random.Random, filt: dict | None = None) -> str:
    filt = filt or {}
    rname = filt.get("recipe_name")
    prefix = f"Untuk resep **{rname}**, " if rname else ""
    if filt.get("replacement"):
        src, rep = _join(targets, 1), filt["replacement"]
        others = [l[2:].split(" (")[0] for l in context.split("\n") if l.startswith("- ") and not l.startswith(f"- {src}:")][:3]
        if filt.get("verdict") == "bisa":
            return f"{prefix}bisa kok! {filt['bukti']} Rasa dan teksturnya bisa sedikit beda, jadi cicip dulu ya. Mau kucarikan resep yang memakai {rep}?"
        alt = f" Pengganti yang kupunya untuk {src}: {_join(others, 3)}." if others else ""
        return f"{prefix}aku belum punya data pasti kalau {rep} cocok menggantikan {src}.{alt} Mau kucarikan resep yang memakai {others[0] if others else rep}?"
    cands = []
    for l in context.split("\n"):
        if l.startswith("- ") and "terpakai di resep" not in l and "tidak tercantum eksplisit" not in l:
            cands.append(l[2:].strip())
    if not cands:
        return f"Hmm, aku belum punya saran pengganti untuk {_join(targets, 2) or 'bahan itu'} di koleksiku. Coba sebutkan bahan lainnya ya."
    status_lines = [l[2:].strip() for l in context.split("\n") if l.startswith("- ") and ("terpakai di resep" in l or "tidak tercantum" in l)]
    status_note = (status_lines[0] + "\n") if status_lines else ""
    return (
        f"{prefix}buat ganti {_join(targets, 2)}, kamu bisa coba:\n"
        + status_note
        + "\n".join(f"- {c}" for c in cands[:6])
        + "\nRasa atau teksturnya bisa sedikit beda, jadi cicip dulu ya. Mau kucarikan resep yang memakai salah satunya?"
    )


def modify_reply(filt: dict, rng: random.Random) -> str:
    d = filt.get("recipe")
    if not d:
        return "Resep mana yang ingin kamu ubah? Pilih atau sebut dulu nama resepnya ya."
    name = d["name"]
    mod = (filt.get("mod_desc") or "").lower()
    servings = filt.get("servings_target")
    lines = [f"Untuk menyesuaikan **{name}**:"]
    if servings:
        lines.append(
            f"- Penyesuaian ke **{servings} porsi**: database resep ini tidak mencantumkan jumlah porsi standar secara eksplisit, "
            "tetapi jika resep dasarnya sekitar 2–4 porsi, kamu bisa mengalikan takaran bahan secara proporsional (misalnya 0,5x untuk mengecilkan atau 2x untuk menggandakan) "
            "dan menyesuaikan waktu masak sedikit di akhir."
        )
        lines.append("Bahan utama yang perlu disesuaikan takarannya:")
        lines.extend(f"- {i['text']}" for i in d["ingredients"][:8])
    elif any(w in mod for w in ("manis", "sweet", "gula")):
        has_sweet = [i["text"] for i in d["ingredients"] if any(s in i["ingredient"] for s in ("gula", "madu", "kecap", "sirup", "pisang", "susu kental"))]
        if has_sweet:
            lines.append(f"- Tambahkan sedikit pemanis yang sudah ada di resep ({', '.join(has_sweet)}), misalnya mulai dari ½–1 sdm bertahap lalu cicip.")
        else:
            lines.append("- Tambahkan pemanis netral seperti ½–1 sdm gula pasir, gula merah, atau madu secara bertahap sambil dicicip agar rasanya seimbang.")
    elif any(w in mod for w in ("tidak pedas", "kurang pedas", "nggak pedas", "gak pedas", "less spicy")):
        lines.append("- Kurangi atau hilangkan cabai/saus pedasnya, buang bijinya bila tetap ingin aroma cabai, atau tambahkan komponen gurih/lembut seperti santan, susu, atau kentang.")
    elif "vegetarian" in mod or "vegan" in mod:
        lines.append("- Ganti protein hewani/kaldu hewani dengan tahu, tempe, jamur, atau kaldu jamur/sayuran agar tetap gurih.")
    else:
        lines.append("- Kamu bisa menyesuaikan bumbu (garam, gula, cabai) secara bertahap sambil mencicipi di akhir proses memasak.")
    if filt.get("knowledge"):
        lines.append("\n" + filt["knowledge"][0].summary)
    return "\n".join(lines)


def culinary_reply(picks: list[dict], filt: dict, rng: random.Random) -> str:
    entries = filt.get("knowledge") or []
    parts = []
    if entries:
        e = entries[0]
        parts.append(f"**{e.title}**\n{e.summary}")
        if e.tips:
            parts.append("Tips praktis:\n" + "\n".join(f"- {t}" for t in e.tips))
    else:
        parts.append(
            "Untuk pertanyaan kuliner ini, aku bisa bantu memberi panduan umum. "
            "Jika ingin jawaban lebih mendalam dan luwes secara percakapan, aktifkan GEMINI_API_KEY di backend ya."
        )
    if picks:
        parts.append(
            "Dari database RecipeMate, ada resep terkait yang bisa kamu lihat:\n"
            + "\n".join(f"{i}. **{p['name']}** ({p['country']})" for i, p in enumerate(picks, 1))
        )
    return "\n\n".join(parts)


def content_check_reply(filt: dict, rng: random.Random) -> str:
    info = filt.get("inspection") or {}
    terms = _join(info.get("queried_terms") or [], 3) or "bahan tersebut"
    dish = info.get("dish_query") or "masakan tersebut"
    if not info.get("found"):
        return (
            f"Komposisi **{dish}** bisa berbeda tergantung resep dan penjualnya, termasuk penggunaan bahan utama, "
            "kaldu, maupun saus/bumbu olahan. Di database RecipeMate, daftar bahan spesifik untuk masakan tersebut "
            f"belum tersedia sehingga aku belum bisa memastikan apakah mengandung **{terms}** tanpa memeriksa daftar bahannya terlebih dahulu.\n\n"
            f"Kalau kamu tidak boleh atau menghindari {terms}, beri tahu aku ya supaya seluruh rekomendasi berikutnya langsung kusaring."
        )

    lines = []
    for item in info.get("inspections", []):
        nm, ct, cnt = item["name"], item["country"], item["checked_count"]
        if item["contains"]:
            found = ", ".join(dict.fromkeys(f"{m['ingredient']} ({m['section']})" for m in item["matched_ingredients"]))
            lines.append(f"- **Ya**, pada resep **{nm}** ({ct}) di database RecipeMate ({cnt} bahan diperiksa), terdeteksi mengandung **{terms}**: {found}.")
        elif item["status"] == "belum_terverifikasi":
            unc = ", ".join(dict.fromkeys(u["ingredient"] for u in item["unverified_ingredients"]))
            lines.append(
                f"- Pada resep **{nm}** ({ct}) di database RecipeMate ({cnt} bahan diperiksa), tidak tercantum **{terms}** secara langsung, "
                f"tetapi statusnya **belum terverifikasi** karena menggunakan bahan olahan/saus berikut yang perlu dicek komposisinya: {unc}."
            )
        else:
            lines.append(
                f"- Pada resep **{nm}** ({ct}) di database RecipeMate ({cnt} bahan diperiksa), **tidak ditemukan** kandungan **{terms}** "
                f"(bahan utama: {', '.join(item['breakdown'].get('utama', [])[:5]) or '-'})."
            )
    lines.append(
        "Catatan: komposisi masakan di luar koleksi ini bisa berbeda tergantung resep atau penjual (misalnya pilihan daging, kaldu, atau saus). "
        f"Jika kamu ingin menghindari {terms} untuk semua rekomendasi berikutnya, tinggal bilang saja ya."
    )
    return "\n".join(lines)


def restriction_reply(filt: dict, rng: random.Random) -> str:
    upd = filt.get("update") or {}
    prof = filt.get("profile") or {}
    action = upd.get("action")
    cat_label = {
        "alergi": "alergi",
        "pantangan": "pantangan",
        "tidak_suka": "bahan tidak disukai",
        "diet": "pilihan diet",
    }

    if action == "clear_all":
        return "Siap, seluruh pantangan, alergi, dan preferensi diet pada sesi ini sudah kuhapus. Kamu mau cari resep apa sekarang?"

    if action == "remove":
        rem = upd.get("removed") or []
        req = upd.get("requested") or []
        if rem:
            msg = f"Siap, pantangan **{_join(rem, 4)}** sudah kuhapus dari sesi ini."
        else:
            msg = f"Pantangan **{_join(req, 4)}** sebelumnya memang belum tercatat di sesi ini."
        active_parts = []
        for k in ("alergi", "pantangan", "tidak_suka", "diet"):
            if prof.get(k):
                active_parts.append(f"{cat_label[k]}: {', '.join(prof[k])}")
        if active_parts:
            msg += " Batasan yang masih aktif: " + "; ".join(active_parts) + "."
        else:
            msg += " Saat ini tidak ada pantangan aktif tersisa."
        return msg + " Mau cari resep apa sekarang?"

    added = upd.get("added") or []
    desc = ", ".join(f"**{a['term']}** ({cat_label.get(a['category'], a['category'])})" for a in added)
    active_parts = []
    for k in ("alergi", "pantangan", "tidak_suka", "diet"):
        if prof.get(k):
            active_parts.append(f"{cat_label[k]}: {', '.join(prof[k])}")
    summary = " | ".join(active_parts)
    return (
        f"Siap, aku sudah mencatat {desc} ke dalam konteks sesi percakapan ini.\n"
        f"- Profil batasan aktif: {summary}.\n"
        "Mulai sekarang, seluruh rekomendasi resep akan kuperiksa bahan utama, tambahan, bumbu/saus, kaldu, dan bahan olahannya "
        "terhadap batasan tersebut tanpa perlu kamu ulangi lagi.\n"
        "Mau kucarikan rekomendasi resep yang sesuai sekarang, atau lagi pengin jenis masakan tertentu?"
    )


def quick_replies(intent: str, mode: str, picks: list[dict], f: dict, focused_recipe: bool = False) -> list[str]:
    if intent == "pamit":
        return []
    if mode == "content_check":
        return ["Aku tidak boleh makan babi", "Rekomendasikan makanan berkuah", "Resep masakan Indonesia"]
    if mode == "restriction":
        return ["Rekomendasikan makanan pedas", "Carikan resep berkuah", "Resep masakan Indonesia"]
    if focused_recipe and mode in {"substitute", "modify", "detail"}:
        if mode == "substitute":
            return ["Kalau takarannya sama?", "Bahan-bahannya apa saja?", "Cara masaknya gimana?", "Untuk 2 porsi gimana?"]
        if mode == "modify":
            return ["Kalau takarannya sama?", "Bahan-bahannya apa saja?", "Cara masaknya gimana?"]
        return {
            "tanya_bahan": ["Cara masaknya gimana?", "Untuk 2 porsi gimana?", "Ada bahan yang bisa diganti?"],
            "tanya_cara_masak": ["Bahan-bahannya apa saja?", "Bisa dimodifikasi lebih ringan?", "Untuk 2 porsi gimana?"],
            "tanya_takaran": ["Cara masaknya gimana?", "Bahan-bahannya apa saja?", "Untuk 2 porsi gimana?"],
        }.get(intent, ["Bahan-bahannya apa saja?", "Cara masaknya gimana?"])
    if mode == "search" and picks:
        q = ["Bahan-bahannya apa saja?", "Cara masaknya gimana?"]
        if len(picks) > 1:
            q.append("Yang kedua cara bikinnya gimana?")
        q.append("Resep lain")
        prefs, diet = f.get("prefs") or [], f.get("diet") or []
        if "mudah" not in prefs:
            q.append("Yang lebih mudah")
        elif "pedas" not in prefs:
            q.append("Yang pedas")
        if not diet:
            q.append("Yang vegetarian")
        return q[:5]
    if mode == "detail":
        return {
            "tanya_bahan": ["Cara masaknya gimana?", "Untuk 2 porsi gimana?", "Resep lain"],
            "tanya_cara_masak": ["Bahan-bahannya apa saja?", "Kalau mau lebih mudah/modifikasi?", "Resep lain"],
            "tanya_takaran": ["Cara masaknya gimana?", "Bahan-bahannya apa saja?"],
        }.get(intent, ["Resep lain"])
    if mode == "modify":
        return ["Cara masaknya gimana?", "Bahan-bahannya apa saja?", "Resep yang mirip"]
    if mode == "substitute":
        return ["Cara masaknya gimana?", "Resep lain", "Aku punya telur dan tahu"]
    if mode == "culinary":
        if picks:
            return ["Bahan-bahannya apa saja?", "Cara masaknya gimana?", "Tips masak lainnya"]
        return ["Aku punya telur, tepung, dan susu", "Resep masakan Italia", "Makanan gampang"]
    return START_CHIPS
