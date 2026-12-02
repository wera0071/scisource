"""Local document and query encoders. Stored vectors carry a model profile."""
import hashlib
import math
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Protocol

DIMENSION = 384
DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class EmbeddingProvider(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


def embedding_profile() -> str:
    provider = os.getenv("EMBEDDING_PROVIDER", "fastembed")
    if provider == "fastembed":
        return f"fastembed:{os.getenv('EMBEDDING_MODEL', DEFAULT_MODEL)}"
    if provider == "hash":
        return "hash:word-trigram-v1"
    raise ValueError("Unknown EMBEDDING_PROVIDER")


def model_cache() -> str:
    cache = Path(os.getenv("MODEL_CACHE_DIR", "models")).resolve()
    os.environ.setdefault("HF_HOME", str(cache / "huggingface"))
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    return str(cache)


def words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold(), flags=re.UNICODE)


class HashEncoder:
    """Offline baseline with signed hashing of words and character trigrams."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        result = []
        for text in texts:
            vector = [0.0] * DIMENSION
            for token in words(text):
                padded = f"^{token}$"
                for feature in [token, *(padded[i:i + 3] for i in range(len(padded) - 2))]:
                    digest = int.from_bytes(hashlib.blake2s(feature.encode(), digest_size=4).digest())
                    vector[digest % DIMENSION] += 1 if digest & (1 << 31) else -1
            norm = math.sqrt(sum(x * x for x in vector)) or 1
            result.append([x / norm for x in vector])
        return result


class FastEncoder:
    def __init__(self, model: str):
        cache = model_cache()
        from fastembed import TextEmbedding

        self.encoder = TextEmbedding(model_name=model, cache_dir=cache, threads=2)

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = [v.tolist() for v in self.encoder.embed(texts, batch_size=16)]
        if any(len(vector) != DIMENSION for vector in vectors):
            raise ValueError("EMBEDDING_MODEL must return 384-dimensional vectors")
        return vectors


@lru_cache(maxsize=2)
def encoder(profile: str) -> EmbeddingProvider:
    if profile.startswith("hash:"):
        return HashEncoder()
    return FastEncoder(profile.removeprefix("fastembed:"))


def embed(texts: list[str]) -> list[list[float]]:
    return encoder(embedding_profile()).embed(texts)
