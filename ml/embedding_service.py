"""
Embedding Service — BGE-large-en-v1.5
FastAPI service on port 8002.

Uses BAAI/bge-large-en-v1.5 to compute semantic similarity between:
- Current activity text
- Task description

Similarity score: cosine [0, 1]
High similarity → user is aligned with task → focused
Low similarity  → user has drifted → potential distraction
"""
from fastapi import FastAPI
from pydantic import BaseModel
import numpy as np
import logging
import os

logger = logging.getLogger(__name__)
app = FastAPI(title="Trackerr Embedding Service")

MODEL_NAME = os.getenv("EMBEDDING_MODEL", "BAAI/bge-large-en-v1.5")

# ── Load model ────────────────────────────────────────────────────────────────
model = None
tokenizer = None
MODEL_LOADED = False

def load_model():
    global model, tokenizer, MODEL_LOADED
    try:
        from sentence_transformers import SentenceTransformer
        logger.info(f"Loading embedding model: {MODEL_NAME}")
        model = SentenceTransformer(MODEL_NAME)
        MODEL_LOADED = True
        logger.info("✅ Embedding model loaded")
    except ImportError:
        logger.warning("⚠️  sentence-transformers not installed. Using fallback.")
    except Exception as e:
        logger.error(f"Failed to load embedding model: {e}")

load_model()

# ── Schemas ───────────────────────────────────────────────────────────────────
class SimilarityRequest(BaseModel):
    text_a: str   # task description
    text_b: str   # current activity context


class EmbedRequest(BaseModel):
    texts: list[str]


# ── POST /similarity ──────────────────────────────────────────────────────────
@app.post("/similarity")
def compute_similarity(req: SimilarityRequest):
    """
    Returns cosine similarity between task and current activity.
    BGE models benefit from instruction prefix for asymmetric tasks.
    """
    if not req.text_a or not req.text_b:
        return {"similarity": 0.5, "source": "default"}

    if MODEL_LOADED and model is not None:
        try:
            # BGE instruction prefix for retrieval/comparison tasks
            query = f"Represent this sentence for searching relevant passages: {req.text_a}"
            passage = req.text_b

            embeddings = model.encode([query, passage], normalize_embeddings=True)
            sim = float(np.dot(embeddings[0], embeddings[1]))
            # Cosine of normalized vectors is dot product, range [-1, 1]
            # Normalize to [0, 1]
            sim_normalized = (sim + 1.0) / 2.0
            return {"similarity": round(sim_normalized, 4), "source": "bge-large"}
        except Exception as e:
            logger.error(f"Embedding error: {e}")

    # Fallback: Jaccard token similarity
    sim = _jaccard_similarity(req.text_a, req.text_b)
    return {"similarity": round(sim, 4), "source": "jaccard_fallback"}


# ── POST /embed ───────────────────────────────────────────────────────────────
@app.post("/embed")
def embed_texts(req: EmbedRequest):
    """Embed multiple texts and return vectors. Used for batch analysis."""
    if not MODEL_LOADED or model is None:
        return {"embeddings": [], "source": "unavailable"}
    try:
        embeddings = model.encode(req.texts, normalize_embeddings=True)
        return {
            "embeddings": embeddings.tolist(),
            "dimension": embeddings.shape[1],
            "source": "bge-large"
        }
    except Exception as e:
        logger.error(f"Embed error: {e}")
        return {"embeddings": [], "error": str(e)}


# ── Fallback ──────────────────────────────────────────────────────────────────
def _jaccard_similarity(a: str, b: str) -> float:
    words_a = set(a.lower().split())
    words_b = set(b.lower().split())
    if not words_a or not words_b:
        return 0.5
    intersection = words_a & words_b
    union = words_a | words_b
    return len(intersection) / len(union)


@app.get("/health")
def health():
    return {"status": "ok", "model_loaded": MODEL_LOADED, "model": MODEL_NAME}
