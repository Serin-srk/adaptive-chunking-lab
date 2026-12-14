"""임베딩도 처음 고르기에서 — BGE-M3 · 다른 허깅페이스 이름 · 내 함수(파일.py:함수) · 안 씀(none · 청킹만) (2026-12-13 공개판)."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import batch
import embedder
import search
import settings
from test_batch import setup

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
FUNC = "VOCAB = ['apple', 'bank', 'cat', 'dog']\n\ndef embed(texts):\n    return [[float(w in t) for w in VOCAB] for t in texts]\n"


def test_setup_asks_embedding_third_and_function_answer_must_name_a_function(capsys):
    answers = iter(["1", "1", "2", "intfloat/multilingual-e5-small"])
    assert settings.ask_all(ask=lambda q: next(answers), say=print)["embed"] == "intfloat/multilingual-e5-small"
    answers = iter(["1", "1", "3", "my_embed.py", "", "my_embed.py:embed"])     # 「:함수」가 없으면 다시 물음
    assert settings.ask_all(ask=lambda q: next(answers), say=print)["embed"] == "my_embed.py:embed"
    assert "your chunks are sent there" in capsys.readouterr().out              # 글이 밖으로 갈 수 있다는 안내(고른 언어 영어)


def test_embed_can_be_set_without_questions_and_old_files_still_load(tmp_path):
    path = tmp_path / "s.json"
    subprocess.run([sys.executable, "settings.py", "--embed", "none"], cwd=SCRIPTS, check=True, capture_output=True,
                   env={"CHUNKING_LAB_SETTINGS": str(path), "PATH": "/usr/bin:/bin"}, stdin=subprocess.DEVNULL)
    assert json.loads(path.read_text()) == {"lang": "en", "ai": "free", "embed": "none"}
    settings.save({"lang": "en", "ai": "free"})                                 # 임베딩 질문 전에 만든 설정 — 그대로 씀(기본 BGE-M3)
    assert settings.load() == {"lang": "en", "ai": "free"}
    settings.save({"lang": "en", "ai": "free", "embed": " "})
    with pytest.raises(SystemExit, match="settings.py"):
        settings.load()


def test_own_function_is_used_in_batches_normalised_and_checked(tmp_path):
    (tmp_path / "f.py").write_text(FUNC + "\ndef wrong(texts):\n    return [[1.0]]\n")
    e = embedder.Embedder(f"{tmp_path / 'f.py'}:embed", batch_size=2)
    v = e(["apple bank", "cat", "apple bank", "nothing"])
    assert v.shape == (4, 4) and np.allclose(np.linalg.norm(v[:3], axis=1), 1) and not v[3].any()   # 낱말 없는 글은 0 벡터(나눗셈 안 터짐)
    with pytest.raises(ValueError, match="one vector per text"):
        embedder.Embedder(f"{tmp_path / 'f.py'}:wrong")(["a", "b"])
    for spec in (f"{tmp_path / 'no.py'}:embed", f"{tmp_path / 'f.py'}:nope"):
        with pytest.raises(SystemExit, match="임베딩 함수"):
            embedder.Embedder(spec)


def test_none_chunks_without_vectors_then_a_function_embeds_every_chunk(tmp_path, monkeypatch):
    src, _, a = setup(tmp_path, monkeypatch)
    a.embed = "none"
    assert batch.run(src, a)["끝"] == 3                                         # 청킹은 그대로 · 임베딩 모델을 열지 않음
    assert not list(a.out.rglob("*.vectors.npy"))
    with pytest.raises(SystemExit, match="임베딩을 끄고"):
        batch.embed_model(a.out)                                                # search 가 빈손으로 돌지 않고 멈춤
    (tmp_path / "f.py").write_text(FUNC)
    a.embed = f"{tmp_path / 'f.py'}:embed"
    assert batch.run(src, a)["끝"] == 0                                         # 문서는 다시 안 자르고 벡터만 새로
    assert len(list(a.out.rglob("*.vectors.npy"))) == 3
    with pytest.raises(SystemExit, match="실행하지 않습니다"):
        batch.embed_model(a.out)                                                # 결과 폴더에 적힌 함수(남의 코드일 수도)는 search 가 안 돌림
    settings.save({"lang": "ko", "ai": "free", "embed": a.embed})              # 내 설정에 적은 함수면 돌림
    assert batch.embed_model(a.out) == a.embed
    hits = search.search("dog", search.load(a.out), embedder.Embedder(a.embed), k=1)
    assert hits[0]["text"] == "dog"                                             # 질문도 같은 함수로 임베딩해 찾음
