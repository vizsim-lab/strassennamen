import json
import shutil
from pathlib import Path

import pytest

from strassennamen.config import REPO, Paths

FIXTURES = Path(__file__).parent / "fixtures"
MINI = FIXTURES / "mini.opl"
# Cached Wikidata items for the fixture: the pipeline runs offline in tests.
CACHE = FIXTURES / "wikidata.jsonl"


@pytest.fixture
def project(tmp_path: Path) -> Paths:
    """A temporary pipeline/ folder with a filled Wikidata cache; public/data/ next to it."""
    paths = Paths.for_region("berlin", root=tmp_path / "pipeline")
    paths.cache.mkdir(parents=True)
    shutil.copy(CACHE, paths.cache / "wikidata.jsonl")
    return paths


@pytest.fixture
def search_cases() -> list[list[str]]:
    return json.loads((REPO / "tests" / "cases" / "search_form.json").read_text(encoding="utf-8"))
