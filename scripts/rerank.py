"""BGE-M3 다중 벡터(ColBERT) 재정렬 — 1차 코사인 위 TOP 개만 다시 매긴다(plan: 내부 기록 4차).

공식 FlagEmbedding(BGE-M3 · m3.py · modeling.py)과 같은 계산:
  벡터 = 정규화(colbert_linear(마지막 층[:, 1:]) × 패딩 지움) · [CLS] 는 안 씀
  점수 = 질문 토큰마다 조각 토큰과의 내적 최대값을 더해 질문 토큰 수로 나눔
「m3」(5차): 공식 「colbert+sparse+dense」 = (코사인 + 중요 낱말 + ColBERT) / 3(공식 기본 무게 [1, 1, 1])
  중요 낱말 = relu(sparse_linear(마지막 층)) · 토큰 번호마다 최대 · CLS · EOS · PAD · UNK 뺌 → 겹치는 번호의 무게 곱의 합
모델 본체는 Embedder 의 SentenceTransformer(BAAI/bge-m3)를 같이 씀 · 부품 colbert_linear.pt(2.1MB) · sparse_linear.pt(3.5KB)만 BAAI/bge-m3 저장소에서.
"""
import numpy as np

TOP = 30


def lexical(qw: dict, pw: dict) -> float:
    """공식 compute_lexical_matching_score — 겹치는 토큰 무게 곱의 합"""
    return float(sum(w * pw[t] for t, w in qw.items() if t in pw))


def maxsim(qv: np.ndarray, pv: np.ndarray) -> float:
    """질문 토큰 벡터(q × n) · 조각 토큰 벡터(p × n) → 토큰마다 최대 내적의 평균"""
    return float((qv @ pv.T).max(axis=1).mean()) if len(qv) and len(pv) else 0.0


class Colbert:
    def __init__(self, st_model, max_len: int = 8192):
        import torch
        from huggingface_hub import hf_hub_download

        self.torch, self.tok, self.enc, self.device = torch, st_model.tokenizer, st_model[0].auto_model, st_model.device
        sd = torch.load(hf_hub_download("BAAI/bge-m3", "colbert_linear.pt"), map_location="cpu", weights_only=True)
        self.lin = torch.nn.Linear(sd["weight"].shape[1], sd["weight"].shape[0])
        self.lin.load_state_dict(sd)
        self.lin.to(self.device).eval()
        sp = torch.load(hf_hub_download("BAAI/bge-m3", "sparse_linear.pt"), map_location="cpu", weights_only=True)
        self.sparse = torch.nn.Linear(sp["weight"].shape[1], sp["weight"].shape[0])
        self.sparse.load_state_dict(sp)
        self.sparse.to(self.device).eval()
        self.unused = {self.tok.convert_tokens_to_ids(self.tok.special_tokens_map[k]) for k in ("cls_token", "eos_token", "pad_token", "unk_token")
                       if k in self.tok.special_tokens_map}
        self.max_len, self.cache = max_len, {}

    def vecs(self, texts: list[str]) -> list[tuple[np.ndarray, dict]]:
        """글마다 (ColBERT 토큰 벡터, 중요 낱말 무게 {토큰 번호: 무게})"""
        new = [t for t in dict.fromkeys(texts) if t not in self.cache]
        with self.torch.no_grad():
            for i in range(0, len(new), 8):
                batch = new[i:i + 8]
                x = self.tok(batch, padding=True, truncation=True, max_length=self.max_len, return_tensors="pt").to(self.device)
                last = self.enc(**x).last_hidden_state
                v = self.torch.nn.functional.normalize(self.lin(last[:, 1:]) * x["attention_mask"][:, 1:, None], dim=-1)
                tw = self.torch.relu(self.sparse(last)).squeeze(-1).float().cpu().numpy()
                for t, vv, n, w, ids in zip(batch, v, x["attention_mask"].sum(1).tolist(), tw, x["input_ids"].tolist()):
                    lex = {}
                    for wt, i in zip(w[:n], ids[:n]):
                        if i not in self.unused and wt > 0 and wt > lex.get(i, 0):
                            lex[i] = float(wt)
                    self.cache[t] = (vv[:n - 1].to(self.torch.float16).cpu().numpy(), lex)  # float16 — 문서마다 비움(clear) 전까지 메모리
        return [(self.cache[t][0].astype(np.float32), self.cache[t][1]) for t in texts]

    def scores(self, query: str, texts: list[str]) -> tuple[np.ndarray, np.ndarray]:
        """(ColBERT, 중요 낱말) 점수"""
        (qv, qw), got = self.vecs([query])[0], self.vecs(texts)
        return np.array([maxsim(qv, pv) for pv, _ in got]), np.array([lexical(qw, pw) for _, pw in got])

    def rescore(self, query: str, dense: np.ndarray, texts: list[str], mode: str = "colbert") -> np.ndarray:
        """코사인 점수 → 위 TOP 개는 2 + 새 점수(항상 나머지보다 위) · 나머지는 코사인 그대로
        mode colbert = ColBERT 만(4차) · m3 = (코사인 + 중요 낱말 + ColBERT) / 3(5차)"""
        top = np.argsort(-dense)[:TOP]
        out = dense.astype(np.float32).copy()
        col, lex = self.scores(query, [texts[i] for i in top])
        out[top] = 2 + (col if mode == "colbert" else (dense[top] + lex + col) / 3)
        return out

    def clear(self):
        self.cache.clear()


class Cross:
    """쓰는 사람이 고른 재정렬 모델(cross-encoder — 질문과 조각을 같이 읽음 · sentence-transformers CrossEncoder) · search.py --rerank
    모델은 허깅페이스에서 쓰는 사람이 받음(이 저장소는 안 받음 · 2026-12-13) · 점수만 돌려줌 — 위 TOP 개 고르기 · 줄 세우기는 search.rerank_top"""

    def __init__(self, name: str):
        from sentence_transformers import CrossEncoder
        self.model = CrossEncoder(name)

    def __call__(self, query: str, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.predict([(query, t) for t in texts], show_progress_bar=False), dtype=np.float32)
