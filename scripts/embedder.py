"""임베딩 모델 틀(엔진 · 2026-12-13 retrieval.py 에서 옮김) — batch · search · store 와 평가 도구가 같이 씀.
허깅페이스 이름(sentence-transformers 로 열리는 모델 · 기본 BGE-M3 · batch.py --embed) 또는 내 함수 「파일.py:함수」(글 목록 → 글마다 벡터 ·
안에서 무엇을 부르든 상관 안 함 · 2026-12-13). 같은 글은 한 번만 임베딩한다."""
import importlib.util
from pathlib import Path

import numpy as np

from messages import t


def own_function(spec: str):
    """「파일.py:함수」 → 그 함수(사용자 코드) — 파일 · 함수가 없으면 멈춤"""
    path, _, name = spec.rpartition(":")  # 마지막 「:」 — 윈도 경로 C:\… 도 됨
    if not Path(path).is_file():
        raise SystemExit(t("embed_fn_bad", spec=spec, why=f"no file {path}"))
    loader = importlib.util.spec_from_file_location("user_embed", path)
    module = importlib.util.module_from_spec(loader)
    loader.loader.exec_module(module)
    if not callable(fn := getattr(module, name, None)):
        raise SystemExit(t("embed_fn_bad", spec=spec, why=f"no function {name}"))
    return fn


def is_function(model_name: str) -> bool:
    return ":" in model_name  # 허깅페이스 이름에는 「:」이 없음


class Embedder:
    """같은 글은 한 번만 임베딩한다(방식끼리 같은 청크가 많다)."""

    def __init__(self, model_name: str, batch_size: int = 16):
        self.batch_size, self.fn, self.model = batch_size, None, None
        if is_function(model_name):
            self.fn = own_function(model_name)
        else:
            from sentence_transformers import SentenceTransformer
            self.model = SentenceTransformer(model_name)
        self.cache: dict[str, np.ndarray] = {}

    def own(self, texts: list[str]) -> np.ndarray:
        """내 함수로 묶음마다(서비스마다 한 번에 받는 수가 다름) — 정규화해서 점수 = 코사인"""
        out = []
        for i in range(0, len(texts), self.batch_size):
            part = texts[i:i + self.batch_size]
            v = np.asarray(self.fn(part), dtype=np.float32)
            if v.ndim != 2 or len(v) != len(part):
                raise ValueError(f"embedding function returned shape {v.shape} for {len(part)} texts — need one vector per text")
            out.append(v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12))
        return np.vstack(out)

    def __call__(self, texts: list[str]) -> np.ndarray:
        new = list(dict.fromkeys(t for t in texts if t not in self.cache))
        if new:
            vecs = self.own(new) if self.fn else self.model.encode(new, batch_size=self.batch_size, normalize_embeddings=True, show_progress_bar=False)
            self.cache.update(zip(new, vecs))
        return np.array([self.cache[t] for t in texts]) if texts else np.zeros((0, 1))
