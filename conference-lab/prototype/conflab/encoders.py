"""로컬 임베딩·리랭커 (허깅페이스 사전학습 모델, 외부 API로 아무것도 보내지 않는다).

- bge-m3: dense(CLS 벡터, L2 정규화)와 sparse(토큰별 가중치)를 한 번의 forward로 만든다.
  FlagEmbedding의 BGEM3FlagModel과 같은 계산이다 (`sparse_linear.pt` → ReLU → 토큰별 최댓값,
  특수 토큰 제외). FlagEmbedding은 datasets·peft·ir-datasets 등 의존성이 많아 쓰지 않는다.
- bge-reranker-v2-m3: (질의, 문서) 쌍의 로짓을 점수로 쓴다 (모델 카드의 사용법).
- 임베딩은 텍스트 sha256으로 캐시한다. 모델·리비전·max_length가 바뀌면 캐시를 버린다.

torch·transformers는 이 모듈 안에서만 가져온다 (추출·테스트는 모델 없이 돈다).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Protocol

import numpy as np

BGE_M3 = "BAAI/bge-m3"
BGE_RERANKER = "BAAI/bge-reranker-v2-m3"

Sparse = dict[int, float]


class Encoder(Protocol):
    model_id: str
    revision: str
    max_length: int

    def encode(self, texts: list[str]) -> tuple[np.ndarray, list[Sparse]]: ...


def pick_device(requested: str | None = None) -> str:
    import torch

    if requested:
        return requested
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def _snapshot_revision(path: str) -> str:
    """hf_hub_download 경로 .../snapshots/<commit>/file 에서 커밋 해시를 꺼낸다."""
    parts = Path(path).parts
    return parts[parts.index("snapshots") + 1] if "snapshots" in parts else "unknown"


def aggregate_sparse(token_ids: list[int], weights: list[float], unused: set[int]) -> Sparse:
    """토큰별 최댓값만 남긴다. 특수 토큰과 0 이하 가중치는 뺀다 (FlagEmbedding `_process_token_weights`)."""
    out: Sparse = {}
    for tid, w in zip(token_ids, weights):
        if tid in unused or w <= 0:
            continue
        if w > out.get(tid, 0.0):
            out[tid] = float(w)
    return out


def sparse_dot(q: Sparse, d: Sparse) -> float:
    if len(q) > len(d):
        q, d = d, q
    return float(sum(w * d[t] for t, w in q.items() if t in d))


class BgeM3:
    def __init__(self, model_id: str = BGE_M3, device: str | None = None, max_length: int = 1024, batch_size: int = 16):
        import torch
        from huggingface_hub import hf_hub_download
        from transformers import AutoModel, AutoTokenizer

        self.torch = torch
        self.model_id = model_id
        self.device = pick_device(device)
        self.max_length = max_length
        self.batch_size = batch_size
        sparse_path = hf_hub_download(model_id, "sparse_linear.pt")
        self.revision = _snapshot_revision(sparse_path)
        # 토크나이저·모델도 sparse 가중치와 같은 커밋에서 읽는다
        self.tokenizer = AutoTokenizer.from_pretrained(model_id, revision=self.revision)
        self.tokenizer.padding_side = "right"  # dense는 0번 위치(CLS)를 쓴다. 왼쪽 패딩이면 CLS 위치가 바뀐다
        self.model = AutoModel.from_pretrained(model_id, revision=self.revision).to(self.device).eval()
        self.sparse_linear = torch.nn.Linear(self.model.config.hidden_size, 1)
        self.sparse_linear.load_state_dict(torch.load(sparse_path, map_location="cpu", weights_only=True))
        self.sparse_linear.to(self.device).eval()
        tok = self.tokenizer
        self.unused = {t for t in (tok.cls_token_id, tok.eos_token_id, tok.pad_token_id, tok.unk_token_id) if t is not None}

    def encode(self, texts: list[str]) -> tuple[np.ndarray, list[Sparse]]:
        torch = self.torch
        dense_out: list[np.ndarray] = []
        sparse_out: list[Sparse] = []
        with torch.inference_mode():
            for i in range(0, len(texts), self.batch_size):
                batch = texts[i : i + self.batch_size]
                enc = self.tokenizer(batch, padding=True, truncation=True, max_length=self.max_length, return_tensors="pt").to(self.device)
                hidden = self.model(**enc).last_hidden_state
                dense = torch.nn.functional.normalize(hidden[:, 0].float(), dim=-1)
                weights = torch.relu(self.sparse_linear(hidden)).squeeze(-1).float()
                dense_out.append(dense.cpu().numpy().astype(np.float32))
                ids = enc["input_ids"].cpu().tolist()
                mask = enc["attention_mask"].cpu().tolist()
                ws = weights.cpu().tolist()
                for row_ids, row_mask, row_w in zip(ids, mask, ws, strict=True):
                    keep = [(t, w) for t, m, w in zip(row_ids, row_mask, row_w, strict=True) if m]
                    sparse_out.append(aggregate_sparse([t for t, _ in keep], [w for _, w in keep], self.unused))
        dense_all = np.concatenate(dense_out) if dense_out else np.zeros((0, 0), dtype=np.float32)
        return dense_all, sparse_out


class Reranker:
    def __init__(self, model_id: str = BGE_RERANKER, device: str | None = None, max_length: int = 512, batch_size: int = 16):
        import torch
        from huggingface_hub import hf_hub_download
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.torch = torch
        self.model_id = model_id
        self.device = pick_device(device)
        self.max_length = max_length
        self.batch_size = batch_size
        self.revision = _snapshot_revision(hf_hub_download(model_id, "config.json"))
        self.tokenizer = AutoTokenizer.from_pretrained(model_id, revision=self.revision)
        self.model = AutoModelForSequenceClassification.from_pretrained(model_id, revision=self.revision).to(self.device).eval()

    def score(self, query: str, texts: list[str]) -> list[float]:
        torch = self.torch
        out: list[float] = []
        with torch.inference_mode():
            for i in range(0, len(texts), self.batch_size):
                pairs = [[query, t] for t in texts[i : i + self.batch_size]]
                enc = self.tokenizer(pairs, padding=True, truncation=True, max_length=self.max_length, return_tensors="pt").to(self.device)
                out.extend(self.model(**enc).logits.view(-1).float().cpu().tolist())
        if len(out) != len(texts):
            raise RuntimeError(f"reranker returned {len(out)} scores for {len(texts)} texts")
        return out


def text_key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


CACHE_SCHEMA = 1  # dense·sparse 계산 방식을 바꾸면 올린다 (이전 캐시를 버림)


class EmbeddingCache:
    """<dir>/dense.npy + <dir>/meta.json. 같은 텍스트는 다시 인코딩하지 않는다.
    모델·리비전·max_length·장치·스키마 중 하나라도 다르면 캐시를 버린다."""

    def __init__(self, directory: Path, encoder: Encoder):
        self.dir = directory
        self.encoder = encoder
        self.tag = {"schema": CACHE_SCHEMA, "model": encoder.model_id, "revision": encoder.revision,
                    "max_length": encoder.max_length, "device": getattr(encoder, "device", None)}
        self.dense: dict[str, np.ndarray] = {}
        self.sparse: dict[str, Sparse] = {}
        self._load()

    def _load(self) -> None:
        meta_path, dense_path = self.dir / "meta.json", self.dir / "dense.npy"
        if not (meta_path.exists() and dense_path.exists()):
            return
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("tag") != self.tag:
            return
        matrix = np.load(dense_path)
        if not (matrix.shape[0] == len(meta["keys"]) == len(meta["sparse"])):
            return  # 깨진 캐시: 버리고 다시 인코딩
        for k, row, sp in zip(meta["keys"], matrix, meta["sparse"], strict=True):
            self.dense[k] = row
            self.sparse[k] = {int(t): float(w) for t, w in sp.items()}

    def _save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        keys = sorted(self.dense)
        matrix = np.stack([self.dense[k] for k in keys]) if keys else np.zeros((0, 0), dtype=np.float32)
        tmp_dense = self.dir / f".dense.{os.getpid()}.npy"
        tmp_meta = self.dir / f".meta.{os.getpid()}.json"
        np.save(tmp_dense, matrix.astype(np.float32))
        tmp_meta.write_text(json.dumps({"tag": self.tag, "keys": keys,
                                        "sparse": [{str(t): w for t, w in self.sparse[k].items()} for k in keys]}),
                            encoding="utf-8")
        os.replace(tmp_dense, self.dir / "dense.npy")
        os.replace(tmp_meta, self.dir / "meta.json")

    def encode(self, texts: list[str]) -> tuple[np.ndarray, list[Sparse], int]:
        """(dense 행렬, sparse 목록, 새로 인코딩한 개수)."""
        keys = [text_key(t) for t in texts]
        todo = sorted({k: t for k, t in zip(keys, texts) if k not in self.dense}.items())
        if todo:
            dense, sparse = self.encoder.encode([t for _, t in todo])
            for (k, _), row, sp in zip(todo, dense, sparse, strict=True):
                self.dense[k] = row.astype(np.float32)
                self.sparse[k] = sp
            self._save()
        if not keys:
            return np.zeros((0, 0), dtype=np.float32), [], 0
        return np.stack([self.dense[k] for k in keys]), [self.sparse[k] for k in keys], len(todo)
