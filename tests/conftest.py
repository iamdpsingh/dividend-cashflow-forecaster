import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def sample():
    return json.loads((ROOT / "examples/request.json").read_text())


@pytest.fixture
def policy():
    return json.loads((ROOT / "examples/policy.json").read_text())
