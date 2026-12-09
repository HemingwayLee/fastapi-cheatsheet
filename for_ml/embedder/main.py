"""Tiny text-embedding service.

Postgres calls this over HTTP from the PL/Python function `embed(text)`, so
semantic search can be written in plain SQL:

    SELECT name FROM recipes ORDER BY embedding <=> embed('cosy winter food') LIMIT 5;

Model: BAAI/bge-small-en-v1.5 (384 dims) via fastembed (ONNX, CPU-only, no
torch). It is downloaded on first start into /models (a docker volume).
"""
import os
from typing import Literal

from fastapi import FastAPI
from fastembed import TextEmbedding
from pydantic import BaseModel

MODEL_NAME = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
model = TextEmbedding(MODEL_NAME, cache_dir=os.getenv("MODEL_CACHE", "/models"))
DIM = len(next(iter(model.embed(["warmup"]))))

app = FastAPI(title="embedder")


class EmbedRequest(BaseModel):
    texts: list[str]
    # bge models expect a short instruction prefix on *queries* but not on the
    # documents being searched; fastembed's query_embed/passage_embed handle it.
    kind: Literal["query", "passage"] = "query"


@app.get("/health")
def health():
    return {"model": MODEL_NAME, "dim": DIM}


@app.post("/embed")
def embed(req: EmbedRequest):
    fn = model.query_embed if req.kind == "query" else model.passage_embed
    return {"dim": DIM, "vectors": [v.tolist() for v in fn(req.texts)]}
