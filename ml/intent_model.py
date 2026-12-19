"""Typo-tolerant, grammar-resilient Intent Classification Model trained on historical tickets & feedback."""

from __future__ import annotations

import difflib
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Any

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import FeatureUnion, Pipeline

from config import MODELS_DIR
from data.seed_data import HISTORICAL_TICKETS
from ml.language import inject_multilingual_english_hints

MODEL_PATH = MODELS_DIR / "intent_pipeline.joblib"

# Common SMS shorthand, broken-grammar contractions, and frequent customer typos.
SLANG_TYPO_MAP: dict[str, str] = {
    "wer": "where",
    "whr": "where",
    "wut": "what",
    "y": "why",
    "u": "you",
    "ur": "your",
    "pls": "please",
    "plz": "please",
    "hlp": "help",
    "pakage": "package",
    "pckg": "package",
    "delivry": "delivery",
    "shipmnt": "shipment",
    "waitin": "waiting",
    "didnt": "did not",
    "doesnt": "does not",
    "cant": "can not",
    "wont": "will not",
    "brokn": "broken",
    "mony": "money",
    "refnd": "refund",
    "labl": "label",
    "workin": "working",
    "paymnt": "payment",
    "declind": "declined",
    "faild": "failed",
    "thru": "through",
    "b4": "before",
    "netwrk": "network",
    "signl": "signal",
    "mornin": "morning",
    "connectin": "connecting",
    "roamin": "roaming",
    "charg": "charge",
    "chargd": "charged",
    "dollrs": "dollars",
    "activatin": "activating",
    "accnt": "account",
    "insurnce": "insurance",
    "2": "two",
    "asap": "urgent",
    "wtf": "angry",
    "bharattel": "telecom",
    "delhivery": "courier",
    "bluedart": "courier",
    "rupees": "money",
    "rs": "money",
    "inr": "money",
    "paisa": "money",
}

DOMAIN_VOCAB = sorted(
    {
        "package", "parcel", "order", "delivery", "shipping", "tracking", "delayed", "arrived", "courier",
        "refund", "return", "damaged", "broken", "exchange", "label", "money",
        "payment", "declined", "failed", "checkout", "autopay", "card", "invoice", "upi", "rupay",
        "network", "signal", "internet", "tower", "data", "slow", "calls", "outage", "telecom",
        "roaming", "international", "travel", "bill", "charges", "overage",
        "esim", "sim", "activate", "activation", "error", "transfer",
        "duplicate", "charged", "twice", "transaction", "bank", "dispute", "debit",
        "lost", "stolen", "freeze", "lock", "block", "replacement", "credit",
        "insurance", "claim", "status", "policy", "adjuster", "payout", "surveyor",
        "unauthorized", "wire", "imps", "neft", "rtgs", "otp", "fraud", "hacked", "lawyer", "attorney",
        "supervisor", "manager", "human", "agent", "regulator", "ombudsman", "sue",
    }
)


def normalize_noisy_text(text: str) -> str:
    """Normalize poor grammar, SMS shorthand, and spelling typos while preserving multilingual hints."""
    enriched = inject_multilingual_english_hints(text)
    tokens = re.findall(r"[\w\u0900-\u097F\u0980-\u09FF]+", enriched.lower())
    cleaned: list[str] = []
    for tok in tokens:
        if tok in SLANG_TYPO_MAP:
            cleaned.append(SLANG_TYPO_MAP[tok])
            continue
        if len(tok) >= 4 and tok.isascii() and tok.isalpha() and tok not in DOMAIN_VOCAB:
            matches = difflib.get_close_matches(tok, DOMAIN_VOCAB, n=1, cutoff=0.80)
            cleaned.append(matches[0] if matches else tok)
        else:
            cleaned.append(tok)
    return " ".join(cleaned)


def _build_pipeline() -> Pipeline:
    features = FeatureUnion(
        [
            (
                "word_tfidf",
                TfidfVectorizer(
                    ngram_range=(1, 2),
                    sublinear_tf=True,
                    min_df=1,
                ),
            ),
            (
                "char_tfidf",
                TfidfVectorizer(
                    analyzer="char_wb",
                    ngram_range=(3, 5),
                    sublinear_tf=True,
                    min_df=1,
                ),
            ),
        ]
    )
    clf = LogisticRegression(
        C=6.0,
        max_iter=1500,
        class_weight="balanced",
        random_state=42,
    )
    return Pipeline([("features", features), ("clf", clf)])


class IntentClassifier:
    """Fine-tunable local intent classifier with typo normalization and feedback retraining."""

    def __init__(self, model_path: Path = MODEL_PATH) -> None:
        self.model_path = Path(model_path)
        self._model_lock = threading.RLock()
        self._train_lock = threading.Lock()
        self.pipeline: Pipeline | None = None
        self.training_stats: dict[str, Any] = {}
        self.load_or_train()

    def load_or_train(self) -> None:
        with self._train_lock:
            if self.model_path.exists():
                bundle = joblib.load(self.model_path)
                with self._model_lock:
                    self.pipeline = bundle["pipeline"]
                    self.training_stats = dict(bundle.get("stats", {}))
            else:
                self._train_unlocked([])

    def _train_unlocked(self, extra_feedback: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        records: list[tuple[str, str]] = [
            (row["text"], row["intent"]) for row in HISTORICAL_TICKETS
        ]
        feedback_used = 0
        if extra_feedback:
            for fb in extra_feedback:
                text = str(fb.get("user_text", "")).strip()
                intent = str(fb.get("corrected_intent", "")).strip()
                if text and intent:
                    # Weight verified feedback examples slightly higher so incremental learning adapts cleanly.
                    records.append((text, intent))
                    records.append((text, intent))
                    feedback_used += 1

        texts = [normalize_noisy_text(t) for t, _ in records]
        labels = [lbl for _, lbl in records]

        pipeline = _build_pipeline()
        pipeline.fit(texts, labels)

        train_acc = float(accuracy_score(labels, pipeline.predict(texts)))
        cv_acc = train_acc
        unique_counts = {lbl: labels.count(lbl) for lbl in set(labels)}
        min_class = min(unique_counts.values()) if unique_counts else 0
        if min_class >= 3:
            n_splits = min(4, min_class)
            cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
            scores = cross_val_score(pipeline, texts, labels, cv=cv, scoring="accuracy")
            cv_acc = float(scores.mean())

        new_stats: dict[str, Any] = {
            "total_samples": len(records),
            "base_historical_samples": len(HISTORICAL_TICKETS),
            "feedback_samples_incorporated": feedback_used,
            "num_intents": len(set(labels)),
            "train_accuracy": round(train_acc, 4),
            "cv_accuracy": round(cv_acc, 4),
        }
        self.model_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = tempfile.NamedTemporaryFile(
            dir=self.model_path.parent,
            prefix=".intent_pipeline_",
            suffix=".tmp",
            delete=False,
        )
        tmp_path = Path(tmp_file.name)
        tmp_file.close()
        try:
            joblib.dump({"pipeline": pipeline, "stats": new_stats}, tmp_path)
            os.replace(tmp_path, self.model_path)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

        with self._model_lock:
            self.pipeline = pipeline
            self.training_stats = new_stats
        return dict(new_stats)

    def train(self, extra_feedback: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Train/retrain on historical tickets plus verified customer/agent feedback records."""
        with self._train_lock:
            return self._train_unlocked(extra_feedback)

    def get_training_stats(self) -> dict[str, Any]:
        """Return a thread-safe shallow copy of the current model training metrics."""
        with self._model_lock:
            return dict(self.training_stats)

    def predict(self, text: str) -> dict[str, Any]:
        """Return predicted intent, calibrated probability, top-3 alternatives, and normalized text."""
        with self._model_lock:
            pipeline = self.pipeline
        assert pipeline is not None
        normalized = normalize_noisy_text(text)
        probs = pipeline.predict_proba([normalized])[0]
        classes = list(pipeline.classes_)
        ranked = sorted(zip(classes, probs), key=lambda x: x[1], reverse=True)
        top_intent, top_prob = ranked[0]
        return {
            "intent": str(top_intent),
            "probability": round(float(top_prob), 4),
            "normalized_text": normalized,
            "top_candidates": [
                {"intent": str(c), "probability": round(float(p), 4)}
                for c, p in ranked[:3]
            ],
        }
