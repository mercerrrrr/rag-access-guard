import json
from hashlib import sha256
from pathlib import Path

import pytest
from tokenizers import Tokenizer

from rag_access_guard_api.adapters import tokenizer_models as tokenizer


def artifact(
    directory: Path, name: str, *, lowercase: bool, shifted: bool = False
) -> tuple[Path, str]:
    unknown = "[UNK]"
    vocabulary = {unknown: 0, "hello": 2 if shifted else 1, "world": 1 if shifted else 2}
    path = directory / f"{name}.json"
    raw = json.dumps(
        {
            "version": "1.0",
            "truncation": None,
            "padding": None,
            "added_tokens": [
                {
                    "id": 3,
                    "content": f"<{name}>",
                    "single_word": False,
                    "lstrip": False,
                    "rstrip": False,
                    "normalized": False,
                    "special": True,
                }
            ],
            "normalizer": {"type": "Lowercase"} if lowercase else None,
            "pre_tokenizer": {"type": "Whitespace"},
            "post_processor": None,
            "decoder": None,
            "model": {
                "type": "WordPiece",
                "unk_token": unknown,
                "continuing_subword_prefix": "##",
                "max_input_chars_per_word": 100,
                "vocab": vocabulary,
            },
        }
    ).encode()
    _ = path.write_bytes(raw)
    return path, sha256(raw).hexdigest()


def test_sharing_a_model_preserves_distinct_normalization_and_added_tokens(tmp_path: Path) -> None:
    # Given identical vocabularies with different processing and special tokens.
    left, left_hash = artifact(tmp_path, "left", lowercase=True)
    right, right_hash = artifact(tmp_path, "right", lowercase=False)
    first = tokenizer.load_shared_tokenizer(left, left_hash)
    second = tokenizer.load_shared_tokenizer(right, right_hash)
    # When sharing model storage, then retain each complete pipeline's original token IDs.
    assert first.encode("HELLO world").ids == [1, 2]
    assert second.encode("HELLO world").ids == [0, 2]
    assert first.encode("<left>").ids == [3]
    assert second.encode("<right>").ids == [3]
    for text in ("Привет 👋", "hello WORLD", "日本語", "<left>", "<right>"):
        assert (
            first.encode(text, "world").ids
            == Tokenizer.from_file(str(left)).encode(text, "world").ids
        )
        assert (
            second.encode(text, "world").ids
            == Tokenizer.from_file(str(right)).encode(text, "world").ids
        )


def test_different_vocabularies_are_not_merged(tmp_path: Path) -> None:
    # Given two otherwise similar artifacts assigning different IDs.
    left, left_hash = artifact(tmp_path, "ordinary", lowercase=True)
    right, right_hash = artifact(tmp_path, "shifted", lowercase=True, shifted=True)
    first = tokenizer.load_shared_tokenizer(left, left_hash)
    second = tokenizer.load_shared_tokenizer(right, right_hash)
    # When loading both, then preserve the artifact-specific vocabulary.
    assert first.encode("hello").ids == [1]
    assert second.encode("hello").ids == [2]


def test_warm_model_cache_does_not_bypass_artifact_hash_validation(tmp_path: Path) -> None:
    # Given a verified artifact whose bytes are then altered.
    path, expected = artifact(tmp_path, "tampered", lowercase=True)
    _ = tokenizer.load_shared_tokenizer(path, expected)
    _ = path.write_text("{}", encoding="utf-8")
    # When loading it again, then reject it before consulting shared model storage.
    with pytest.raises(tokenizer.TokenizerArtifactError):
        _ = tokenizer.load_shared_tokenizer(path, expected)
