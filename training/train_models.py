"""Training pipeline: trains intent models, exports LLM SFT JSONL dataset, and runs evaluation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import torch
import torch.nn as nn
from sklearn.feature_extraction.text import TfidfVectorizer

from config import ARTIFACTS_DIR, MODELS_DIR
from data.seed_data import HISTORICAL_TICKETS, PRODUCT_DOCS, RESOLUTION_WORKFLOWS
from ml.intent_model import IntentClassifier, normalize_noisy_text


def export_sft_dataset(output_path: Path) -> int:
    """Export historical tickets, product docs, and workflows into LLM SFT JSONL format."""
    doc_by_intent = {d["intent"]: d for d in PRODUCT_DOCS}
    rows_written = 0
    with output_path.open("w", encoding="utf-8") as f:
        for ticket in HISTORICAL_TICKETS:
            intent = ticket["intent"]
            doc = doc_by_intent.get(intent, {})
            wf = RESOLUTION_WORKFLOWS.get(intent, {})
            record = {
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are ResolveAI, an enterprise customer support specialist. "
                            "Detect complaint intent even with typos/poor grammar, respond in the "
                            "customer's language with empathy, cite policy, and execute or escalate."
                        ),
                    },
                    {"role": "user", "content": ticket["text"]},
                    {
                        "role": "assistant",
                        "content": json.dumps(
                            {
                                "intent": intent,
                                "industry": ticket["industry"],
                                "policy_doc": doc.get("doc_id", ""),
                                "workflow_id": wf.get("workflow_id", ""),
                                "autonomous_eligible": wf.get("autonomous_eligible", False),
                                "resolution": ticket["resolution"],
                            },
                            ensure_ascii=False,
                        ),
                    },
                ]
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            rows_written += 1
    return rows_written


def train_pytorch_intent_head() -> dict[str, float]:
    """Train a lightweight PyTorch neural adapter over normalized TF-IDF embeddings."""
    texts = [normalize_noisy_text(t["text"]) for t in HISTORICAL_TICKETS]
    labels = sorted({t["intent"] for t in HISTORICAL_TICKETS})
    label_to_idx = {lbl: idx for idx, lbl in enumerate(labels)}
    y = torch.tensor([label_to_idx[t["intent"]] for t in HISTORICAL_TICKETS], dtype=torch.long)

    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), max_features=1024)
    x_np = vec.fit_transform(texts).toarray().astype("float32")
    x = torch.from_numpy(x_np)

    model = nn.Sequential(
        nn.Linear(x.shape[1], 128),
        nn.ReLU(),
        nn.Dropout(0.15),
        nn.Linear(128, len(labels)),
    )
    opt = torch.optim.AdamW(model.parameters(), lr=3e-3, weight_decay=1e-4)
    loss_fn = nn.CrossEntropyLoss()

    model.train()
    for _ in range(80):
        opt.zero_grad()
        logits = model(x)
        loss = loss_fn(logits, y)
        loss.backward()
        opt.step()

    model.eval()
    with torch.no_grad():
        preds = model(x).argmax(dim=1)
        acc = float((preds == y).float().mean().item())

    ckpt_path = MODELS_DIR / "neural_intent_head.pt"
    torch.save(
        {"state_dict": model.state_dict(), "labels": labels, "input_dim": x.shape[1]},
        ckpt_path,
    )
    return {"pytorch_train_accuracy": round(acc, 4), "epochs": 80, "num_classes": len(labels)}


def main() -> None:
    clf = IntentClassifier()
    stats = clf.train()
    sft_path = ARTIFACTS_DIR / "sft_finetuning_dataset.jsonl"
    sft_count = export_sft_dataset(sft_path)
    pt_stats = train_pytorch_intent_head()

    print("=== Intent Model Training Summary ===")
    print(json.dumps({"sklearn_pipeline": stats, "pytorch_head": pt_stats, "sft_rows": sft_count}, indent=2))


if __name__ == "__main__":
    main()
