"""知识库向量检索：本地模型（资料不出机器）或 OpenAI 兼容接口，两种实现同一接口。

向量按 `provider + model` 存库，检索只使用当前配置的那一份；没有向量时调用方自动退回 BM25。
"""

import math
import os
import struct
from datetime import date

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import ROOT
from ..models import KnowledgeDocument, KnowledgeEmbedding, KnowledgeSection
from . import settings as config_store

DEFAULT_LOCAL_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class Unavailable(RuntimeError):
    """当前配置下向量检索不可用（没装依赖、没配密钥、模型加载失败）。"""


def normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


def pack(vector: list[float]) -> bytes:
    return struct.pack(f"{len(vector)}f", *vector)


def unpack(blob: bytes) -> list[float]:
    return list(struct.unpack(f"{len(blob) // 4}f", blob)) if blob else []


class LocalEmbedder:
    provider = "local"

    def __init__(self, model: str):
        # 模型缓存放在 data/ 下：默认的 ~/.cache 在受限环境里写不进去
        os.environ.setdefault("FASTEMBED_CACHE_PATH", str(ROOT / "data" / "embedding-cache"))
        os.environ.setdefault("HF_HOME", str(ROOT / "data" / "embedding-cache"))
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:
            raise Unavailable("未安装 fastembed，先运行：uv pip install fastembed") from exc
        self.model = model or DEFAULT_LOCAL_MODEL
        # 优先用 data/models 下的离线副本：目录名不必和模型名完全一致，认 model_optimized.onnx
        onnx = self._local_onnx()


        try:
            if onnx.is_file():
                self.encoder = TextEmbedding(model_name=self.model, specific_model_path=str(onnx.parent))
            else:
                self.encoder = TextEmbedding(model_name=self.model)
        except Exception as exc:  # 模型没下载、磁盘满、ONNX 初始化失败
            raise Unavailable(f"本地模型 {self.model} 加载失败：{exc}") from exc
        self.dim = len(self.embed(["预热"])[0])

    def _local_onnx(self):
        root = ROOT / "data" / "models"
        candidates = sorted(root.glob("*/model_optimized.onnx")) if root.is_dir() else []
        if not candidates:
            return None
        slug = self.model.split("/")[-1].lower()
        return next((path for path in candidates if slug in path.parent.name.lower()), candidates[0])

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [normalize([float(value) for value in vector]) for vector in self.encoder.embed(list(texts))]


class ApiEmbedder:
    provider = "api"

    def __init__(self, model: str, base_url: str, key: str):
        if not (model and base_url and key):
            raise Unavailable("请先配置向量接口地址、模型名和密钥")
        self.model = model
        self.key = key
        base = base_url.rstrip("/")
        self.url = base + ("/embeddings" if base.endswith("/v1") else "/v1/embeddings")

    def embed(self, texts: list[str]) -> list[list[float]]:
        with httpx.Client(timeout=httpx.Timeout(40, connect=10)) as client:
            response = client.post(self.url, headers={"Authorization": f"Bearer {self.key}"},
                                   json={"model": self.model, "input": list(texts)})
            response.raise_for_status()
            payload = response.json()
        rows = sorted(payload.get("data", []), key=lambda row: row.get("index", 0))
        return [normalize([float(value) for value in row["embedding"]]) for row in rows]


_CACHE: dict = {}


def get(cfg: dict):
    """按配置拿 embedder；同一进程内复用（模型加载很贵）。"""
    provider = (cfg.get("embedding_provider") or "off").strip()
    if provider == "off":
        return None
    model = (cfg.get("embedding_model") or "").strip()
    key = (provider, model, cfg.get("embedding_base_url") or "", (cfg.get("embedding_api_key") or "")[-4:])
    if key in _CACHE:
        return _CACHE[key]
    if provider == "local":
        embedder = LocalEmbedder(model or DEFAULT_LOCAL_MODEL)
    elif provider == "api":
        embedder = ApiEmbedder(model, cfg.get("embedding_base_url") or "", cfg.get("embedding_api_key") or "")
    else:
        raise Unavailable(f"未知的向量方式：{provider}")
    _CACHE[key] = embedder
    return embedder


def active_model(embedder) -> tuple[str, str]:
    return embedder.provider, embedder.model


def pending(session: Session, provider: str, model: str) -> int:
    done = select(KnowledgeEmbedding.section_id).where(KnowledgeEmbedding.provider == provider,
                                                     KnowledgeEmbedding.model == model)
    return session.scalar(select(func.count()).select_from(KnowledgeSection)
                          .where(KnowledgeSection.id.not_in(done))) or 0


def build(session: Session, embedder, *, batch: int = 64, limit: int | None = None) -> int:
    """给还没有向量的段落补向量；返回本次写入条数。"""
    provider, model = embedder.provider, embedder.model
    done = select(KnowledgeEmbedding.section_id).where(KnowledgeEmbedding.provider == provider,
                                                     KnowledgeEmbedding.model == model)
    query = select(KnowledgeSection).where(KnowledgeSection.id.not_in(done)).order_by(KnowledgeSection.id)
    if limit:
        query = query.limit(limit)
    sections = session.scalars(query).all()
    written = 0
    for start in range(0, len(sections), batch):
        chunk = sections[start:start + batch]
        texts = [f"{section.heading}\n{section.body[:1200]}" for section in chunk]
        vectors = embedder.embed(texts)
        session.add_all([
            KnowledgeEmbedding(section_id=section.id, provider=provider, model=model,
                               dim=len(vector), vector=pack(vector))
            for section, vector in zip(chunk, vectors, strict=True)
        ])
        session.flush()
        written += len(chunk)
        _CACHE.pop("matrix", None)
    return written


def count(session: Session, provider: str, model: str) -> int:
    return session.scalar(select(func.count()).select_from(KnowledgeEmbedding)
                          .where(KnowledgeEmbedding.provider == provider,
                                 KnowledgeEmbedding.model == model)) or 0


def _matrix(session: Session, provider: str, model: str):
    """把向量读进 numpy 矩阵缓存；段落表变了就失效。"""
    import numpy as np

    total = session.scalar(select(func.count()).select_from(KnowledgeSection)) or 0
    key = (provider, model, total)
    cached = _CACHE.get("matrix")
    if cached and cached["key"] == key:
        return cached

    rows = session.execute(
        select(KnowledgeEmbedding.section_id, KnowledgeEmbedding.dim, KnowledgeEmbedding.vector)
        .join(KnowledgeSection, KnowledgeSection.id == KnowledgeEmbedding.section_id)
        .where(KnowledgeEmbedding.provider == provider, KnowledgeEmbedding.model == model)
    ).all()
    ids = np.array([row[0] for row in rows], dtype=np.int64)
    if not rows:
        matrix = np.zeros((0, 1), dtype=np.float32)
    else:
        dim = rows[0][1]
        matrix = np.vstack([np.frombuffer(row[2], dtype=np.float32) for row in rows])
        assert matrix.shape[1] == dim
    data = {"key": key, "ids": ids, "matrix": matrix}
    _CACHE["matrix"] = data
    return data


def search(session: Session, *, cfg: dict, country: str, topic: str, question: str,
           as_of: date | None = None, limit: int = 20) -> list[tuple[int, float]]:
    """返回 [(section_id, 余弦相似度)]。没有可用向量时抛 Unavailable，由调用方退回 BM25。"""
    embedder = get(cfg)
    if embedder is None:
        raise Unavailable("未开启向量检索")
    provider, model = active_model(embedder)
    if count(session, provider, model) == 0:
        raise Unavailable("知识库还没有向量，先运行 knowledge-embed")

    import numpy as np

    data = _matrix(session, provider, model)
    if data["ids"].size == 0:
        return []

    conditions = [KnowledgeSection.country == country, KnowledgeSection.topic == topic]
    if as_of:
        conditions.append(or_(KnowledgeDocument.published_on.is_(None), KnowledgeDocument.published_on <= as_of))
    allowed = {row[0] for row in session.execute(
        select(KnowledgeSection.id)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeSection.document_id)
        .where(*conditions)).all()}
    mask = np.array([sid in allowed for sid in data["ids"]], dtype=bool)
    if not mask.any():
        return []

    query_vector = np.array(embedder.embed([question])[0], dtype=np.float32)
    scores = data["matrix"][mask] @ query_vector
    ids = data["ids"][mask]
    order = np.argsort(-scores)[:limit]
    return [(int(ids[index]), float(scores[index])) for index in order]
