"""RAG knowledge retriever over enterprise product documentation and resolution workflows."""

from __future__ import annotations

import threading
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from data.seed_data import PRODUCT_DOCS, RESOLUTION_WORKFLOWS
from ml.intent_model import normalize_noisy_text


class KnowledgeRetriever:
    """Retrieves relevant product policies and resolution workflows via TF-IDF cosine similarity."""

    def __init__(
        self,
        docs: list[dict[str, Any]] | None = None,
        workflows: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._docs: list[dict[str, Any]] = []
        self._workflows: dict[str, dict[str, Any]] = {}
        self._vectorizer: TfidfVectorizer | None = None
        self._doc_matrix: Any = None
        self.reload(
            docs if docs is not None else list(PRODUCT_DOCS),
            workflows=workflows if workflows is not None else dict(RESOLUTION_WORKFLOWS),
        )

    @property
    def docs(self) -> list[dict[str, Any]]:
        """Return a thread-safe shallow copy of indexed knowledge-base documents."""
        with self._lock:
            return [dict(doc) for doc in self._docs]

    @property
    def workflows(self) -> dict[str, dict[str, Any]]:
        """Return a thread-safe shallow copy of indexed resolution workflows."""
        with self._lock:
            return {intent: dict(wf) for intent, wf in self._workflows.items()}

    def reload(
        self,
        docs: list[dict[str, Any]],
        workflows: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        """Rebuild TF-IDF vectors and swap documents/workflows atomically under RLock."""
        snapshot_docs = [dict(d) for d in docs]
        corpus = [
            normalize_noisy_text(f"{d['title']} {d['content']} {d['intent']} {d['industry']}")
            for d in snapshot_docs
        ]
        vectorizer: TfidfVectorizer | None = None
        doc_matrix: Any = None
        if corpus:
            try:
                candidate_vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
                doc_matrix = candidate_vectorizer.fit_transform(corpus)
                vectorizer = candidate_vectorizer
            except ValueError:
                vectorizer = None
                doc_matrix = None

        with self._lock:
            self._docs = snapshot_docs
            if workflows is not None:
                self._workflows = {k: dict(v) for k, v in workflows.items()}
            self._vectorizer = vectorizer
            self._doc_matrix = doc_matrix

    def retrieve(
        self,
        query: str,
        predicted_intent: str,
        industry: str,
        top_k: int = 2,
    ) -> list[dict[str, Any]]:
        with self._lock:
            docs = list(self._docs)
            workflows = dict(self._workflows)
            vectorizer = self._vectorizer
            doc_matrix = self._doc_matrix

        if not docs or vectorizer is None or doc_matrix is None:
            return []

        normalized = normalize_noisy_text(query)
        q_vec = vectorizer.transform([normalized])
        sims = cosine_similarity(q_vec, doc_matrix)[0]

        scored: list[tuple[float, dict[str, Any]]] = []
        for idx, doc in enumerate(docs):
            score = float(sims[idx])
            if doc["intent"] == predicted_intent:
                score += 0.35
            if doc["industry"] in (industry, "general"):
                score += 0.08
            scored.append((min(1.0, round(score, 4)), doc))

        scored.sort(key=lambda x: x[0], reverse=True)
        results = []
        for score, doc in scored[:top_k]:
            wf = workflows.get(doc["intent"], {})
            results.append(
                {
                    "doc_id": doc["doc_id"],
                    "title": doc["title"],
                    "content": doc["content"],
                    "intent": doc["intent"],
                    "industry": doc["industry"],
                    "similarity": score,
                    "workflow": wf,
                }
            )
        return results
