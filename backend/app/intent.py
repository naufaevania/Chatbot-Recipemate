"""Tahap 4 dipakai di backend: preprocessing teks + klasifikasi intent (TF-IDF + LinearSVC)."""
from __future__ import annotations
import re, json, warnings
from functools import lru_cache
import joblib, pandas as pd
from sklearn.pipeline import Pipeline, FeatureUnion
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC
from .config import DATA_DIR, INTENT_THRESHOLD

SLANG = {'yg': 'yang', 'gak': 'tidak', 'ga': 'tidak', 'nggak': 'tidak', 'enggak': 'tidak', 'gk': 'tidak', 'tdk': 'tidak',
         'dgn': 'dengan', 'utk': 'untuk', 'krn': 'karena', 'aja': 'saja', 'doang': 'saja', 'yaa': 'ya', 'pake': 'pakai',
         'pakek': 'pakai', 'bgt': 'banget', 'bs': 'bisa', 'udh': 'sudah', 'blm': 'belum', 'tlg': 'tolong',
         'makasih': 'terima kasih', 'thx': 'terima kasih', 'thanks': 'terima kasih', 'mksh': 'terima kasih'}


def preprocess(t: str) -> str:
    """Preprocessing yang sama persis dengan tahap 4 (jangan diubah tanpa melatih ulang model)."""
    t = str(t).lower()
    t = re.sub(r'\d+(?:[.,]\d+)?', ' <num> ', t)
    t = re.sub(r'[^a-z<>\s]', ' ', t)
    t = re.sub(r'(.)\1{2,}', r'\1\1', t)
    toks = [SLANG.get(w, w) for w in t.split()]
    return ' '.join(w for w in toks if w)


def _load_intent_config() -> dict:
    cfg_path = DATA_DIR / 'intent_model_config.json'
    if cfg_path.exists():
        try:
            return json.loads(cfg_path.read_text(encoding='utf-8'))
        except Exception:
            pass
    return {}


def _build(c_value: float = 1.0, seed: int = 42) -> Pipeline:
    feats = FeatureUnion([
        ('word', TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)),
        ('char', TfidfVectorizer(analyzer='char_wb', ngram_range=(2, 5), sublinear_tf=True, min_df=2))])
    return Pipeline([('tfidf', feats), ('clf', LinearSVC(C=c_value, random_state=seed))])


def train_from_csv(c_value: float = 1.0, seed: int = 42) -> Pipeline:
    df = pd.concat([pd.read_csv(DATA_DIR / f, encoding='utf-8-sig') for f in ('intent_train.csv', 'intent_validation.csv')])
    m = _build(c_value=c_value, seed=seed)
    m.fit(df.text.map(preprocess), df.intent)
    return m


class IntentClassifier:
    def __init__(self):
        self.config = _load_intent_config()
        c_val = float(self.config.get('C', 1.0))
        seed = int(self.config.get('random_seed', 42))
        self.default_threshold = float(self.config.get('confidence_threshold', INTENT_THRESHOLD))
        self.fallback_label = str(self.config.get('fallback_label', 'tidak_yakin'))
        self.model = None
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('error')  # versi sklearn berbeda -> latih ulang, bukan pakai model yang mungkin rusak
                self.model = joblib.load(DATA_DIR / 'intent_model.joblib')
            self.model.decision_function(['tes'])
        except Exception:
            self.model = train_from_csv(c_value=c_val, seed=seed)
        labels_path = DATA_DIR / 'intent_labels.joblib'
        if labels_path.exists():
            try:
                loaded_labels = list(joblib.load(labels_path))
                if loaded_labels == list(self.model.classes_):
                    self.labels = loaded_labels
                else:
                    self.labels = list(self.model.classes_)
            except Exception:
                self.labels = list(self.model.classes_)
        else:
            self.labels = list(self.model.classes_)

    def predict(self, text: str, threshold: float | None = None) -> dict:
        th = self.default_threshold if threshold is None else threshold
        d = self.model.decision_function([preprocess(text)])[0]
        order = d.argsort()[::-1]
        i = int(order[0])
        return {'intent': self.labels[i] if d[i] >= th else self.fallback_label, 'raw_intent': self.labels[i],
                'score': float(d[i]), 'top3': [(self.labels[j], round(float(d[j]), 3)) for j in order[:3]]}


@lru_cache(maxsize=1)
def get_intent_classifier() -> IntentClassifier:
    return IntentClassifier()
