from __future__ import annotations

from pathlib import Path

import pytest

from bisl.data import generate
from bisl.model import load
from bisl.sqlgen import load_data

MODEL_PATH = Path(__file__).resolve().parents[1] / "model" / "lumen.toml"


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("data")
    generate(d, seed=1)
    return d


@pytest.fixture(scope="session")
def model():
    return load(MODEL_PATH)


@pytest.fixture(scope="session")
def con(model, data_dir):
    return load_data(model, str(data_dir))


@pytest.fixture
def mutate(tmp_path):
    """mutate(old, new) -> path of the model TOML with one textual change (the change must apply)."""

    def _mutate(old: str, new: str, count: int = 1) -> Path:
        text = MODEL_PATH.read_text(encoding="utf-8")
        assert old in text, f"test bug: {old!r} not in the model"
        path = tmp_path / "m.toml"
        path.write_text(text.replace(old, new, count), encoding="utf-8")
        return path

    return _mutate
