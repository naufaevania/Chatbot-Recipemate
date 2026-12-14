"""Pengujian integrasi Tahap 2 (dataset), Tahap 3 (recommender), dan Tahap 4 (intent classifier)."""
import pandas as pd
import pytest
from sklearn.metrics import accuracy_score, precision_recall_fscore_support
from app.config import DATA_DIR
from app.intent import get_intent_classifier, preprocess
from app.recommender import get_recommender


def test_tahap2_dataset_integrity():
    rec = get_recommender()
    assert len(rec.recipes) == 1000
    assert len(rec.vocab) == 1367
    assert len(rec.slots) == 1000
    assert "relation" in rec.vocab.columns
    assert rec.relation.get("kecap asin") == "variant"
    assert rec.relation.get("air lemon") == "derived"
    assert rec.alpha == pytest.approx(0.7)
    assert rec.beta == pytest.approx(0.25)


def test_tahap3_directional_credit_and_allergen_safety():
    rec = get_recommender()
    # Kredit searah sesuai notebook Tahap 3 (Langkah 3.1.1)
    assert rec.credit("telur", "telur").credit == 1.0
    assert rec.credit("dada ayam", "ayam").credit == 1.0
    assert rec.credit("telur", "kuning telur").credit == 1.0
    assert rec.credit("ayam", "paha ayam").credit == 0.8
    assert rec.credit("dada ayam", "paha ayam").credit == 0.5
    assert rec.credit("kuning telur", "telur").credit == 0.0
    assert rec.credit("air lemon", "lemon").credit == 0.0
    assert rec.credit("kecap asin", "kecap manis").credit == 0.0
    assert rec.credit("bawang putih", "bawang merah").credit == 0.0

    # Pengecualian aman kelompok pantangan (Langkah 3.2.1)
    assert not rec.is_forbidden_ingredient("susu kedelai", ["susu"])
    assert not rec.is_forbidden_ingredient("susu almond", ["susu"])
    assert not rec.is_forbidden_ingredient("jamur tiram", ["seafood"])
    assert rec.is_forbidden_ingredient("keju parmesan", ["susu"])
    assert rec.is_forbidden_ingredient("mentega", ["susu"])
    assert rec.is_forbidden_ingredient("udang", ["seafood"])


def test_tahap3_exact_scenario_reproduction():
    rec = get_recommender()
    # S01: Anak kos -> top-1 Nasi Goreng Spesial (key 917), skor 0.759262
    s01 = rec.recommend(["telur", "nasi", "bawang putih", "kecap manis"], top_k=5, diversify=False)
    assert [r["recipe_key"] for r in s01] == [917, 288, 545, 532, 723]
    assert s01[0]["skor"] == pytest.approx(0.7592618022220222, abs=1e-6)

    # S04: Pasta Italia -> urutan persis Tahap 3
    s04 = rec.recommend(["spaghetti", "tomat", "keju parmesan", "basil", "bawang putih"], top_k=5, diversify=False)
    assert [r["recipe_key"] for r in s04] == [397, 216, 402, 215, 382]

    # S06: Sinonim dan salah ketik -> urutan persis Tahap 3
    s06 = rec.recommend(["cabe", "bawang merah", "bwang putih", "telor"], top_k=5, diversify=False)
    assert [r["recipe_key"] for r in s06] == [134, 244, 917, 900, 905]

    # S10: Dengan pantangan susu -> urutan persis Tahap 3
    s10 = rec.recommend(["ayam", "kentang", "wortel"], avoid=["susu"], top_k=5, diversify=False)
    assert [r["recipe_key"] for r in s10] == [336, 194, 712, 4, 279]


def test_tahap4_intent_model_consistency():
    clf = get_intent_classifier()
    assert len(clf.labels) == 13
    assert clf.default_threshold == pytest.approx(-0.3)
    assert clf.fallback_label == "tidak_yakin"
    assert preprocess("aku punya 2 butir telur yg ga pedes bangettt!!!") == "aku punya <num> butir telur yang tidak pedes bangett"

    # 5 kalimat uji resmi dari log_output_tahap4.txt
    assert clf.predict("aku punya telur dan tahu bisa masak apa")["intent"] == "rekomendasi_resep"
    assert clf.predict("resep rendang tanpa santan")["intent"] == "cari_resep_tanpa_bahan"
    assert clf.predict("berapa gram gula untuk brownies")["intent"] == "tanya_takaran"
    assert clf.predict("makasih ya")["intent"] == "terima_kasih"
    assert clf.predict("siapa presiden pertama indonesia")["intent"] == "di_luar_topik"

    # Verifikasi metrik test set sesuai Tahap 4 (acc ~0.8167, macro-F1 ~0.8152)
    test_df = pd.read_csv(DATA_DIR / "intent_test.csv", encoding="utf-8-sig")
    preds = [clf.predict(t)["raw_intent"] for t in test_df.text]
    acc = accuracy_score(test_df.intent, preds)
    _, _, macro_f1, _ = precision_recall_fscore_support(test_df.intent, preds, average="macro", zero_division=0)
    assert acc == pytest.approx(0.8167, abs=0.002)
    assert macro_f1 == pytest.approx(0.8152, abs=0.002)
