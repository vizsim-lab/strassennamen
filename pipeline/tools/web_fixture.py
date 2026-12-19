"""Rebuild the fixture data of the browser tests (tests/web/fixtures/data/) from the pipeline test
fixture (tests/fixtures/mini.opl), exactly as the real map data are built.

Run from pipeline/ after changing the data contract: `uv run python tools/web_fixture.py`
"""

import shutil
import tempfile
from pathlib import Path

from strassennamen import build, site
from strassennamen.config import PIPELINE, REPO, Paths, load_region

FIXTURES = PIPELINE / "tests" / "fixtures"
TARGET = REPO / "tests" / "web" / "fixtures" / "data"

with tempfile.TemporaryDirectory() as tmp:
    paths = Paths.for_region("berlin", root=Path(tmp) / "pipeline")
    paths.cache.mkdir(parents=True)
    shutil.copy(FIXTURES / "wikidata.jsonl", paths.cache / "wikidata.jsonl")
    region = load_region("berlin")
    build.build(region, paths, FIXTURES / "mini.opl", offline=True)
    _, report = site.write(region, paths)
    shutil.rmtree(TARGET, ignore_errors=True)
    shutil.copytree(paths.out, TARGET)
    (TARGET / "berlin" / "streets.pmtiles").stat()
print("\n".join(report))
print(f"-> {TARGET}")
