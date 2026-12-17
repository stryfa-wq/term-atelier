"""Shared fixtures: isolated data dir, plugin root, fake backend."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from term_atelier.backends.base import LLMBackend  # noqa: E402
from term_atelier.models import Correction, TermEntry  # noqa: E402
from term_atelier.orchestrator import Orchestrator  # noqa: E402
from term_atelier.store import Store  # noqa: E402


class FakeBackend:
    """Deterministic stand-in: returns whatever ``reply`` says and records calls."""

    name = "fake"
    model = "fake-model"

    def __init__(self, reply: str = "Voucher Cost Center") -> None:
        self.reply = reply
        self.calls: list[list[dict[str, str]]] = []
        self.kwargs: list[dict] = []

    def complete(self, messages, **kwargs) -> str:
        self.calls.append(messages)
        self.kwargs.append(kwargs)
        return self.reply


@pytest.fixture()
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture()
def store(data_dir: Path) -> Store:
    return Store(data_dir / "atelier.db")


@pytest.fixture()
def fake_backend() -> FakeBackend:
    return FakeBackend()


@pytest.fixture()
def orchestrator(store: Store, fake_backend: FakeBackend) -> Orchestrator:
    return Orchestrator(store, fake_backend, plugin_root=PROJECT_ROOT / "plugins")


@pytest.fixture()
def sample_term() -> TermEntry:
    return TermEntry(
        brand="kingdee_cloud_star",
        version="v8",
        source_lang="zh",
        target_lang="en",
        domain="财务",
        source_term="凭证",
        target_term="Voucher",
        status="approved",
        origin="manual",
    )


@pytest.fixture()
def sample_correction() -> Correction:
    return Correction(
        brand="kingdee_cloud_star",
        version="v8",
        source_lang="zh",
        target_lang="en",
        domain="财务",
        source_span="凭证",
        accepted="Voucher",
        rejected=["Certificate"],
        status="approved",
        origin="manual",
    )
