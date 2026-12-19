"""Download only the model files needed for the pinned retrieval models."""

import json
from pathlib import Path

from huggingface_hub import snapshot_download

from finintel.retrieval import EMBEDDING_MODEL, RERANKER_MODEL

revisions = json.loads(Path("configs/model-lock.json").read_text())
for role, model in (("embedding", EMBEDDING_MODEL), ("reranker", RERANKER_MODEL)):
    snapshot_download(
        model,
        revision=revisions[role],
        allow_patterns=[
            "config.json",
            "model.safetensors",
            "tokenizer*",
            "vocab.txt",
            "modules.json",
            "sentence_bert_config.json",
            "1_Pooling/config.json",
            "config_sentence_transformers.json",
            "special_tokens_map.json",
            "README.md",
        ],
    )
    print(f"Ready: {model}@{revisions[role]}")
