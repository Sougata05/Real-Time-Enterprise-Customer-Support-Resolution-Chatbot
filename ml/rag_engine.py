"""RAG knowledge retriever over enterprise product documentation and resolution workflows."""

from __future__ import annotations

from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from data.seed_data import PRODUCT_DOCS, RESOLUTION_WORKFLOWS
from ml.intent_model import normalize_noisy_text


class KnowledgeRetriever:
    """Retrieves relevant product policies and resolution workflows via TF-IDF cosine similarity."""

    def __init__(self) -> None:
        self.docs = PRODUCT_DOCS
        self.corpus = [
            normalize_noisy_text(f"{d['title']} {d['content']} {d['intent']} {d['industry']}")
            for d in self.docs
        ]
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
        self.doc_matrix = self.vectorizer.fit_transform(self.corpus)

    def retrieve(
        self,
        query: str,
        predicted_intent: str,
        industry: str,
        top_k: int = 2,
    ) -> list[dict[str, Any]]:
        normalized = normalize_noisy_text(query)
        q_vec = self.vectorizer.transform([normalized])
        sims = cosine_similarity(q_vec, self.doc_matrix)[0]

        scored: list[tuple[float, dict[str, Any]]] = []
        for idx, doc in enumerate(self.docs):
            score = float(sims[idx])
            if doc["intent"] == predicted_intent:
                score += 0.35
            if doc["industry"] in (industry, "general"):
                score += 0.08
            scored.append((min(1.0, round(score, 4)), doc))

        scored.sort(key=lambda x: x[0], reverse=True)
        results = []
        for score, doc in scored[:top_k]:
            wf = RESOLUTION_WORKFLOWS.get(doc["intent"], {})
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
